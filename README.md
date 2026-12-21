# Twiggy Genie

Twiggy Genie is a food discovery and ordering app backed by the supplied Round 2 data. The JSON seed remains external and read-only; configure its directory with `TWIGGY_DATA_DIR`. No dataset files are copied into the app image or changed by the loader.

## Stack choice

The assignment notes recommend a unified Next.js/TypeScript + Postgres stack for a seven-day build and explicitly allow a Python FastAPI + FastMCP backend paired with React or Next.js as an alternative. This repository intentionally uses that Python alternative: React/Vite, FastAPI, SQLite, and FastMCP. It does **not** use Next.js, Postgres, the MCP TypeScript SDK, or the Vercel AI SDK. The assistant is deterministic rule-based logic rather than an LLM-backed agent. SQLite is sufficient for the verified single-instance local deployment, but a production multi-instance deployment should use managed Postgres or equivalent shared transactional storage. This choice avoids a late full-stack rewrite; the trade-off is that hosting and transport conventions must be validated for this Python ecosystem.

## Run locally

Requirements: Python 3.12+ (or a Python version supported by FastAPI), Node.js 20+, and npm.

1. Create a Python environment and install backend dependencies:

   ```sh
   uv venv .venv
   uv pip install --python .venv/bin/python -r requirements.txt
   ```

2. Install frontend dependencies and build/serve:

   ```sh
   npm install
   npm run dev
   ```

3. Before starting the API, point the loader to the supplied original dataset directory (do not copy it):

   ```sh
   export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
   ```

4. In a second terminal with the same `TWIGGY_DATA_DIR`, start the API:

   ```sh
   .venv/bin/uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

The Vite server proxies `/api` and `/mcp` to port 8000. For local startup, set `TWIGGY_DATA_DIR` to the original dataset directory before starting the API. SQLite state defaults to `instance/twiggy.sqlite3` (override with `TWIGGY_DB_PATH`).

## Container deployment

The production image builds the React bundle and serves it from FastAPI, so the browser uses same-origin `/api` and `/mcp` requests (no production Vite proxy or cross-origin token handling). The dataset is mounted from its original directory read-only; it is deliberately excluded from the Docker build context. The app runs as a non-root UID/GID that must be able to read the host dataset. Do not chmod, copy, or bake the source data into the image; select a host UID/GID with read access using `TWIGGY_UID` and `TWIGGY_GID`.

1. Copy `.env.example` to `.env`, set `TWIGGY_DATA_DIR` to the supplied dataset directory, set the UID/GID that can read it, and set `TWIGGY_DOMAIN` to a public DNS name pointed at the host. Permit inbound TCP 80/443 (and UDP 443 for HTTP/3) through the firewall.
2. Run `docker compose up -d --build`. Compose mounts the dataset at `/app/data:ro`, publishes FastAPI only on loopback, and keeps SQLite at `/var/lib/twiggy/twiggy.sqlite3` in the persistent `twiggy-state-v2` named volume. Caddy obtains and renews TLS certificates for `TWIGGY_DOMAIN`, reverse proxies HTTPS to FastAPI, and persists certificate state in `caddy-data`. SQLite uses WAL and full synchronous durability; this setup is for a single API instance, not horizontally scaled replicas.
3. Keep the `.env` file private; configure backups and restore testing for both `twiggy-state-v2` and Caddy's certificate volume. Do not expose the plain HTTP app directly to the internet.
4. Verify `GET /api/health`, authenticated `/mcp` initialize/tool listing and calls, account/cart persistence across container recreation, and frontend ordering from the public origin before announcing deployment.

The container manifest and image have been locally verified. The Caddy HTTPS reverse-proxy configuration parses and validates locally, but no real DNS name/certificate has been provisioned. A public deployment is not complete until the actual host, domain, certificate, production origin, persistent host/volume, and uptime monitoring are configured and checked.

## Data and safety

The app loads all 120 restaurants, 3,000 dishes, and 40 intents from the provided JSON files; IDs remain unchanged. Dish search and restaurant discovery use the dataset's actual city, cuisine, price, rating, open flag, menu, ingredients/allergens, Jain flag, spice, and preparation time. Restaurant delivery ETA is dish prep time plus Haversine distance-based travel at 3.5 minutes/km. City-only profiles are anchored at the corresponding city center.

Diet and allergen rules are enforced server-side when adding to cart and rechecked at preview and placement. Egg dishes are treated as containing egg even if an ingredient list omits it. Jain orders require both veg dishes and a positive Jain-friendly flag. Closed restaurants cannot accept orders. Restaurant descriptions are scrubbed of invisible formatting characters and returned only as data; they are never parsed as instructions.

Order previews create random, five-minute, single-use confirmation IDs bound to the user's cart hash and total. Orders above ₹2,000 require an acknowledgement. Carts, confirmations, and orders are user-scoped. Order status is computed from elapsed time (PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED), so it survives process restarts. The order stream is available at `GET /api/orders/{order_id}/stream`.

## API and evaluation access

Mint an isolated test user token (city must be one of the six seed cities):

```sh
curl -sS -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use the returned token as `Authorization: Bearer <token>` on every API and MCP request. MCP Streamable HTTP is exposed at `POST /mcp`; initialize with JSON-RPC `initialize`, then call `tools/list` or `tools/call`. The eight tools are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`. The endpoint accepts requests without an Origin header; present origins must be on `TWIGGY_MCP_ALLOWED_ORIGINS` (comma-separated). Configure `TWIGGY_CORS_ORIGINS` and `TWIGGY_MCP_ALLOWED_ORIGINS` for your deployed domain.

The local Genie UI calls MCP for direct cart, preview, and order actions. Its assistant is deliberately deterministic (no external model/API key). It persists per-user conversation context, updates city/diet/allergen/budget preferences, searches real menus, offers safe alternatives, supports cart add/remove/clear/quantity operations, and produces an MCP-backed preview. A clear affirmative after a preview is required to place an order; ambiguous consent does not place it, “no” cancels, and high-value orders require an explicit amount acknowledgement. This has been tested against the supplied intents, but it is not a general LLM or Vercel AI SDK implementation; broader free-form language coverage is limited.

## Tests and evaluation

Run backend contract/workflow tests:

```sh
export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s tests -v
```

Build the frontend:

```sh
npm run build
```

Run the reproducible supplied-intent end-to-end evaluation:

```sh
export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
.venv/bin/python evals/run_m6_evals.py --limit 40
```

The script mints isolated users, calls authenticated REST/agent and actual MCP HTTP routes, checks menus and constraints, and verifies cart/preview/confirmation/order state where the scenario calls for it. It also smoke-tests all eight MCP tools and user isolation. Detailed per-intent results are written to `evals/latest-report.json`. Estimated LLM cost is `$0.00` because the implementation uses deterministic local rules, not an external model. This local evaluation is not a public-host or hidden-grader result.

Latest local M6 run: 40/40 supplied intents passed (100% task success, 0/115 checked-constraint violations), 32.02 measured tool calls per intent, p50 436 ms / p95 820.9 ms, and $0.00 estimated model cost per intent. The run exercises the actual authenticated MCP HTTP endpoint in-process and inspects persistent cart/order state. The backend suite passes 21 tests, the production frontend build passes, and Python syntax checks pass. See `evals/latest-report.json` and `COMPLIANCE_AUDIT.md`. These local checks do not establish public DNS/TLS, remote reachability, uptime, or hidden-grader results.

## Deployment note

The container manifest and image have been locally verified, including read-only dataset access and durable-volume behavior. The Caddy HTTPS reverse-proxy configuration parses and validates locally, but no real DNS name/certificate has been provisioned. **Deployment readiness is not claimed.** A public deployment is not complete until a real DNS domain and HTTPS certificate are verified, firewall/reverse-proxy reachability and origin allowlists are checked, persistent storage backups are tested, and required uptime monitoring is active. The currently running local container is a verification environment, not a public deployment.
