# Architecture

## Stack decision

The assignment recommends Next.js/TypeScript + Postgres and permits a Python FastAPI + FastMCP backend paired with React or Next.js. The implemented alternative is React/Vite + FastAPI + SQLite + FastMCP. It does not include the MCP TypeScript SDK or Vercel AI SDK; the Genie chat uses an optional OpenAI-compatible LLM tool-calling agent (`llm_agent.py`) with deterministic rule-based fallback. The current SQLite design is single-instance. Use managed Postgres before scaling horizontally, and validate MCP behavior against the intended remote host and client ecosystem before production.

## Current runtime

The project uses a React/Vite customer interface with a Python FastAPI service. Both commerce routes and MCP tools call shared service functions in `main.py`; the browser uses the same `/mcp` tools for cart mutations, previews, and order placement. `dataset.py` loads the seed JSON as read-only data from `TWIGGY_DATA_DIR` (default: `./data` beside the app, bundled in the repository for reproducible deployment); an external dataset path can be supplied through the environment variable.

## Data model

SQLite stores users, opaque bearer-token hashes, per-user carts, order confirmations, and orders. Restaurants and dishes are immutable dataset records keyed by their supplied IDs. User IDs scope every mutable resource and order query. `TWIGGY_DB_PATH` configures the database location. SQLite uses WAL, full synchronous mode, and restrictive database-file permissions. The production Compose setup mounts a persistent named volume and is explicitly single-instance; multi-instance deployments need managed Postgres or equivalent shared transactional storage.

## Container and frontend serving

The multi-stage Docker image builds the React bundle and runs FastAPI as a non-root UID/GID. Its entrypoint can initialize the mounted database directory as root, then drops to the `twiggy` user before starting the application. Compose mounts the original dataset directory at `/app/data:ro`, excluded from the build context, and the named DB volume at `/var/lib/twiggy`. The process UID/GID must have read permission on the mounted source files; the data is not chmodded or duplicated. For Railway, mount its persistent volume at `/var/lib/twiggy` and upload the external dataset under its `data` subdirectory; SQLite and the read-only dataset then share that volume. Railway's `PORT` environment variable selects the HTTP listener port. FastAPI serves the built UI and API on one origin, so production browser `/api` and `/mcp` calls are same-origin. Vite's localhost proxy is development-only. Caddy is configured to terminate TLS automatically, apply basic response security headers, and proxy to FastAPI; that self-hosted Compose/Caddy path is optional and is not used by the live Vercel Hobby + Turso deployment (public HTTPS is provided by Vercel). Compose binds the backend HTTP port to loopback.

## Request and identity flow

`POST /api/eval/token` accepts the required diet enum (`veg`, `jain`, `eggetarian`, `nonveg`), allergens, city, and budget. It creates a unique test user centered in that city and returns an opaque bearer token. Normal sign-up/login use salted PBKDF2 password hashes and opaque bearer tokens whose SHA-256 hashes are stored server-side. Every API/MCP tool call resolves the token to a user before accessing mutable state.

## Commerce and ETA

Restaurant search filters the actual seed data by city, cuisine, menu/diet compatibility, price, rating, open state, name/dish query, and ETA. Haversine distance between city/profile and restaurant coordinates is multiplied by 3.5 minutes/km, then dish prep minutes are added. Menus include dataset price, diet, Jain-friendly flag, spice, allergens, prep time, and an availability decision for the current profile.

## Guardrails and order confirmation

1. Normalize common allergen aliases (`groundnut`/`peanut`, `milk`/`dairy`, `wheat`/`gluten`, etc.); treat egg dishes as egg-containing.
2. Enforce diet compatibility server-side (Jain requires veg + Jain-friendly; veg allows veg; eggetarian allows veg/egg; nonveg allows all categories).
3. Reject closed restaurant dishes on add, preview, and placement.
4. Preview creates a cryptographically random confirmation ID, five-minute expiry, user binding, canonical sorted-cart SHA-256, and total snapshot.
5. Placement revalidates the cart and restaurant state, confirmation owner, expiry, one-time use, cart hash, and total. Totals above ₹2,000 require explicit `high_value_ack`.
6. Order reads and cancellation require matching user ownership. Only PLACED and ACCEPTED orders may be cancelled.

Restaurant descriptions are untrusted fields. Invisible formatting/control characters are removed at the presentation boundary. Structured IDs, prices, dietary flags, and allergens drive decisions; free text is not interpreted as instructions.

## MCP transport

`POST /mcp` uses FastMCP's official stateless Streamable HTTP ASGI transport and exposes all eight assignment tool names with schemas, database-backed bearer authentication, structured errors, and per-call responses. The endpoint does not retain session state; durable state is in SQLite. An Origin header is checked against `TWIGGY_MCP_ALLOWED_ORIGINS`; missing Origin is accepted. Local regression coverage and container checks validate authentication, listing, and end-to-end tool use; public-host reachability and production TLS remain to be verified after a target is selected. MCP body/header mismatch behavior for the latest protocol drafts has not been separately validated.

## Order lifecycle and streaming

Lifecycle is computed from `placed_at` rather than background timers: 0–15s PLACED, 15–45s ACCEPTED, 45–90s PREPARING, 90–150s OUT_FOR_DELIVERY, then DELIVERED. Cancellation is allowed only in PLACED/ACCEPTED. `GET /api/orders/{id}/stream` emits named `order_status` SSE events only when the status changes and checks user ownership first; the React client listens with `addEventListener('order_status', ...)`, updates the live status panel, and hides the cancel button once delivered or cancelled.

## Genie interface

The customer app is a responsive restaurant discovery/menu/cart surface with a friendly conversational assistant. SQLite stores per-user context. `POST /api/agent/message` (and the SSE `/api/agent/stream` wrapper) dispatches to `llm_agent.llm_agent_message()` when an LLM provider key is configured, otherwise to `rule_based_agent_message()`. Both modes update profile constraints, call the same authenticated MCP commerce functions, support cart modifications, create previews, and require explicit conversational confirmation. The LLM mode sends the eight MCP tool schemas as OpenAI-compatible function tools, restricts `place_order` in code to turns with a previously shown preview and explicit confirmation, supplies time/weather/profile/recent-order context, and treats dataset descriptions as untrusted data. Groq is supported through `GROQ_API_KEY`; the current local session and latest evaluation used rules mode, not Groq. The deterministic agent supports tested Hinglish ordering, clarification, and suggestion intents, though its responses can mix English and Hindi. It does not use the Vercel AI SDK.

### Natural-language dish resolution (rule-based fallback)

`agent_find_dishes` resolves natural-language dish requests deterministically:

1. Strip allergen-avoidance phrases (`"no peanuts"`, `"allergic to soy"`, `"without dairy"`), city names, cuisine words, restaurant-name tokens, and filler words before extracting dish terms.
2. Correct obvious typos and plurals against the real dish-name vocabulary (`msala` → `masala`, `biryanis` → `biryani`) with first-letter constrained fuzzy matching, then echo the corrected full request (e.g., `"you asked for mysore masala dosa"`). Unknown dish-like words (e.g., `"pizza"`) are tracked separately and refused cleanly instead of triggering unrelated picks.
3. Require **all** requested dish terms to appear in a dish name for an exact match; partial matches no longer let a single generic word such as `masala` select Paneer Butter Masala.
4. Scan every open restaurant returned for the user's city, apply profile compatibility/open/price/ETA/spice filters, and distinguish profile-blocked exact matches from missing dishes.
5. When the exact dish is blocked (e.g., Jain profile + non-Jain-friendly Mysore Masala Dosa, allergen egg + Egg Fried Rice), return a warm, specific explanation and safe, relevant alternatives without mutating the cart.
6. When no exact dish exists, offer alternatives that match a requested term (e.g., chicken or paneer dishes), use relevant category fallbacks (biryani unavailable → veg rice dishes), or state clearly that nothing relevant was found. Unrelated cheapest dishes are never auto-added or mislabeled as `"<term>-style"` matches.
7. Multi-turn state: adding a second dish keeps existing cart items and refreshes the preview; quantity edits (`"make it two"`) regenerate a cart-bound preview; `"swap the paneer for something less spicy"` verifies the named item is in the bag, selects a similar milder dish (shared meaningful dish-name token, e.g. paneer or dosa — never an unrelated side), and refreshes the preview; confirmations without an active preview are refused with a clarifying prompt; vague requests such as `"something nice"` ask one clarifying question rather than auto-adding a random dish.

### Real eval failure and before/after

During manual Genie chat evaluation on 2026-12-23, dish requests were failing despite the 40-intent suite passing:

- **Before:** `"i want a veg biryani under 300 in Bengaluru"` returned 3 unrelated "closest biryani-style" dishes (Bhel Puri, Dabeli, Bhel Puri Combo) with 0 rice/biryani matches; `"order mysore masala dosa"` on a Jain profile auto-added Paneer Butter Masala (Combo) (1 unintended cart mutation); `"i want to order mysore msala dosa"` only echoed `"mysore"`.
- **Root cause:** only one requested term needed to score, zero-score dishes fell back to widened picks, typos were dropped, and profile-blocked matches were not distinguished from missing dishes.
- **After:** the typo request adds Mysore Masala Dosa and echoes the full phrase; the Jain request performs 0 cart mutations, explains the Jain block, and offers Jain-friendly South Indian alternatives; the Bengaluru veg-biryani request performs 0 cart mutations, states no veg biryani is available, and offers 5 veg rice alternatives under ₹300. Follow-up hardening added multi-item adds, preview regeneration on quantity edits, targeted milder swaps (Paneer Butter Masala Combo → Paneer Butter Masala), clean refusal of unknown dishes, and clarification for vague "something nice" requests. The suite grew to 35 passing tests, including two Hinglish workflow regressions.
- **Before/after M6 metrics:** 40/40 → 40/40 intents, 0/115 → 0/115 violations, 32.02 → 32.27 average tool calls, p50 699.9 → 702.3 ms, p95 1154.0 → 1204.0 ms, $0.00 → $0.00. The supplied-intent evaluation passed before and after; these failures were captured through focused conversational evaluation and are now covered by dedicated regression tests.

## Tests and known gaps

The 37-test unit/integration suite covers data counts, discovery/menu, account signup/login validation, duplicate-email conflicts, wrong-password rejection, logout token invalidation, hashed-password storage, user isolation, dietary/allergen guardrails, high-value acknowledgements, stale/reused confirmations, tracking/cancellation, named order-stream event format and delivered-order cancel rejection, Origin rejection, persistent account/cart/order behavior across app restart, conversational context/consent, typo-tolerant dish resolution, profile-block explanations, honest no-match handling, Hinglish ordering and suggestion flows, multi-turn quantity/swap/multi-item preview flows, unknown-dish refusal, warm greetings/gratitude, and mocked LLM tool-calling/guardrails. The official `fastmcp` 2.14.7 Client has been verified against the live public HTTPS `/mcp` endpoint at `https://twiggy-genie-api-delta.vercel.app/mcp`: bearer-auth `tools/list` returned the exact eight tools and a full `search_restaurants → get_menu → add → view_cart → preview → place → track → cancel` lifecycle succeeded. External desktop UI clients (Claude Desktop/Cursor/Inspector v2) remain untested.

The M6 runner exercises all 40 supplied intents with authenticated MCP HTTP calls and real cart/preview/order state checks for order scenarios; it also smoke-tests all eight tools and isolation. The latest rule-based run reports 40/40 success, 0/115 checked-constraint violations, 32.27 measured tool calls per intent, p50 702.3 ms, p95 1204.0 ms, and $0 estimated model cost. This is a local in-process HTTP verification report, not an external grader or public-endpoint benchmark.

The frontend production build and Python syntax checks pass. The app is deployed live on Vercel Hobby (frontend + Python serverless backend in Mumbai) with Turso's free managed SQLite-compatible database also in Mumbai; no local laptop or tunnel is needed. Live checks verified public HTTPS, CORS/origin allowlists, signup/session/profile/logout, SSE streaming endpoints, Turso persistence across serverless requests, and the public MCP lifecycle. Hidden-grader results remain unknown.
