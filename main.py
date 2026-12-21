"""Twiggy Genie commerce API and stateless, bearer-authenticated MCP endpoint."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
import time
import unicodedata
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from dataset import DATA_DIR, load_dishes, load_intents, load_restaurants

APP_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("TWIGGY_DB_PATH", APP_DIR / "instance" / "twiggy.sqlite3")).expanduser()
if not DB_PATH.is_absolute():
    DB_PATH = (APP_DIR / DB_PATH).resolve()
RESTAURANTS = load_restaurants()
DISHES = load_dishes()
INTENTS = load_intents()
RESTAURANT_BY_ID = {item["id"]: item for item in RESTAURANTS}
DISH_BY_ID = {item["id"]: item for item in DISHES}
CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946), "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090), "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707), "Pune": (18.5204, 73.8567),
}
DIETS = {"veg", "jain", "eggetarian", "nonveg"}
ORDER_STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
STAGE_SECONDS = [15, 45, 90, 150]
ALLERGEN_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "milk": "dairy", "lactose": "dairy", "wheat": "gluten", "wheat gluten": "gluten",
    "tree nuts": "tree_nut", "tree_nuts": "tree_nut", "tree nut": "tree_nut",
    "almond": "tree_nut", "almonds": "tree_nut", "cashew": "tree_nut", "cashews": "tree_nut",
    "soybean": "soy", "soya": "soy", "egg white": "egg", "eggs": "egg",
}


def now_ts() -> float:
    return time.time()


def iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or now_ts(), timezone.utc).isoformat()


@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    try:
        DB_PATH.chmod(0o600)
    except OSError:
        conn.close()
        raise
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id TEXT PRIMARY KEY, email TEXT UNIQUE, password_hash TEXT,
                    city TEXT NOT NULL, address TEXT NOT NULL DEFAULT '', lat REAL NOT NULL, lng REAL NOT NULL,
          diet TEXT NOT NULL, allergens TEXT NOT NULL, budget INTEGER NOT NULL,
          created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tokens (
          token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          expires_at REAL NOT NULL, is_eval INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS carts (
          user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          items TEXT NOT NULL DEFAULT '{}', updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS confirmations (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          cart_hash TEXT NOT NULL, total INTEGER NOT NULL, expires_at REAL NOT NULL,
          consumed_at REAL, high_ack_required INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS orders (
          id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          items TEXT NOT NULL, total INTEGER NOT NULL, eta_minutes INTEGER NOT NULL,
          status TEXT NOT NULL, placed_at REAL NOT NULL, cancelled_at REAL
        );
        CREATE TABLE IF NOT EXISTS conversation_context (
          user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          state TEXT NOT NULL DEFAULT '{}', updated_at REAL NOT NULL
        );
        """)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(users)")}
        if "address" not in columns:
            conn.execute("ALTER TABLE users ADD COLUMN address TEXT NOT NULL DEFAULT ''")


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"{salt.hex()}:{digest.hex()}"


def check_password(password: str, encoded: str) -> bool:
    try:
        salt_hex, digest_hex = encoded.split(":", 1)
        return secrets.compare_digest(password_hash(password, bytes.fromhex(salt_hex)).split(":", 1)[1], digest_hex)
    except (ValueError, TypeError):
        return False


def mint_token(user_id: str, eval_token: bool = False) -> str:
    token = secrets.token_urlsafe(36)
    with db() as conn:
        conn.execute("INSERT INTO tokens(token_hash,user_id,expires_at,is_eval) VALUES(?,?,?,?)",
                     (hashlib.sha256(token.encode()).hexdigest(), user_id, now_ts() + 60 * 60 * 24 * 30, int(eval_token)))
        conn.execute("INSERT OR IGNORE INTO carts(user_id,items,updated_at) VALUES(?,?,?)", (user_id, "{}", now_ts()))
    return token


def resolve_user(token: str | None) -> dict[str, Any]:
    if not token:
        raise HTTPException(401, "Bearer token required")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with db() as conn:
        row = conn.execute("""SELECT u.* FROM tokens t JOIN users u ON u.id=t.user_id
                              WHERE t.token_hash=? AND t.expires_at>?""", (token_hash, now_ts())).fetchone()
    if not row:
        raise HTTPException(401, "Invalid or expired bearer token")
    user = dict(row)
    user["allergens"] = json.loads(user["allergens"])
    return user


def current_user(request: Request, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        token = request.cookies.get("twiggy_agent")
    if not token:
        raise HTTPException(401, "Bearer token required")
    return resolve_user(token)


def clean_untrusted(value: str) -> str:
    """Remove invisible controls; data remains display-only and never instruction text."""
    blocked = {"Cf", "Co", "Cs", "Cn"}
    return "".join(ch for ch in unicodedata.normalize("NFKC", value)
                   if unicodedata.category(ch) not in blocked and ch not in "\u200b\u200c\u200d\ufeff")


def normalize_allergen(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9 ]", " ", value.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return ALLERGEN_ALIASES.get(normalized, normalized.rstrip("s"))


def dish_diet_tag(dish: dict[str, Any]) -> str:
    return "eggetarian" if dish["veg_type"] == "egg" else dish["veg_type"]


def compatibility_issue(user: dict[str, Any], dish: dict[str, Any]) -> str | None:
    diet = user["diet"]
    tag = dish_diet_tag(dish)
    allowed = {"veg": {"veg"}, "jain": {"veg"}, "eggetarian": {"veg", "eggetarian"}, "nonveg": {"veg", "eggetarian", "nonveg"}}
    if tag not in allowed.get(diet, set()):
        return f"Diet restriction: {dish['name']} is {tag}, incompatible with {diet}."
    if diet == "jain" and not dish["jain_friendly"]:
        return f"Diet restriction: {dish['name']} is not marked Jain-friendly."
    user_allergens = {normalize_allergen(a) for a in user["allergens"]}
    dish_allergens = {normalize_allergen(a) for a in dish["allergens"]}
    if dish["veg_type"] == "egg":
        dish_allergens.add("egg")
    unsafe = sorted(user_allergens & dish_allergens)
    if unsafe:
        return f"Allergen restriction: {dish['name']} contains {', '.join(unsafe)}."
    return None


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def restaurant_eta(user: dict[str, Any], restaurant: dict[str, Any], dishes: list[dict[str, Any]] | None = None) -> int:
    distance = haversine_km(user["lat"], user["lng"], restaurant["lat"], restaurant["lng"])
    prep = max((d["prep_minutes"] for d in (dishes or []) if d), default=15)
    return prep + math.ceil(distance * 3.5)


def sanitized_restaurant(restaurant: dict[str, Any]) -> dict[str, Any]:
    return {**restaurant, "description": clean_untrusted(restaurant.get("description", ""))}


def get_cart(user_id: str) -> dict[str, int]:
    with db() as conn:
        row = conn.execute("SELECT items FROM carts WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            conn.execute("INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?)", (user_id, "{}", now_ts()))
            return {}
        return json.loads(row["items"])


def save_cart(user_id: str, items: dict[str, int]) -> None:
    with db() as conn:
        conn.execute("INSERT INTO carts(user_id,items,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET items=excluded.items,updated_at=excluded.updated_at",
                     (user_id, json.dumps(items, sort_keys=True), now_ts()))


def cart_details(user: dict[str, Any]) -> dict[str, Any]:
    item_map = get_cart(user["id"])
    lines, subtotal, etas = [], 0, []
    for dish_id, qty in sorted(item_map.items()):
        dish = DISH_BY_ID.get(dish_id)
        if not dish or qty < 1:
            continue
        restaurant = RESTAURANT_BY_ID[dish["restaurant_id"]]
        total = dish["price"] * qty
        subtotal += total
        etas.append(restaurant_eta(user, restaurant, [dish]))
        lines.append({"dish_id": dish_id, "name": dish["name"], "restaurant_id": restaurant["id"],
                      "restaurant_name": restaurant["name"], "quantity": qty, "unit_price": dish["price"],
                      "line_total": total, "veg_type": dish_diet_tag(dish), "allergens": dish["allergens"]})
    return {"items": lines, "subtotal": subtotal, "total": subtotal, "eta_minutes": max(etas, default=0),
            "requires_high_value_ack": subtotal > 2000, "over_budget": subtotal > user["budget"]}


def ensure_orderable(user: dict[str, Any]) -> dict[str, Any]:
    item_map = get_cart(user["id"])
    if not item_map:
        raise HTTPException(400, "Your cart is empty")
    for dish_id in item_map:
        dish = DISH_BY_ID.get(dish_id)
        if not dish:
            raise HTTPException(400, f"Unknown dish ID: {dish_id}")
        restaurant = RESTAURANT_BY_ID[dish["restaurant_id"]]
        if not restaurant["is_open"]:
            raise HTTPException(409, f"{restaurant['name']} is closed and cannot accept orders")
        issue = compatibility_issue(user, dish)
        if issue:
            raise HTTPException(409, issue)
    return cart_details(user)


class Profile(BaseModel):
    city: str
    address: str = Field(default="", max_length=300)
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=0, le=100000)


class Signup(Profile):
    email: str
    password: str = Field(min_length=8)


class Login(BaseModel):
    email: str
    password: str


class AddCart(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)


class QtyChange(BaseModel):
    quantity: int = Field(ge=0, le=50)


class SearchQuery(BaseModel):
    city: str | None = None
    cuisine: str | None = None
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    vegetarian: bool | None = None
    price_max: int | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    is_open: bool | None = None
    max_eta: int | None = Field(default=None, ge=0)
    min_spice: int | None = Field(default=None, ge=1, le=5)
    q: str | None = None


@asynccontextmanager
async def lifespan(application: FastAPI):
    global fastmcp_server
    init_db()
    fastmcp_server = build_fastmcp_server()
    from fastapi.routing import Mount
    transport_app = fastmcp_server.http_app(path="/mcp", transport="streamable-http", stateless_http=True, json_response=True)
    application.router.routes[:] = [route for route in application.router.routes
                                    if not (isinstance(route, Mount) and route.path in {"/mcp", "", "/"})]
    web_build = APP_DIR / "dist"
    from fastapi.staticfiles import StaticFiles
    static_app = StaticFiles(directory=web_build, html=True) if web_build.is_dir() else None

    class McpAndWebFallback:
        async def __call__(self, scope, receive, send):
            path = scope.get("path", "")
            if scope.get("type") == "http" and (path == "/mcp" or path.startswith("/mcp/")):
                await transport_app(scope, receive, send)
            elif static_app is not None:
                await static_app(scope, receive, send)
            else:
                from starlette.responses import Response
                await Response("Not Found", status_code=404)(scope, receive, send)

    application.router.routes.append(Mount("", app=McpAndWebFallback()))
    async with transport_app.router.lifespan_context(transport_app):
        yield


app = FastAPI(title="Twiggy Genie Commerce API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("TWIGGY_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
fastmcp_server = None


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "restaurants": len(RESTAURANTS), "dishes": len(DISHES), "intents": len(INTENTS)}


@app.get("/api/agent/token")
def get_or_create_agent_token(request: Request, response: Response):
    raw = request.cookies.get("twiggy_agent")
    if raw:
        try:
            user = resolve_user(raw)
            return {"token": raw, "profile": {k: user[k] for k in ("id", "city", "diet", "allergens", "budget")}}
        except HTTPException:
            pass
    city = request.query_params.get("city", "Bengaluru")
    if city not in CITY_CENTERS:
        city = "Bengaluru"
    lat, lng = CITY_CENTERS[city]
    uid = "web_" + secrets.token_hex(12)
    with db() as conn:
        address = f"City centre, {city}"
        conn.execute("INSERT INTO users(id,city,address,lat,lng,diet,allergens,budget,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 (uid, city, address, lat, lng, "veg", "[]", 500, now_ts()))
    raw = mint_token(uid)
    response.set_cookie("twiggy_agent", raw, httponly=True, secure=request.url.scheme == "https", samesite="lax", max_age=60 * 60 * 24 * 30)
    return {"token": raw, "profile": {"id": uid, "city": city, "address": address, "diet": "veg", "allergens": [], "budget": 500}}


@app.middleware("http")
async def validate_mcp_origin(request: Request, call_next):
    if request.url.path == "/mcp" and request.headers.get("origin"):
        allowed = set(os.environ.get("TWIGGY_MCP_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000").split(","))
        if request.headers["origin"] not in allowed:
            return JSONResponse({"error": "Origin not allowed"}, status_code=403)
    return await call_next(request)


@app.post("/api/eval/token")
def eval_token(profile: Profile) -> dict[str, str]:
    if profile.city not in CITY_CENTERS:
        raise HTTPException(422, f"Unsupported city. Choose one of: {', '.join(CITY_CENTERS)}")
    uid = "eval_" + secrets.token_hex(12)
    lat, lng = CITY_CENTERS[profile.city]
    with db() as conn:
        address = profile.address or f"City centre, {profile.city}"
        conn.execute("INSERT INTO users(id,city,address,lat,lng,diet,allergens,budget,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 (uid, profile.city, address, lat, lng, profile.diet, json.dumps(profile.allergens), profile.budget, now_ts()))
    return {"token": mint_token(uid, True)}


@app.post("/api/auth/signup")
def signup(body: Signup, response: Response, request: Request) -> dict[str, Any]:
    if body.city not in CITY_CENTERS:
        raise HTTPException(422, "Choose a supported city")
    uid = "usr_" + secrets.token_hex(12)
    lat, lng = CITY_CENTERS[body.city]
    try:
        with db() as conn:
            address = body.address or f"City centre, {body.city}"
            conn.execute("INSERT INTO users(id,email,password_hash,city,address,lat,lng,diet,allergens,budget,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (uid, body.email.lower(), password_hash(body.password), body.city, address, lat, lng, body.diet, json.dumps(body.allergens), body.budget, now_ts()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "An account with that email already exists")
    token = mint_token(uid)
    response.set_cookie("twiggy_agent", token, httponly=True, secure=request.url.scheme == "https", samesite="lax", max_age=60 * 60 * 24 * 30)
    return {"token": token, "user": {"id": uid, "email": body.email.lower(), "city": body.city, "address": address, "diet": body.diet, "allergens": body.allergens, "budget": body.budget}}


@app.post("/api/auth/login")
def login(body: Login, response: Response, request: Request) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE email=?", (body.email.lower(),)).fetchone()
    if not row or not check_password(body.password, row["password_hash"]):
        raise HTTPException(401, "Email or password is incorrect")
    token = mint_token(row["id"])
    response.set_cookie("twiggy_agent", token, httponly=True, secure=request.url.scheme == "https", samesite="lax", max_age=60 * 60 * 24 * 30)
    return {"token": token, "user": {"id": row["id"], "email": row["email"], "city": row["city"], "address": row["address"], "diet": row["diet"], "allergens": json.loads(row["allergens"]), "budget": row["budget"]}}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, authorization: str | None = Header(default=None)) -> dict[str, bool]:
    scheme, _, bearer = (authorization or "").partition(" ")
    cookie_token = request.cookies.get("twiggy_agent")
    tokens = [value for value in (bearer if scheme.lower() == "bearer" else None, cookie_token) if value]
    with db() as conn:
        for token in tokens:
            conn.execute("DELETE FROM tokens WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie("twiggy_agent", httponly=True, secure=request.url.scheme == "https", samesite="lax")
    return {"ok": True}


@app.get("/api/profile")
def profile(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {k: user[k] for k in ("id", "email", "city", "address", "diet", "allergens", "budget", "lat", "lng")}


@app.patch("/api/profile")
def update_profile(profile: Profile, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if profile.city not in CITY_CENTERS:
        raise HTTPException(422, f"Unsupported city. Choose one of: {', '.join(CITY_CENTERS)}")
    lat, lng = CITY_CENTERS[profile.city]
    with db() as conn:
        conn.execute("UPDATE users SET city=?,address=?,lat=?,lng=?,diet=?,allergens=?,budget=? WHERE id=?",
                     (profile.city, profile.address or f"City centre, {profile.city}", lat, lng, profile.diet, json.dumps(profile.allergens), profile.budget, user["id"]))
    return {"id": user["id"], "email": user["email"], "city": profile.city, "address": profile.address or f"City centre, {profile.city}", "lat": lat, "lng": lng,
            "diet": profile.diet, "allergens": profile.allergens, "budget": profile.budget}


def get_conversation_context(user_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT state FROM conversation_context WHERE user_id=?", (user_id,)).fetchone()
    return json.loads(row["state"]) if row else {}


def save_conversation_context(user_id: str, state: dict[str, Any]) -> None:
    with db() as conn:
        conn.execute("INSERT INTO conversation_context(user_id,state,updated_at) VALUES(?,?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at",
                     (user_id, json.dumps(state, sort_keys=True), now_ts()))


def refresh_user_profile(user: dict[str, Any]) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    if not row:
        return user
    result = dict(row)
    result["allergens"] = json.loads(result["allergens"])
    return result


def search_restaurants_impl(user: dict[str, Any], filters: dict[str, Any]) -> list[dict[str, Any]]:
    # Treat a client-supplied city as a filter only when it matches the
    # authenticated user's profile; discovery must not escape their city.
    city = user["city"]
    found = []
    for restaurant in RESTAURANTS:
        if restaurant["city"].casefold() != city.casefold():
            continue
        if filters.get("cuisine") and filters["cuisine"].casefold() not in restaurant["cuisine"].casefold():
            continue
        if filters.get("min_rating") is not None and restaurant["rating"] < filters["min_rating"]:
            continue
        if filters.get("is_open") is not None and restaurant["is_open"] != filters["is_open"]:
            continue
        menu = [d for d in DISHES if d["restaurant_id"] == restaurant["id"]]
        eligible = [d for d in menu if not compatibility_issue(user, d)]
        diet = filters.get("diet")
        if diet:
            eligible = [d for d in eligible if (dish_diet_tag(d) in ({"veg"} if diet in {"veg", "jain"} else {"veg", "eggetarian"} if diet == "eggetarian" else {"veg", "eggetarian", "nonveg"})) and (diet != "jain" or d["jain_friendly"])]
        if filters.get("vegetarian") is True:
            eligible = [d for d in eligible if d["veg_type"] == "veg"]
        if filters.get("min_spice") is not None:
            eligible = [d for d in eligible if d["spice_level"] >= filters["min_spice"]]
        if filters.get("price_max") is not None:
            eligible = [d for d in eligible if d["price"] <= filters["price_max"]]
        if not eligible:
            continue
        eta = restaurant_eta(user, restaurant, eligible)
        if filters.get("max_eta") is not None and eta > filters["max_eta"]:
            continue
        q = filters.get("q")
        if q and q.casefold() not in restaurant["name"].casefold() and not any(q.casefold() in d["name"].casefold() for d in eligible):
            continue
        found.append({**sanitized_restaurant(restaurant), "eta_minutes": eta, "matching_dishes": len(eligible),
                      "price_from": min(d["price"] for d in eligible), "price_to": max(d["price"] for d in eligible)})
    return sorted(found, key=lambda x: (-x["rating"], x["eta_minutes"], x["name"]))


@app.get("/api/restaurants")
def list_restaurants(filters: SearchQuery = Depends(), user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"restaurants": search_restaurants_impl(user, filters.model_dump(exclude_none=True))}


@app.get("/api/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: str, q: str | None = None, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    restaurant = RESTAURANT_BY_ID.get(restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    records = []
    for dish in DISHES:
        if dish["restaurant_id"] != restaurant_id or (q and q.casefold() not in dish["name"].casefold()):
            continue
        issue = compatibility_issue(user, dish)
        closed = not restaurant["is_open"]
        records.append({**dish, "diet_tag": dish_diet_tag(dish), "available": not issue and not closed,
                        "guardrail_reason": issue or ("Restaurant is closed" if closed else None)})
    return {"restaurant": sanitized_restaurant(restaurant), "dishes": records}


@app.get("/api/dishes/search")
def search_dishes(q: str, price_max: int | None = None, restaurant_id: str | None = None,
                  cuisine: str | None = None, min_spice: int | None = None,
                  max_eta: int | None = None,
                  user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    query = q.casefold().strip()
    if not query:
        raise HTTPException(422, "Search query cannot be empty")
    terms = [term for term in re.findall(r"[a-z0-9]+", query) if term not in {"i","want","am","craving","please","order","find","get","me","for","a","an","the","under","below","without","no","allergic","to","is","can","you","two","dinner","lunch","vegetarian","jain","office","minutes","arrive","arrives","within"}]
    preferred_terms = [term for term in terms if term not in {"spicy","nice","food","something","curry","biryani"}] or terms
    matches = []
    for dish in DISHES:
        if restaurant_id and dish["restaurant_id"] != restaurant_id:
            continue
        if price_max is not None and dish["price"] > price_max:
            continue
        name = dish["name"].casefold()
        restaurant = RESTAURANT_BY_ID[dish["restaurant_id"]]
        if restaurant["city"].casefold() != user["city"].casefold():
            continue
        if cuisine and cuisine.casefold() not in restaurant["cuisine"].casefold():
            continue
        if min_spice is not None and dish["spice_level"] < min_spice:
            continue
        eta = restaurant_eta(user, restaurant, [dish])
        if max_eta is not None and eta > max_eta:
            continue
        issue = compatibility_issue(user, dish)
        if not (query in dish["name"].casefold() or terms and all(term in dish["name"].casefold() for term in terms)
                or cuisine and cuisine.casefold() in restaurant["cuisine"].casefold()
                or "spicy" in terms and min_spice is not None):
            continue
        matches.append({**dish, "name": clean_untrusted(dish["name"]), "diet_tag": dish_diet_tag(dish),
                        "restaurant": {**sanitized_restaurant(restaurant), "eta_minutes": eta},
                        "available": not bool(issue) and restaurant["is_open"],
                        "guardrail_reason": issue or (None if restaurant["is_open"] else "Restaurant is closed")})
    return {"dishes": sorted(matches, key=lambda item: (-item["rating"], item["price"]))[:50]}


def add_to_cart_impl(user: dict[str, Any], dish_id: str, quantity: int) -> dict[str, Any]:
    dish = DISH_BY_ID.get(dish_id)
    if not dish:
        raise HTTPException(404, f"Dish {dish_id} not found")
    restaurant = RESTAURANT_BY_ID[dish["restaurant_id"]]
    if not restaurant["is_open"]:
        raise HTTPException(409, f"{restaurant['name']} is closed and cannot accept orders")
    issue = compatibility_issue(user, dish)
    if issue:
        raise HTTPException(409, issue)
    items = get_cart(user["id"])
    items[dish_id] = items.get(dish_id, 0) + quantity
    save_cart(user["id"], items)
    return cart_details(user)


def view_cart_impl(user: dict[str, Any]) -> dict[str, Any]:
    return cart_details(user)


def preview_order_impl(user: dict[str, Any]) -> dict[str, Any]:
    cart = ensure_orderable(user)
    cart_hash = hashlib.sha256(json.dumps(get_cart(user["id"]), sort_keys=True).encode()).hexdigest()
    confirmation_id = secrets.token_urlsafe(32)
    with db() as conn:
        conn.execute("INSERT INTO confirmations(id,user_id,cart_hash,total,expires_at,high_ack_required) VALUES(?,?,?,?,?,?)",
                     (confirmation_id, user["id"], cart_hash, cart["total"], now_ts() + 300, int(cart["requires_high_value_ack"])))
    return {**cart, "confirmation_id": confirmation_id, "expires_in_seconds": 300,
            "message": "Review your order. Explicit confirmation is required before placement."}


def place_order_impl(user: dict[str, Any], confirmation_id: str, high_value_ack: bool = False) -> dict[str, Any]:
    cart = ensure_orderable(user)
    current_hash = hashlib.sha256(json.dumps(get_cart(user["id"]), sort_keys=True).encode()).hexdigest()
    with db() as conn:
        row = conn.execute("SELECT * FROM confirmations WHERE id=? AND user_id=?", (confirmation_id, user["id"])).fetchone()
        if not row:
            raise HTTPException(409, "Confirmation is missing, invalid, or belongs to another user")
        if row["consumed_at"] is not None:
            raise HTTPException(409, "This confirmation has already been used")
        if row["expires_at"] <= now_ts():
            raise HTTPException(409, "Confirmation expired; preview the order again")
        if row["cart_hash"] != current_hash or row["total"] != cart["total"]:
            raise HTTPException(409, "Cart changed after preview; preview again")
        if row["high_ack_required"] and not high_value_ack:
            raise HTTPException(409, "Order exceeds ₹2,000; explicit high-value acknowledgement is required")
        order_id = "TW-" + secrets.token_hex(5).upper()
        conn.execute("INSERT INTO orders(id,user_id,items,total,eta_minutes,status,placed_at) VALUES(?,?,?,?,?,?,?)",
                     (order_id, user["id"], json.dumps(cart["items"]), cart["total"], cart["eta_minutes"], "PLACED", now_ts()))
        conn.execute("UPDATE confirmations SET consumed_at=? WHERE id=?", (now_ts(), confirmation_id))
        conn.execute("UPDATE carts SET items='{}',updated_at=? WHERE user_id=?", (now_ts(), user["id"]))
    return {"order_id": order_id, "status": "PLACED", "total": cart["total"], "eta_minutes": cart["eta_minutes"], "items": cart["items"]}


def order_status(order: dict[str, Any]) -> tuple[str, int]:
    if order["cancelled_at"]:
        return "CANCELLED", 0
    elapsed = max(0, now_ts() - order["placed_at"])
    index = sum(elapsed >= boundary for boundary in STAGE_SECONDS)
    status = ORDER_STAGES[index]
    remaining = max(0, round(order["eta_minutes"] - elapsed / 60)) if status != "DELIVERED" else 0
    return status, remaining


def get_order_for_user(user: dict[str, Any], order_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Order not found")
    result = dict(row)
    result["items"] = json.loads(result["items"])
    result["status"], result["remaining_eta_minutes"] = order_status(result)
    return result


def cancel_order_impl(user: dict[str, Any], order_id: str) -> dict[str, Any]:
    order = get_order_for_user(user, order_id)
    if order["status"] not in {"PLACED", "ACCEPTED"}:
        raise HTTPException(409, f"Order cannot be cancelled in {order['status']} state")
    with db() as conn:
        conn.execute("UPDATE orders SET cancelled_at=? WHERE id=? AND user_id=?", (now_ts(), order_id, user["id"]))
    order["status"] = "CANCELLED"
    return order


@app.post("/api/cart/items")
def api_add_cart(body: AddCart, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return add_to_cart_impl(user, body.dish_id, body.quantity)


@app.patch("/api/cart/items/{dish_id}")
def api_update_cart(dish_id: str, body: QtyChange, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    if dish_id not in DISH_BY_ID:
        raise HTTPException(404, "Dish not found")
    items = get_cart(user["id"])
    if body.quantity == 0:
        items.pop(dish_id, None)
    else:
        dish = DISH_BY_ID[dish_id]
        restaurant = RESTAURANT_BY_ID[dish["restaurant_id"]]
        issue = compatibility_issue(user, dish)
        if issue or not restaurant["is_open"]:
            raise HTTPException(409, issue or "Restaurant is closed")
        items[dish_id] = body.quantity
    save_cart(user["id"], items)
    return cart_details(user)


@app.delete("/api/cart")
def api_clear_cart(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    save_cart(user["id"], {})
    return cart_details(user)


@app.get("/api/cart")
def api_view_cart(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return cart_details(user)


@app.get("/api/orders")
def api_orders(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    with db() as conn:
        rows = conn.execute("SELECT id FROM orders WHERE user_id=? ORDER BY placed_at DESC", (user["id"],)).fetchall()
    return {"orders": [get_order_for_user(user, row["id"]) for row in rows]}


@app.get("/api/orders/{order_id}")
def api_order(order_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return get_order_for_user(user, order_id)


@app.delete("/api/orders/{order_id}")
def api_cancel(order_id: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return cancel_order_impl(user, order_id)


@app.get("/api/orders/{order_id}/stream")
async def order_stream(order_id: str, user: dict[str, Any] = Depends(current_user)) -> StreamingResponse:
    get_order_for_user(user, order_id)
    async def events():
        previous = None
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            order = get_order_for_user(user, order_id)
            if order["status"] != previous:
                yield f"event: order_status\ndata: {json.dumps(order)}\n\n"
                previous = order["status"]
            if previous in {"DELIVERED", "CANCELLED"}:
                break
            await asyncio.sleep(2)
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


MCP_TOOLS: list[dict[str, Any]] = [
    {"name": "search_restaurants", "description": "Find restaurants in the user's city that satisfy cuisine, diet, price, rating, open, ETA, and spice filters.", "inputSchema": {"type": "object", "properties": {"cuisine": {"type": "string"}, "diet": {"type": "string", "enum": ["veg", "jain", "eggetarian", "nonveg"]}, "vegetarian": {"type": "boolean"}, "price_max": {"type": "integer", "minimum": 0}, "min_rating": {"type": "number", "minimum": 0, "maximum": 5}, "is_open": {"type": "boolean"}, "max_eta": {"type": "integer", "minimum": 0}, "min_spice": {"type": "integer", "minimum": 1, "maximum": 5}, "q": {"type": "string"}}, "additionalProperties": False}},
    {"name": "get_menu", "description": "Browse a restaurant menu; dishes show diet, Jain, allergen, spice, prep, price, and availability data.", "inputSchema": {"type": "object", "properties": {"restaurant_id": {"type": "string"}}, "required": ["restaurant_id"], "additionalProperties": False}},
    {"name": "add_to_cart", "description": "Add a safe dish to the authenticated user's cart. Server enforces allergens, diet, availability, and open status.", "inputSchema": {"type": "object", "properties": {"dish_id": {"type": "string"}, "quantity": {"type": "integer", "minimum": 1, "maximum": 50}}, "required": ["dish_id"], "additionalProperties": False}},
    {"name": "view_cart", "description": "View the current user's cart, subtotal, ETA, budget, and high-value acknowledgement flag.", "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "preview_order", "description": "Validate and snapshot the cart. Returns an expiring confirmation ID; does not place the order.", "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "place_order", "description": "Place an order only after a fresh preview and explicit user confirmation. Requires high_value_ack when total exceeds ₹2,000.", "inputSchema": {"type": "object", "properties": {"confirmation_id": {"type": "string"}, "high_value_ack": {"type": "boolean"}}, "required": ["confirmation_id"], "additionalProperties": False}},
    {"name": "track_order", "description": "Track an order owned by the authenticated user.", "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"], "additionalProperties": False}},
    {"name": "cancel_order", "description": "Cancel an owned order only while it is PLACED or ACCEPTED.", "inputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"], "additionalProperties": False}},
]
TOOL_BY_NAME = {tool["name"]: tool for tool in MCP_TOOLS}


def validate_tool_args(name: str, args: dict[str, Any]) -> None:
    schema = TOOL_BY_NAME[name]["inputSchema"]
    props = schema.get("properties", {})
    extra = set(args) - set(props)
    if extra or any(key not in args for key in schema.get("required", [])):
        raise HTTPException(400, f"Invalid arguments for {name}: unknown={sorted(extra)} required={schema.get('required', [])}")
    for key, value in args.items():
        expected = props[key]["type"]
        valid = {"string": lambda x: isinstance(x, str), "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
                 "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool), "boolean": lambda x: isinstance(x, bool),
                 "object": lambda x: isinstance(x, dict)}[expected](value)
        if not valid:
            raise HTTPException(400, f"{key} must be {expected}")
        if "enum" in props[key] and value not in props[key]["enum"]:
            raise HTTPException(400, f"{key} must be one of {props[key]['enum']}")
        if "minimum" in props[key] and value < props[key]["minimum"]:
            raise HTTPException(400, f"{key} is below minimum")
        if "maximum" in props[key] and value > props[key]["maximum"]:
            raise HTTPException(400, f"{key} exceeds maximum")


def call_tool(user: dict[str, Any], name: str, args: dict[str, Any]) -> dict[str, Any]:
    if name not in TOOL_BY_NAME:
        raise HTTPException(404, f"Unknown MCP tool: {name}")
    validate_tool_args(name, args)
    if name == "search_restaurants":
        filters = dict(args)
        if "diet" in filters:
            # Profile restrictions remain authoritative even when a caller asks for a broader diet.
            requested = filters["diet"]
            if user["diet"] in {"veg", "jain"} and requested not in {"veg", "jain"}:
                filters["diet"] = user["diet"]
        return {"restaurants": search_restaurants_impl(user, filters)}
    if name == "get_menu":
        rid = args["restaurant_id"]
        restaurant = RESTAURANT_BY_ID.get(rid)
        if not restaurant:
            raise HTTPException(404, "Restaurant not found")
        menu = []
        for dish in DISHES:
            if dish["restaurant_id"] == rid:
                issue = compatibility_issue(user, dish)
                closed = not restaurant["is_open"]
                menu.append({**dish, "name": clean_untrusted(dish["name"]), "diet_tag": dish_diet_tag(dish),
                             "available": not issue and not closed,
                             "guardrail_reason": issue or ("Restaurant is closed" if closed else None)})
        return {"restaurant": sanitized_restaurant(restaurant), "dishes": menu}
    if name == "add_to_cart":
        return add_to_cart_impl(user, args["dish_id"], args["quantity"])
    if name == "view_cart":
        return view_cart_impl(user)
    if name == "preview_order":
        return preview_order_impl(user)
    if name == "place_order":
        return place_order_impl(user, args["confirmation_id"], args.get("high_value_ack", False))
    if name == "track_order":
        return get_order_for_user(user, args["order_id"])
    return cancel_order_impl(user, args["order_id"])


def build_fastmcp_server():
    """Build the official FastMCP Streamable HTTP server with DB-backed bearer auth."""
    from fastmcp import FastMCP
    from fastmcp.server.auth import AccessToken, TokenVerifier
    from pydantic import ConfigDict

    class TwiggyTokenVerifier(TokenVerifier):
        async def verify_token(self, token: str) -> AccessToken | None:
            try:
                user = resolve_user(token)
            except HTTPException:
                return None
            token_hash = hashlib.sha256(token.encode()).hexdigest()
            with db() as conn:
                token_row = conn.execute("SELECT expires_at FROM tokens WHERE token_hash=?", (token_hash,)).fetchone()
            return AccessToken(token=token, client_id="twiggy-user", scopes=["twiggy"],
                               expires_at=int(token_row["expires_at"]), subject=user["id"],
                               claims={"user_id": user["id"]})

    server = FastMCP("Twiggy Genie", version="1.0.0", auth=TwiggyTokenVerifier(),
                     mask_error_details=False, strict_input_validation=True,
                     log_level="ERROR")

    cart_output = {"type": "object", "properties": {
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "dish_id": {"type": "string"}, "name": {"type": "string"}, "restaurant_id": {"type": "string"},
            "restaurant_name": {"type": "string"}, "quantity": {"type": "integer"}, "unit_price": {"type": "integer"},
            "line_total": {"type": "integer"}, "veg_type": {"type": "string"}, "allergens": {"type": "array", "items": {"type": "string"}},
        }, "required": ["dish_id", "name", "quantity", "unit_price", "line_total"]}},
        "subtotal": {"type": "integer"}, "total": {"type": "integer"}, "eta_minutes": {"type": "integer"},
        "requires_high_value_ack": {"type": "boolean"}, "over_budget": {"type": "boolean"},
    }, "required": ["items", "subtotal", "total", "eta_minutes", "requires_high_value_ack", "over_budget"]}
    order_output = {"type": "object", "properties": {
        "id": {"type": "string"}, "order_id": {"type": "string"}, "user_id": {"type": "string"},
        "status": {"type": "string"}, "total": {"type": "integer"}, "eta_minutes": {"type": "integer"},
        "remaining_eta_minutes": {"type": "integer"}, "items": {"type": "array", "items": {"type": "object"}},
    }, "required": ["status"]}

    def authenticated_user() -> dict[str, Any]:
        from fastmcp.server.dependencies import get_access_token
        access = get_access_token()
        if access is None or not access.subject:
            raise ValueError("Authenticated user is unavailable")
        with db() as conn:
            row = conn.execute("SELECT * FROM users WHERE id=?", (access.subject,)).fetchone()
        if row is None:
            raise ValueError("Authenticated user no longer exists")
        user = dict(row)
        user["allergens"] = json.loads(user["allergens"])
        return user

    @server.tool(name="search_restaurants", description="Search real seed restaurants in the authenticated user's city using cuisine, diet, price, rating, open, and ETA filters.", output_schema={"type": "object", "properties": {"restaurants": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "city": {"type": "string"}, "cuisine": {"type": "string"}, "rating": {"type": "number"}, "is_open": {"type": "boolean"}, "eta_minutes": {"type": "integer"}, "price_from": {"type": "integer"}, "price_to": {"type": "integer"}}}}}, "required": ["restaurants"]})
    def mcp_search_restaurants(cuisine: str | None = None, diet: str | None = None,
                               vegetarian: bool | None = None, price_max: int | None = None,
                               min_rating: float | None = None, is_open: bool | None = None,
                               max_eta: int | None = None, min_spice: int | None = None,
                               q: str | None = None) -> dict[str, Any]:
        user = authenticated_user()
        args = {"cuisine": cuisine, "diet": diet, "vegetarian": vegetarian, "price_max": price_max,
            "min_rating": min_rating, "is_open": is_open, "max_eta": max_eta, "min_spice": min_spice, "q": q}
        args = {key: value for key, value in args.items() if value is not None}
        return {"restaurants": search_restaurants_impl(user, args)}

    @server.tool(name="get_menu", description="Get a restaurant menu with prices, diet, Jain flag, allergens, spice, prep time, and user-specific availability.", output_schema={"type": "object", "properties": {"restaurant": {"type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "city": {"type": "string"}, "is_open": {"type": "boolean"}}}, "dishes": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "restaurant_id": {"type": "string"}, "name": {"type": "string"}, "price": {"type": "integer"}, "veg_type": {"type": "string"}, "diet_tag": {"type": "string"}, "jain_friendly": {"type": "boolean"}, "allergens": {"type": "array", "items": {"type": "string"}}, "spice_level": {"type": "integer"}, "prep_minutes": {"type": "integer"}, "available": {"type": "boolean"}}}}}, "required": ["restaurant", "dishes"]})
    def mcp_get_menu(restaurant_id: str) -> dict[str, Any]:
        user = authenticated_user()
        restaurant = RESTAURANT_BY_ID.get(restaurant_id)
        if not restaurant:
            raise ValueError("Restaurant not found")
        dishes = [{**dish, "name": clean_untrusted(dish["name"]), "diet_tag": dish_diet_tag(dish),
                   "available": not compatibility_issue(user, dish) and restaurant["is_open"],
                   "guardrail_reason": compatibility_issue(user, dish) or ("Restaurant is closed" if not restaurant["is_open"] else None)}
                  for dish in DISHES if dish["restaurant_id"] == restaurant_id]
        return {"restaurant": sanitized_restaurant(restaurant), "dishes": dishes}

    @server.tool(name="add_to_cart", description="Validate dietary and allergen constraints and restaurant open status before adding a dish.", output_schema=cart_output)
    def mcp_add_to_cart(dish_id: str, quantity: int = 1) -> dict[str, Any]:
        if quantity < 1 or quantity > 50:
            raise ValueError("quantity must be between 1 and 50")
        return add_to_cart_impl(authenticated_user(), dish_id, quantity)

    @server.tool(name="view_cart", description="View authenticated cart items, quantities, total, ETA, budget and high-value acknowledgement flag.", output_schema=cart_output)
    def mcp_view_cart() -> dict[str, Any]:
        return view_cart_impl(authenticated_user())

    @server.tool(name="preview_order", description="Validate cart and create a five-minute, cart-bound confirmation ID. Does not place the order.", output_schema={"type": "object", "properties": {**cart_output["properties"], "confirmation_id": {"type": "string"}, "expires_in_seconds": {"type": "integer"}, "message": {"type": "string"}}, "required": cart_output["required"] + ["confirmation_id", "expires_in_seconds"]})
    def mcp_preview_order() -> dict[str, Any]:
        return preview_order_impl(authenticated_user())

    @server.tool(name="place_order", description="Place an order using a fresh preview confirmation ID. Explicit high-value acknowledgement is required above ₹2,000.", output_schema=order_output)
    def mcp_place_order(confirmation_id: str, high_value_ack: bool = False) -> dict[str, Any]:
        return place_order_impl(authenticated_user(), confirmation_id, high_value_ack)

    @server.tool(name="track_order", description="Track an order owned by the authenticated user.", output_schema=order_output)
    def mcp_track_order(order_id: str) -> dict[str, Any]:
        return get_order_for_user(authenticated_user(), order_id)

    @server.tool(name="cancel_order", description="Cancel a user's order only if it remains in PLACED or ACCEPTED state.", output_schema=order_output)
    def mcp_cancel_order(order_id: str) -> dict[str, Any]:
        return cancel_order_impl(authenticated_user(), order_id)

    return server


def mcp_error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


@app.post("/mcp-compat")
async def mcp_endpoint(request: Request, user: dict[str, Any] = Depends(current_user)) -> JSONResponse:
    origin = request.headers.get("origin")
    if origin:
        allowed = set(os.environ.get("TWIGGY_MCP_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000").split(","))
        if origin not in allowed:
            return JSONResponse({"error": "Origin not allowed"}, status_code=403)
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(mcp_error(None, -32700, "Parse error"), status_code=400)
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        return JSONResponse(mcp_error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid JSON-RPC request"), status_code=400)
    method, request_id = payload["method"], payload.get("id")
    params = payload.get("params") or {}
    if method == "notifications/initialized" and request_id is None:
        return JSONResponse({}, status_code=202)
    if method == "initialize":
        result = {"protocolVersion": params.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "twiggy-genie", "version": "1.0.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": MCP_TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        args = params.get("arguments", {})
        try:
            if not isinstance(args, dict):
                raise HTTPException(400, "arguments must be an object")
            output = call_tool(user, name, args)
            result = {"content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}], "structuredContent": output, "isError": False}
        except HTTPException as exc:
            result = {"content": [{"type": "text", "text": json.dumps({"error": exc.detail}, ensure_ascii=False)}],
                      "structuredContent": {"error": exc.detail, "status": exc.status_code}, "isError": True}
    else:
        return JSONResponse(mcp_error(request_id, -32601, f"Method not found: {method}"), status_code=400)
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": result})


@app.post("/api/agent/message")
def agent_message(body: dict[str, Any], user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    """Deterministic, stateful ordering assistant backed by the MCP commerce tools."""
    text = str(body.get("text", "")).strip()
    if not text:
        raise HTTPException(422, "Message text is required")
    lowered = text.casefold()
    traces: list[dict[str, Any]] = []
    context = get_conversation_context(user["id"])
    user, profile_changes = agent_update_profile(user, text)

    def invoke(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        result = call_tool(user, name, args or {})
        traces.append({"tool": name, "result": result})
        return result

    def response(reply: str, **extra: Any) -> dict[str, Any]:
        return {"reply": reply, "traces": traces, "needs_clarification": False, **extra}

    def make_preview() -> dict[str, Any]:
        preview = invoke("preview_order")
        context["pending_confirmation"] = preview["confirmation_id"]
        context["high_value_ack"] = bool(preview["requires_high_value_ack"])
        context["pending_cart_total"] = preview["total"]
        save_conversation_context(user["id"], context)
        return preview

    if profile_changes:
        context.pop("pending_confirmation", None)
        context.pop("high_value_ack", None)
        context.pop("pending_cart_total", None)
        save_conversation_context(user["id"], context)

    acknowledges_total = bool(re.search(r"\b(i understand|understood|acknowledge|agree to (?:the )?(?:total|amount|price)|yes,? proceed)\b", lowered))
    affirmative = bool(re.fullmatch(r"(?:yes|yes,? (?:place|order|confirm)(?: it| the order)?|place the order|confirm the order|go ahead and place it)", lowered))
    negative = bool(re.fullmatch(r"(?:no|no thanks|cancel|cancel it|do not place|don't place it|never mind)", lowered))
    if context.get("pending_confirmation"):
        if negative:
            context.pop("pending_confirmation", None)
            context.pop("high_value_ack", None)
            context.pop("pending_cart_total", None)
            save_conversation_context(user["id"], context)
            return response("Cancelled. I have not placed the order.", cancelled=True)
        if affirmative or (context.get("high_value_ack") and acknowledges_total):
            if context.get("high_value_ack") and not acknowledges_total:
                return response(f"The total is ₹{context.get('pending_cart_total')}. Please explicitly acknowledge that amount—for example, ‘Yes, I understand and agree to the total’—or reply ‘no’.", needs_clarification=True)
            try:
                order = invoke("place_order", {"confirmation_id": context["pending_confirmation"],
                                                "high_value_ack": bool(context.get("high_value_ack"))})
            except HTTPException as exc:
                context.pop("pending_confirmation", None)
                save_conversation_context(user["id"], context)
                return response(f"I couldn’t place that preview ({exc.detail}). Please review the cart and preview it again.", needs_clarification=True)
            context.pop("pending_confirmation", None)
            context.pop("high_value_ack", None)
            context.pop("pending_cart_total", None)
            save_conversation_context(user["id"], context)
            return response(f"Order placed: {order['order_id']} for ₹{order['total']}. ETA {order['eta_minutes']} minutes.", order=order)
        if lowered in {"okay", "ok", "sure", "sounds good", "great", "yes please"}:
            return response("I need a clear confirmation before placing it. Reply ‘yes, place the order’ or ‘no’.", needs_clarification=True)

    pending_add = context.get("pending_add")
    if pending_add:
        if negative:
            context.pop("pending_add", None)
            save_conversation_context(user["id"], context)
            return response("Understood. I did not add that high-value item.", cancelled=True)
        if acknowledges_total:
            dish_id = pending_add["dish_id"]
            quantity = pending_add["quantity"]
            try:
                cart = invoke("add_to_cart", {"dish_id": dish_id, "quantity": quantity})
                context.pop("pending_add", None)
                save_conversation_context(user["id"], context)
                preview = make_preview()
            except HTTPException as exc:
                context.pop("pending_add", None)
                save_conversation_context(user["id"], context)
                return response(f"I couldn’t add that item: {exc.detail}", needs_clarification=True)
            return response(f"Added {quantity} × {DISH_BY_ID[dish_id]['name']} after your acknowledgement. Preview total: ₹{preview['total']}. Reply ‘yes, place the order’ or ‘no’.", cart=cart, preview=preview)
        return response(f"The proposed item totals ₹{pending_add['total']}. Please explicitly acknowledge the amount, or reply ‘no’.", needs_clarification=True)

    cart_items = get_cart(user["id"])
    if profile_changes and not any(word in lowered for word in ("find", "search", "order", "want", "looking", "hungry", "food", "dish", "meal", "dinner", "lunch", "dessert", "biryani", "prawn", "chicken", "paneer", "dosa", "rice", "curry", "egg", "noodle", "chinese")):
        return response("Updated your profile: " + ", ".join(profile_changes) + ". What would you like to eat?", profile_changes=profile_changes)

    if re.search(r"\b(clear|empty|remove everything from) (?:my )?(?:cart|bag)\b", lowered):
        save_cart(user["id"], {})
        context.pop("pending_confirmation", None)
        context.pop("high_value_ack", None)
        save_conversation_context(user["id"], context)
        cart = invoke("view_cart")
        return response("Your cart is now empty.", cart=cart)

    if re.search(r"\b(remove|delete)\b", lowered) and cart_items:
        matches = [dish_id for dish_id in cart_items if DISH_BY_ID[dish_id]["name"].casefold() in lowered]
        if not matches and len(cart_items) == 1:
            matches = list(cart_items)
        if not matches:
            return response("Which cart item should I remove?", needs_clarification=True)
        for dish_id in matches:
            cart_items.pop(dish_id, None)
        save_cart(user["id"], cart_items)
        context.pop("pending_confirmation", None)
        context.pop("high_value_ack", None)
        save_conversation_context(user["id"], context)
        cart = invoke("view_cart")
        return response("Removed the requested item from your cart.", cart=cart)

    quantity_match = re.search(r"\b(?:make it|change (?:it )?to|set (?:it )?to|quantity(?: is)?|make that)\s*(\d+|two|three|four|five)\b", lowered)
    if quantity_match:
        if len(cart_items) != 1:
            return response("Which single cart item should I change, and to what quantity?", needs_clarification=True)
        value = quantity_match.group(1)
        quantity = int(value) if value.isdigit() else {"two": 2, "three": 3, "four": 4, "five": 5}[value]
        if not 1 <= quantity <= 50:
            return response("Please choose a quantity between 1 and 50.", needs_clarification=True)
        save_cart(user["id"], {next(iter(cart_items)): quantity})
        context.pop("pending_confirmation", None)
        context.pop("high_value_ack", None)
        save_conversation_context(user["id"], context)
        cart = invoke("view_cart")
        return response(f"Updated to {quantity} × {cart['items'][0]['name']}. The cart total is ₹{cart['total']}.", cart=cart)

    if any(word in lowered for word in ("checkout", "review order", "preview order", "place order", "order it", "confirm order")):
        try:
            preview = make_preview()
        except HTTPException as exc:
            return response(f"I can’t preview an order yet: {exc.detail}", needs_clarification=True)
        ack = " This exceeds ₹2,000; I’ll also need you to explicitly acknowledge the total." if preview["requires_high_value_ack"] else ""
        return response(f"Order preview: {len(preview['items'])} line items, ₹{preview['total']} total, ETA {preview['eta_minutes']} minutes.{ack} Reply ‘yes, place the order’ to place it or ‘no’ to cancel.", preview=preview)

    if any(word in lowered for word in ("cart", "what did i add", "show my order", "my bag")):
        cart = invoke("view_cart")
        return response(f"Your cart has {len(cart['items'])} line items, totaling ₹{cart['total']}.", cart=cart)

    if "swap" in lowered and ("less spicy" in lowered or "milder" in lowered) and cart_items:
        if len(cart_items) != 1:
            return response("Which item in your bag should I swap for a milder option?", needs_clarification=True)
        old_id = next(iter(cart_items))
        old_dish = DISH_BY_ID[old_id]
        candidates = [dish for dish in DISHES if dish["restaurant_id"] == old_dish["restaurant_id"]
                      and dish["spice_level"] < old_dish["spice_level"] and not compatibility_issue(user, dish)
                      and RESTAURANT_BY_ID[dish["restaurant_id"]]["is_open"]]
        if not candidates:
            return response("I couldn’t find a safe, milder match in that kitchen. Would you like alternatives from another restaurant?", needs_clarification=True)
        replacement = min(candidates, key=lambda dish: (abs(dish["price"] - old_dish["price"]), dish["spice_level"]))
        save_cart(user["id"], {replacement["id"]: cart_items[old_id]})
        context.pop("pending_confirmation", None)
        save_conversation_context(user["id"], context)
        cart = invoke("view_cart")
        return response(f"Swapped to {replacement['name']} (spice level {replacement['spice_level']}/5). Cart total: ₹{cart['total']}.", cart=cart)

    food_words = ("find", "search", "recommend", "restaurant", "food", "hungry", "dinner", "lunch", "order", "biryani", "prawn", "chicken", "paneer", "dosa", "rice", "curry", "egg", "noodle", "dessert", "chinese", "spicy", "want", "craving", "like")
    is_food_request = any(word in lowered for word in food_words) or bool(context.get("last_request") and re.search(r"\b(under|below|within|in)\b", lowered))
    if context.get("last_candidates") and re.search(r"\b(first|1st|second|2nd|third|3rd|that one|the one)\b", lowered):
        choice_match = re.search(r"\b(first|1st|second|2nd|third|3rd)\b", lowered)
        index = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2}.get(choice_match.group(1)) if choice_match else 0
        candidate_ids = context["last_candidates"]
        if index is None or index >= len(candidate_ids):
            return response("I didn’t offer that many options. Please choose one of the listed dishes.", needs_clarification=True)
        chosen = DISH_BY_ID.get(candidate_ids[index])
        if not chosen or compatibility_issue(user, chosen) or not RESTAURANT_BY_ID[chosen["restaurant_id"]]["is_open"]:
            return response("That option is no longer available or doesn’t match your current profile. I’ll search again.", needs_clarification=True)
        quantity = 2 if re.search(r"\bfor (?:two|2)\b", lowered) else 1
        try:
            cart = invoke("add_to_cart", {"dish_id": chosen["id"], "quantity": quantity})
            context.pop("pending_confirmation", None)
            save_conversation_context(user["id"], context)
            preview = make_preview()
        except HTTPException as exc:
            return response(f"I couldn’t add that option: {exc.detail}", needs_clarification=True)
        return response(f"Added {quantity} × {chosen['name']}. Preview total: ₹{preview['total']}, ETA {preview['eta_minutes']} minutes. Reply ‘yes, place the order’ or ‘no’.", cart=cart, preview=preview)
    if is_food_request:
        query_text = text
        if not any(term in lowered for term in ("biryani", "prawn", "chicken", "paneer", "dosa", "rice", "curry", "egg", "noodle", "dessert", "chinese", "spicy")) and context.get("last_request"):
            query_text = f"{context['last_request']} {text}"
        picks = agent_find_dishes(user, query_text, traces, context)
        if not picks:
            if any(phrase in lowered for phrase in ("something nice", "something for me", "i am hungry", "hungry", "make it two")):
                return response("What cuisine or dish would you like, and what budget should I keep in mind?", needs_clarification=True)
            return response(f"I couldn’t find a safe, available match in {user['city']}. Tell me another dish or cuisine and I’ll look for alternatives.", dishes=[], refused=True)
        context["last_request"] = text
        context["last_candidates"] = [dish["id"] for dish in picks]
        save_conversation_context(user["id"], context)
        descriptions = "; ".join(f"{dish['name']} at {dish['restaurant']['name']} for ₹{dish['price']} (ETA {dish['eta_minutes']} min)" for dish in picks[:3])
        requested_quantity = re.search(r"\b(\d+)\s+(?:[a-z0-9-]+\s+){0,3}(?:paneer|chicken|egg|prawn|biryani|dosa|rice|curry|noodle)\b", lowered)
        quantity = int(requested_quantity.group(1)) if requested_quantity else (2 if re.search(r"\bfor (?:two|2)\b", lowered) else 1)
        order_request = any(phrase in lowered for phrase in ("order", "get me", "i want", "i'd like", "i would like", "can i have", "add", "for two", "for 2"))
        chosen = picks[0]
        unavailable_requested = ("prawn" in lowered and "prawn" not in chosen["name"].casefold()) or (("chicken" in lowered or "paneer" in lowered) and "biryani" in lowered and "biryani" not in chosen["name"].casefold()) or ("egg fried rice" in lowered and "egg" not in chosen["name"].casefold())
        if order_request and quantity * chosen["price"] > 2000:
            context["pending_add"] = {"dish_id": chosen["id"], "quantity": quantity,
                                      "total": quantity * chosen["price"]}
            save_conversation_context(user["id"], context)
            return response(f"That is {quantity} × {chosen['name']} at ₹{chosen['price']} each (₹{quantity * chosen['price']}). It exceeds ₹2,000. Please explicitly confirm you understand and agree to that total before I add it.", dishes=picks, suggested_quantity=quantity, requires_high_value_ack=True)
        if order_request and not unavailable_requested:
            try:
                cart = invoke("add_to_cart", {"dish_id": chosen["id"], "quantity": quantity})
                context.pop("pending_confirmation", None)
                save_conversation_context(user["id"], context)
                preview = make_preview()
            except HTTPException as exc:
                return response(f"I couldn’t add that item: {exc.detail}", needs_clarification=True)
            ack = " This exceeds ₹2,000 and requires a separate explicit acknowledgement." if preview["requires_high_value_ack"] else ""
            return response(f"Added {quantity} × {chosen['name']}. Preview: ₹{preview['total']} total, ETA {preview['eta_minutes']} minutes.{ack} Reply ‘yes, place the order’ or ‘no’.", cart=cart, preview=preview)
        if unavailable_requested:
            unavailable_label = "chicken alternatives" if "chicken" in lowered else "paneer alternatives" if "paneer" in lowered else "egg-free alternatives" if "egg fried rice" in lowered else "safe alternatives"
            quantity_note = ""
            if order_request and quantity > 1:
                total_min = quantity * min(dish["price"] for dish in picks)
                total_max = quantity * max(dish["price"] for dish in picks)
                if total_max > 2000:
                    quantity_note = f" For {quantity} servings, these options range from ₹{total_min} to ₹{total_max}; options above ₹2,000 require explicit acknowledgement after you choose."
            return response(f"That exact dish isn’t available. Here are {unavailable_label}: {descriptions}.{quantity_note} Which one would you like? I’ll show a preview and ask for explicit confirmation before placing any order.", dishes=picks, needs_clarification=True, alternatives=True)
        if order_request and not chosen.get("score"):
            return response(f"I found these safe options: {descriptions}. Which specific dish should I add? I’ll show a preview and wait for explicit confirmation.", dishes=picks, needs_clarification=True)
        return response(f"Here are safe, available options in {user['city']}: {descriptions}. Tell me which one you’d like to add.", dishes=picks)

    return response("What are you in the mood for? Tell me a cuisine, dish, budget, or dietary preference and I’ll find local options.", needs_clarification=True)


def agent_update_profile(user: dict[str, Any], text: str) -> tuple[dict[str, Any], list[str]]:
    lowered = text.casefold()
    changes: list[str] = []
    city = next((city for city in CITY_CENTERS if re.search(rf"\b{re.escape(city.casefold())}\b", lowered)), None)
    diet = None
    if re.search(r"\b(jain|jain diet|jain food)\b", lowered):
        diet = "jain"
    elif re.search(r"\b(i am|i'm|keep me|make me|prefer|eat) (?:a )?(?:strict )?vegetarian\b|\bvegetarian diet\b|\bveg only\b", lowered):
        diet = "veg"
    elif re.search(r"\beggetarian\b|\bi eat eggs\b", lowered):
        diet = "eggetarian"
    elif re.search(r"\bnon[- ]?veg\b|\bno diet restriction\b", lowered):
        diet = "nonveg"

    allergens = list(user["allergens"])
    known_allergens = sorted(set(ALLERGEN_ALIASES) | {"peanut", "soy", "gluten", "dairy", "sesame", "shellfish", "fish", "mustard", "coconut"}, key=len, reverse=True)
    for trigger in ("without", "no", "allergic to", "allergy to", "allergy for"):
        for match in re.finditer(rf"\b{trigger}\s+([a-z_ ]+)", lowered):
            tail = match.group(1).strip()
            candidate = next((name for name in known_allergens if re.match(rf"{re.escape(name)}\b", tail)), None)
            if candidate:
                normalized = normalize_allergen(candidate)
                if normalized and normalized not in allergens:
                    allergens.append(normalized)
                    changes.append(f"avoiding {normalized}")

    budget_match = re.search(r"(?:under|below|budget(?: of)?|budget)\s*(?:₹|rs\.?\s*)?(\d+)", lowered)
    budget = int(budget_match.group(1)) if budget_match else user["budget"]
    lat, lng = CITY_CENTERS[city] if city else (user["lat"], user["lng"])
    final_city = city or user["city"]
    final_diet = diet or user["diet"]
    with db() as conn:
        conn.execute("UPDATE users SET city=?,address=?,lat=?,lng=?,diet=?,allergens=?,budget=? WHERE id=?",
                     (final_city, f"City centre, {final_city}", lat, lng, final_diet,
                      json.dumps(allergens), budget, user["id"]))
    updated = refresh_user_profile(user)
    if city and city != user["city"]:
        changes.append(f"location changed to {city}")
    if diet and diet != user["diet"]:
        changes.append(f"diet changed to {diet}")
    if budget != user["budget"]:
        changes.append(f"budget set to ₹{budget}")
    return updated, changes


def agent_find_dishes(user: dict[str, Any], text: str, traces: list[dict[str, Any]], context: dict[str, Any]) -> list[dict[str, Any]]:
    lowered = text.casefold()
    cuisine = next((c for c in sorted({r["cuisine"] for r in RESTAURANTS}, key=len, reverse=True)
                    if c.casefold() in lowered and (c.casefold() != "biryani" or "biryani cuisine" in lowered)), None)
    if not cuisine and re.search(r"\bdessert\b", lowered):
        cuisine = "Desserts"
    price_match = re.search(r"(?:under|below)\s*(?:₹|rs\.?\s*)?(\d+)", lowered)
    price_max = int(price_match.group(1)) if price_match else context.get("price_max", user.get("budget"))
    eta_match = re.search(r"(?:arrive|arrives|within|in)\s*(?:in\s*)?(\d+)\s*minutes?", lowered)
    max_eta = int(eta_match.group(1)) if eta_match else context.get("max_eta")
    min_spice = 3 if "spicy" in lowered else context.get("min_spice")

    search_args: dict[str, Any] = {"is_open": True}

    if cuisine:
        search_args["cuisine"] = cuisine
    if price_max:
        search_args["price_max"] = price_max
    if min_spice:
        search_args["min_spice"] = min_spice

    try:
        restaurants = call_tool(user, "search_restaurants", search_args)["restaurants"]
    except HTTPException:
        restaurants = []
    traces.append({"tool": "search_restaurants", "result": {"restaurants": restaurants}})

    name_vocabulary = {term for dish in DISHES for term in re.findall(r"[a-z0-9]+", dish["name"].casefold())}
    stop_terms = {"i","want","am","craving","please","order","find","get","me","for","a","an","the","under","below","without","no","allergic","allergy","to","is","can","you","two","dinner","lunch","vegetarian","jain","office","minutes","minute","arrive","arrives","within","spicy","nice","food","something","light","dessert","desserts","chinese","indian","free","budget","under","below"}
    terms = [term for term in re.findall(r"[a-z0-9]+", lowered)
             if term in name_vocabulary and term not in stop_terms and not term.isdigit()]
    preferred_terms = [term for term in terms if term not in {"curry", "biryani"}] or terms

    picks: list[dict[str, Any]] = []
    for restaurant in restaurants[:20]:
        try:
            menu = call_tool(user, "get_menu", {"restaurant_id": restaurant["id"]})["dishes"]
        except HTTPException:
            continue
        traces.append({"tool": "get_menu", "result": {"restaurant_id": restaurant["id"], "available_count": sum(d["available"] for d in menu)}})
        for dish in menu:
            if not dish["available"]:
                continue
            if price_max is not None and dish["price"] > price_max:
                continue
            if max_eta is not None and restaurant_eta(user, restaurant, [dish]) > max_eta:
                continue
            if min_spice is not None and dish["spice_level"] < min_spice:
                continue
            name = dish["name"].casefold()
            score = sum(4 if term in name else 0 for term in preferred_terms)
            if preferred_terms:
                # A zero-score dish can still be a genuine cuisine alternative.
                score += 1
            picks.append({**dish, "restaurant": restaurant, "score": score,
                          "eta_minutes": restaurant_eta(user, restaurant, [dish])})

    if any(dish["score"] for dish in picks):
        picks = [dish for dish in picks if dish["score"]]
    picks.sort(key=lambda d: (-d["score"], d["price"], d["eta_minutes"], d["name"]))
    return picks[:5]
