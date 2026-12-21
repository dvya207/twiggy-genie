# Architecture

## Stack decision

The assignment recommends Next.js/TypeScript + Postgres and permits a Python FastAPI + FastMCP backend paired with React or Next.js. The implemented alternative is React/Vite + FastAPI + SQLite + FastMCP. It does not include the MCP TypeScript SDK or Vercel AI SDK; the assistant is deterministic rule logic. The current SQLite design is single-instance. Use managed Postgres before scaling horizontally, and validate MCP behavior against the intended remote host and client ecosystem before production.

## Current runtime

The project uses a React/Vite customer interface with a Python FastAPI service. Both commerce routes and MCP tools call shared service functions in `main.py`; the browser uses the same `/mcp` tools for cart mutations, previews, and order placement. `dataset.py` loads the original JSON as read-only data from `TWIGGY_DATA_DIR` (default: `./data` beside the app); the path is configurable and no seed data is copied into the image.

## Data model

SQLite stores users, opaque bearer-token hashes, per-user carts, order confirmations, and orders. Restaurants and dishes are immutable dataset records keyed by their supplied IDs. User IDs scope every mutable resource and order query. `TWIGGY_DB_PATH` configures the database location. SQLite uses WAL, full synchronous mode, and restrictive database-file permissions. The production Compose setup mounts a persistent named volume and is explicitly single-instance; multi-instance deployments need managed Postgres or equivalent shared transactional storage.

## Container and frontend serving

The multi-stage Docker image builds the React bundle and runs FastAPI as a non-root UID/GID. Compose mounts the original dataset directory at `/app/data:ro`, excluded from the build context, and the named DB volume at `/var/lib/twiggy`. The process UID/GID must have read permission on the mounted source files; the data is not chmodded or duplicated. FastAPI serves the built UI and API on one origin, so production browser `/api` and `/mcp` calls are same-origin. Vite's localhost proxy is development-only. Caddy is configured to terminate TLS automatically, apply basic response security headers, and proxy to FastAPI; its config validates locally, but public DNS/certificate issuance is not verified. Compose binds the backend HTTP port to loopback.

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

Lifecycle is computed from `placed_at` rather than background timers: 0–15s PLACED, 15–45s ACCEPTED, 45–90s PREPARING, 90–150s OUT_FOR_DELIVERY, then DELIVERED. `GET /api/orders/{id}/stream` emits SSE events only when the status changes and checks user ownership first.

## Genie interface

The customer app is a responsive restaurant discovery/menu/cart surface with a deterministic conversational assistant. SQLite stores per-user context. The assistant updates profile constraints, searches via authenticated MCP restaurant/menu tools, supports cart modifications, creates previews, and uses an explicit conversational confirmation state. Ambiguous consent is rejected, “no” cancels, and high-value totals require separate acknowledgement. It does not invoke an external LLM or the Vercel AI SDK, so free-form language coverage is limited to tested deterministic intent handling.

## Tests and known gaps

The 21-test unit/integration suite covers data counts, discovery/menu, authentication, user isolation, dietary/allergen guardrails, high-value acknowledgements, stale/reused confirmations, tracking/cancellation, Origin rejection, persistent account/cart/order behavior across app restart, and conversational context/consent. The M6 runner exercises all 40 supplied intents with authenticated MCP HTTP calls and real cart/preview/order state checks for order scenarios; it also smokes all eight tools and isolation. The latest run reports 40/40 success, 0/115 checked-constraint violations, 32.02 measured tool calls per intent, p50 436 ms, p95 820.9 ms, and $0 estimated model cost. This is local in-process HTTP verification, not an external grader or public endpoint test.

The frontend production build and Python syntax checks pass. No public HTTPS deployment, real DNS/host certificate, external reachability, uptime, or hidden-grader result has been verified; deployment readiness is not claimed.
