# Twiggy Genie

Twiggy Genie is a food discovery and ordering app backed by the supplied Round 2 data. The JSON seed remains external and read-only; configure its directory with `TWIGGY_DATA_DIR`. No dataset files are copied into the app image or changed by the loader.

## Stack choice

The assignment notes recommend a unified Next.js/TypeScript + Postgres stack for a seven-day build and explicitly allow a Python FastAPI + FastMCP backend paired with React or Next.js as an alternative. This repository intentionally uses that Python alternative: React/Vite, FastAPI, SQLite, and FastMCP. It does **not** use Next.js, Postgres, the MCP TypeScript SDK, or the Vercel AI SDK. The Genie chat agent supports an **optional LLM-backed tool-calling mode** (`llm_agent.py`, OpenAI-compatible chat/completions API) over the exact same eight MCP tools; with no API key configured it falls back to deterministic rule-based logic. All guardrails stay in deterministic server-side code either way. SQLite is sufficient for the verified single-instance local deployment, but a production multi-instance deployment should use managed Postgres or equivalent shared transactional storage. This choice avoids a late full-stack rewrite; the trade-off is that hosting and transport conventions must be validated for this Python ecosystem.

## Run locally

Requirements: Python 3.12+, Node.js 20+, and npm. Keep the supplied dataset in its original folder; the app reads it from `TWIGGY_DATA_DIR`.

### Windows (PowerShell)

Run these commands from the repository folder. Replace the dataset example with the folder that contains `restaurants.json`, `dishes.json`, and `intents.json`:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install
$env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Leave the API running. In a second PowerShell window, change to the repository folder and start the frontend:

```powershell
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://127.0.0.1:5173`). The API health check is `http://127.0.0.1:8000/api/health`. The PowerShell dataset variable applies only to the window where it was set, so set it again in that window if you restart the API.

### macOS / Linux

From the repository folder, create the environment and install dependencies:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install
export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In a second terminal, run `npm run dev` from the repository folder and open the Vite URL printed in the terminal.

The Vite server proxies `/api` and `/mcp` to port 8000. SQLite state defaults to `instance/twiggy.sqlite3` (override with `TWIGGY_DB_PATH`).

### Accounts, sign-in and local SQLite database

- **Visible sign-in/sign-up UI (account gate):** When signed out, the dashboard, restaurant list, chat and cart are not rendered at all. Instead the page shows **Sign up** and **Sign in** tabs that ask only for **email and password** (password at least 8 characters) — no food-profile fields on the first page. Creating an account calls `POST /api/auth/signup` with default profile values and does **not** open the dashboard: the temporary signup session is cleared, the card switches to the **Sign in** tab with `Account created for <email>. Please sign in to open your dashboard.` (email prefilled, password empty), and a page reload stays on the gate. If the email already exists (`409`), the UI switches directly to the **Sign in** tab and shows `An account with this email already exists. Please sign in with your password.` Signing in calls `POST /api/auth/login` and opens the dashboard. On load the app checks `GET /api/auth/session` and only opens the dashboard when the HttpOnly `twiggy_agent` cookie maps to a registered account (guest/eval tokens are rejected with 401). The first sign-in after signup auto-opens the **Your food profile** popup so the user can set delivery city, delivery address, diet preference (`veg`, `jain`, `eggetarian`, `nonveg`), allergens and default budget; the popup reloads from `GET /api/profile` and saves to SQLite via `PATCH /api/profile`, also reachable any time from the header `Your food profile` button or `Edit preferences`. Signing out calls `POST /api/auth/logout` (deletes the session token server-side, clears the cookie) and returns to the gate. The public `/api/eval/token` and `/api/agent/token` guest endpoints still exist for the evaluator and API smoke tests; the browser UI no longer auto-creates a guest session.
- **What is stored where:** The supplied JSON files are the read-only restaurant, dish, and intent dataset. The app's local SQLite database is `instance/twiggy.sqlite3`; it stores user profiles, session-token hashes, carts, confirmations, orders, and conversation context. Accounts, carts, and orders persist across API restarts. `.env` and `instance/` are gitignored and should not be committed.
- **Viewing SQLite for a demo:** The database is not shown in the Twiggy Genie webpage. On Windows, open `instance\twiggy.sqlite3` from the repository folder using [DB Browser for SQLite](https://sqlitebrowser.org/dl/). Choose **Browse Data**, then select **orders** to show a test order saved in the database. If the table is empty, place an order in the app and refresh the database view. You can show **Database Structure** to show the table names.
- **Protect account data:** Do not present or share the `users` or `tokens` tables, screenshots of them, or raw database files. They can contain email addresses, delivery details, password hashes, and authentication data. Use a test order and the `orders` table for a demo. Database rows are not returned by the browser UI or public API.

### Optional LLM-backed Genie chat

Set one of `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, or `OPENAI_API_KEY` (or `TWIGGY_LLM_API_KEY` with `TWIGGY_LLM_PROVIDER=gemini|groq|openrouter|openai`) before starting the API to enable natural LLM tool-calling for the Genie chat. Optional overrides: `TWIGGY_LLM_MODEL`, `TWIGGY_LLM_BASE_URL`, and `TWIGGY_LLM_ENABLED=0` to force rule-based mode. `GET /api/health` reports the active mode in `agent` (`llm:<provider>:<model>` or `rules`). The LLM can only call the eight MCP tools, is told that dataset descriptions are untrusted data, and is blocked by server-side code from calling `place_order` without a previously shown preview and explicit confirmation in the current message. If the provider is unavailable or rate-limited (e.g. Groq's free-tier TPM/RPD quota) before any cart/order mutation, the app falls back promptly to the deterministic agent with the same tools and guardrails. Without a key, the deterministic agent handles warm greetings, gratitude, and ordering with zero external calls.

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

### Minting a Test Token

To run automated evaluations or test the MCP endpoint, first mint a test user token:

```sh
curl -sS -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

**Response:**
```json
{"token": "eval_AbC123...xyz"}
```

Use the returned token as `Authorization: Bearer <token>` on every API and MCP request.

**Parameters:**
- `diet` (required): One of `"veg"`, `"jain"`, `"eggetarian"`, `"nonveg"`
- `allergens` (optional): Array of allergen strings, e.g., `["peanut", "soy", "gluten"]`
- `city` (required): One of `"Bengaluru"`, `"Mumbai"`, `"Delhi"`, `"Hyderabad"`, `"Chennai"`, `"Pune"`
- `budget` (optional): Default budget in INR (default: 500)

### MCP Endpoint

MCP Streamable HTTP is exposed at `POST /mcp`. Initialize with JSON-RPC `initialize`, then call `tools/list` or `tools/call`.

**Testing MCP with curl:**

1. **List available tools:**
```sh
TOKEN="eval_your_token_here"
curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

2. **Search restaurants:**
```sh
curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search_restaurants","arguments":{"cuisine":"South Indian","is_open":true}}}'
```

3. **Get a restaurant menu:**
```sh
curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_menu","arguments":{"restaurant_id":"R001"}}}'
```

4. **Add to cart:**
```sh
curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"add_to_cart","arguments":{"dish_id":"D0001","quantity":2}}}'
```

5. **Preview and place order:**
```sh
# Preview
PREVIEW=$(curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"preview_order","arguments":{}}}')
CONFIRMATION_ID=$(echo $PREVIEW | jq -r '.result.structuredContent.confirmation_id')

# Place order
curl -sS -X POST http://localhost:8000/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOKEN" \
  -d "{\"jsonrpc\":\"2.0\",\"id\":6,\"method\":\"tools/call\",\"params\":{\"name\":\"place_order\",\"arguments\":{\"confirmation_id\":\"$CONFIRMATION_ID\"}}}"
```

### The Eight MCP Tools

| Tool | Description |
|------|-------------|
| `search_restaurants` | Filter by cuisine, diet, price, rating, open status, and delivery ETA |
| `get_menu` | Return dishes with price, diet tag, Jain-friendly flag, spice level, allergens, prep time |
| `add_to_cart` | Validate availability, diet compatibility, allergen exclusion before adding |
| `view_cart` | Return cart items, subtotal, total, ETA, high-value flag |
| `preview_order` | Generate expiring confirmation_id tied to cart hash and total |
| `place_order` | Require confirmation_id; validate ownership, expiry, cart hash before placing |
| `track_order` | Return current status along the simulated lifecycle |
| `cancel_order` | Cancel an order if still in PLACED or ACCEPTED state |

### Testing with MCP Inspector

[MCP Inspector](https://github.com/modelcontextprotocol/inspector) is the official tool for testing MCP servers:

```sh
npx @modelcontextprotocol/inspector
```

Then configure:
- **Transport**: Streamable HTTP
- **URL**: `http://localhost:8000/mcp`
- **Authorization**: Bearer token from `/api/eval/token`

### Testing with Claude Desktop

Add to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "transport": "streamable-http",
      "headers": {
        "Authorization": "Bearer YOUR_TOKEN_HERE"
      }
    }
  }
}
```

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

The script mints isolated users, calls authenticated REST/agent and actual MCP HTTP routes, checks menus and constraints, and verifies cart/preview/confirmation/order state where the scenario calls for it. It also smoke-tests all eight MCP tools and user isolation. Detailed per-intent results are written to `evals/latest-report.json` (including `agent_mode` and `cost_basis`). Estimated cost is `$0.00` in rule-based mode; with an LLM key configured, provider token pricing applies. This local evaluation is not a public-host or hidden-grader result.

### Latest M6 Evaluation Results

_Run locally in rule-based mode (`TWIGGY_LLM_ENABLED=0`) against all 40 supplied intents in `evals/latest-report.json`:_

| Metric | Value |
|--------|-------|
| Intents run | 40 / 40 supplied |
| Task success rate | 100% (40/40 intents) |
| Constraint violation rate | 0.0% (0/115 checks; 0 total violations) |
| Average tool calls | 32.27 per intent |
| p50 latency | 702.3 ms |
| p95 latency | 1204.0 ms |
| Estimated cost | $0.00 per intent (deterministic rules; no paid LLM calls) |

The reproducible script also verifies authenticated discovery/menu constraints, preview/confirm/place/checkout state for order scenarios, all eight MCP tools, and per-user cart isolation. The backend suite currently has 35 passing tests (`python -m unittest discover -s tests`), including email normalization/validation, duplicate-email 409, wrong-password 401, logout token invalidation, hashed-password persistence, and Hinglish ordering flows. These numbers are local in-process HTTP verification, not a public-host or hidden-grader result.

### Real evaluation failure and before/after fix

Manual evaluation of the rule-based Genie chat uncovered a real natural-language dish-request failure on 2026-12-23:

- **Before:** `"i want a veg biryani under 300 in Bengaluru"` returned 3 unrelated "closest biryani-style" options (Bhel Puri, Dabeli, Bhel Puri Combo) — 0 rice/biryani matches and a misleading claim of relevance.
- **Before:** `"order mysore masala dosa"` on a Jain profile auto-added **Paneer Butter Masala (Combo)** (1 unintended cart mutation) because only the single token `masala` matched, and the agent never explained the Jain incompatibility of Mysore Masala Dosa.
- **Before:** typo-rich `"i want to order mysore msala dosa"` matched the right dish in veg mode but only echoed `"you asked for mysore"`, and could select Paneer Butter Masala when exact terms were split.
- **Fix:** fuzzy-correct dish tokens (`msala` → `masala`), require **all** requested dish terms for an exact match, scan all open city restaurants, explain profile blocks explicitly, and return genuinely related alternatives or a clear refusal instead of unrelated dishes or auto-adds.
- **After (covered by regression tests):**
  - `"i want to order mysore msala dosa"` → adds Mysore Masala Dosa (Regular), preview total ₹272, echoes `"mysore masala dosa"`, places only after explicit `"yes, place the order"`.
  - Same request on a **Jain** profile → 0 cart mutations; explains Mysore Masala Dosa is not marked Jain-friendly and offers Jain-friendly South Indian alternatives (Lemon Rice, Rava Upma, Idli Sambar, Medu Vada).
  - `"i want a veg biryani under 300 in Bengaluru"` → 0 cart mutations; states clearly no veg biryani is available in Bengaluru and offers 5 veg rice alternatives under ₹300 (e.g., Jeera Rice, Lemon Rice, Schezwan Fried Rice).
  - Multi-turn editing now works end to end: "make it two" regenerates a preview, "swap the paneer for something less spicy" replaces Paneer Butter Masala (Combo) with the milder Paneer Butter Masala instead of an unrelated side, and "also add idli sambar" adds a second item to the existing cart before a fresh preview. Ambiguous "something nice" asks a clarifying question, and an unknown dish such as "pizza" is refused without cart mutations.
  - The suite had 33 passing tests at this evaluation checkpoint; it now has 35, including Hinglish ordering regressions.
- **Before/after M6 metrics:** 40/40 → 40/40 intents succeeded, 0/115 → 0/115 constraint violations, 32.02 → 32.27 average tool calls, p50 699.9 ms → 702.3 ms, p95 1154.0 ms → 1204.0 ms, $0.00 → $0.00. The supplied-intent evaluation passed both times; these failures were caught by focused conversational evaluation and are now locked down by dedicated regression tests. See `ARCHITECTURE.md` for the resolution design.

## Bonus Features

### Time-of-day and weather-aware suggestions (implemented, deterministic)

Twiggy Genie computes context-aware dish recommendations locally with no external weather key or LLM call:

- **Time of day:** Breakfast (5–11 AM), Lunch (11 AM–4 PM), Snacks (4–7 PM), Dinner (7–11 PM), Late Night (11 PM–5 AM)
- **Weather conditions:** Deterministic city/season simulation for reproducible evaluations
- **User preferences:** Diet, allergens, budget, and past order history
- **Surfaces:** `/api/suggestions`, chat suggestion intents (e.g., "suggest something for dinner", "what should I eat right now?"), and the Genie context card

This bonus is implemented and smoke-verified locally; it is not claimed as publicly live until deployment and production checks occur.

### Hinglish support (rules-based)

The deterministic agent recognizes Hinglish dish-order phrases, vague food requests, confirmations, and suggestions such as `"kya khana chahiye"` and `"suggest karo"`. Workflow regressions cover Hinglish dish matching and confirmation against the supplied dataset. Optional LLM-backed Hinglish responses require a configured provider; live-provider and public-origin behavior are not claimed as verified.

## Deployment note

The container manifest and image have been locally verified, including read-only dataset access and durable-volume behavior. The Caddy HTTPS reverse-proxy configuration parses and validates locally, but no real DNS name/certificate has been provisioned. **Deployment readiness is not claimed.** A public deployment is not complete until a real DNS domain and HTTPS certificate are verified, firewall/reverse-proxy reachability and origin allowlists are checked, persistent storage backups are tested, and required uptime monitoring is active. No public host is currently claimed to be running.
