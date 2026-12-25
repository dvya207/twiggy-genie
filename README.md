# Twiggy Genie

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-UI-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-Frontend-646CFF?logo=vite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)
![MCP](https://img.shields.io/badge/Model_Context_Protocol-Tools-7B61A8)

Twiggy Genie is a food discovery and ordering app built for the AccioJob India AI Open Round 2 assignment. Users can order through the web chat or connect an AI assistant to its Model Context Protocol (MCP) server.

## Live deployment

| Service | Live URL / platform |
|---|---|
| Web app | https://twiggy-geniee-psi.vercel.app |
| Backend API | https://twiggy-genie-api-delta.vercel.app |
| Health check | https://twiggy-genie-api-delta.vercel.app/api/health |
| MCP server (Streamable HTTP) | https://twiggy-genie-api-delta.vercel.app/mcp |
| Frontend hosting | Vercel Hobby project `twiggy-genie-food`, connected to `dvya207/twiggy-geniee` (`main`) |
| Backend hosting | Vercel Hobby Python/FastAPI project `twiggy-genie-api`, region `bom1` (Mumbai), built from the `backend-deploy` branch snapshot |
| Database | Turso free plan, managed SQLite-compatible libSQL database in `aws-ap-south-1` (Mumbai), accessed over HTTPS with the `libsql` driver |

The backend origin itself (`https://twiggy-genie-api-delta.vercel.app/`) intentionally returns `404` because the backend is an API service with no root page. Use the health check (`/api/health`) and the MCP endpoint (`/mcp`) instead.

This is a **$0, no-card, always-on deployment**. Vercel Hobby hosts the frontend and the Python serverless backend; Turso stores accounts, sessions, carts, confirmations, orders, and chat context durably outside any laptop. The production backend runs the deterministic rules agent (`TWIGGY_LLM_ENABLED=0`), so it makes no LLM calls and has no API-key cost. No trial, paid plan, payment details, or paid persistent disk is used. Because these are free tiers there is no paid uptime SLA, but the app has no dependency on the local machine or on the demo Cloudflare tunnel; those local scripts are only a fallback for demos.

Verified live on 2026-12-25: frontend `200`, health `200` (120 restaurants, 3,000 dishes, 40 intents, `agent: rules`), account signup/session/logout, profile update, suggestions, streaming agent SSE, order stream SSE, and a full MCP lifecycle with the official `fastmcp` client over public HTTPS. The order stream emits named `order_status` SSE events with status transitions (PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED after 150 seconds), and the React client subscribes with `addEventListener('order_status', ...)`, so the LIVE ORDER STATUS panel tracks the simulated lifecycle; cancellation is only allowed while the order is PLACED or ACCEPTED. The production database is driven by Turso across separate serverless requests, and test accounts/orders were removed after verification.

## Assignment requirements

| Requirement | What Twiggy Genie provides |
|---|---|
| **M1 — Accounts and profiles** | Sign-up/sign-in and user profiles with delivery details, diet, allergens, and budget. Carts and orders are scoped to each user. |
| **M2 — Commerce API** | Reads the supplied 120-restaurant, 3,000-dish dataset. Searches by cuisine, diet, price, rating, and ETA (dish prep time plus Haversine travel time); blocks closed restaurants. |
| **M3 — MCP server** | Per-user authenticated Streamable HTTP at `/mcp`, with eight typed tools. `place_order` rejects invalid, expired, or mismatched confirmations. |
| **M4 — Genie agent** | Natural-language chat for finding food and editing carts; asks one clarifying question when needed, previews the order, then waits for explicit confirmation. |
| **M5 — Guardrails** | Server-side diet/allergen checks, high-value order re-confirmation above ₹2,000, and protection against instructions embedded in restaurant data. |
| **M6 — Evaluation** | Reproducible tests against the supplied intents, reporting task success, constraint violations, tool calls, latency, and estimated cost. |
| **G1–G3 — Good-to-have** | Streaming replies with a readable tool trace, preference memory, and live order-status updates via named `order_status` SSE events (the UI listens with `addEventListener('order_status', ...)`); cancellation is only allowed in PLACED/ACCEPTED. |
| **Bonus** | Rules-based Hinglish ordering and time/weather-aware food suggestions. |

The backend uses Python, FastAPI, SQLite-compatible storage, and FastMCP; the web app uses React and Vite. Locally, data is stored in SQLite (`instance/twiggy.sqlite3`) unless `TURSO_DATABASE_URL` is set, in which case the backend uses the remote Turso database through `remote_db.py` and the `libsql` driver. Optional LLM chat supports Groq through `GROQ_API_KEY`; the deployment and checked-in evaluation report use the deterministic rules agent, and Groq was not used for them.

## Run locally

You need Python 3.12+, Node.js 20+, and npm. The supplied seed JSON files (`restaurants.json`, `dishes.json`, `intents.json`) are bundled read-only under `data/`, so the app starts without extra dataset setup. Set `TWIGGY_DATA_DIR` if you want to point to a different copy of the dataset.

### Windows PowerShell

Run from the repository folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Leave the API running. In a second PowerShell window, change to the repository folder and run:

```powershell
npm run dev
```

Open the Vite URL printed in the terminal (usually `http://127.0.0.1:5173`). Check API health at `http://127.0.0.1:8000/api/health`. To use an external dataset copy, set `$env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'` in the PowerShell window where you start the API.

### macOS / Linux

From the repository folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install
.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, run `npm run dev` from the repository folder and open the URL it prints. Vite proxies `/api` and `/mcp` to the API. Set `export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"` before starting the API only if you want to override the bundled `data/` files.

## Local database and remote Turso

By default, application data is stored in SQLite at `instance/twiggy.sqlite3`. It contains user profiles, hashed session tokens, carts, confirmations, orders, and chat context. The JSON files under `data/` are the separate, read-only restaurant and dish dataset. The database is not displayed in the webpage.

To inspect a local database for a demo, open `instance\twiggy.sqlite3` in [DB Browser for SQLite](https://sqlitebrowser.org/dl/), select **Browse Data**, and choose the `orders` table. Place a test order first if the table is empty. Do not share the database file, `users` table, or `tokens` table: these may contain personal details and authentication data. The local `instance/` folder and `.env` are gitignored.

For the deployed backend, set both environment variables below; the backend then uses Turso for every request and does not read or write a local SQLite file. Tables and indexes are created automatically at startup with `CREATE TABLE IF NOT EXISTS`.

```sh
export TURSO_DATABASE_URL="libsql://twiggy-genie-divyajain.aws-ap-south-1.turso.io"
export TURSO_AUTH_TOKEN="<database-token>"
```

Keep the token only in local untracked `.env` files or Vercel environment variables; never commit it.

## How the always-on free deployment is configured

### Backend (`twiggy-genie-api`)

The backend Vercel project is built from the backend-only `backend-deploy` branch. That branch contains `main.py`, `dataset.py`, `llm_agent.py`, `remote_db.py`, `requirements.txt`, `data/{restaurants,dishes,intents}.json`, `.python-version` (`3.12`), and a FastAPI `vercel.json`:

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "framework": "fastapi",
  "regions": ["bom1"],
  "functions": { "main.py": { "maxDuration": 300 } }
}
```

Production environment variables for `interviewapp/twiggy-genie-api`:

| Variable | Value / purpose |
|---|---|
| `TURSO_DATABASE_URL` | `libsql://twiggy-genie-divyajain.aws-ap-south-1.turso.io` |
| `TURSO_AUTH_TOKEN` | Turso database token (secret) |
| `TWIGGY_CORS_ORIGINS` | Exact comma-separated origins: `https://twiggy-geniee-psi.vercel.app`, the preview origin, and local Vite origins |
| `TWIGGY_MCP_ALLOWED_ORIGINS` | Exact comma-separated MCP/browser origins, including the production frontend, preview origin, and local inspector/dev origins |
| `TWIGGY_LLM_ENABLED` | `0` (deterministic rules agent, zero LLM cost) |
| `TWIGGY_COOKIE_SECURE` | `1` (emits `Secure; SameSite=None; HttpOnly` session cookie) |

`/mcp` uses FastMCP stateless Streamable HTTP with JSON responses, so it works across serverless instances. Requests with a disallowed `Origin` header are rejected with `403`.

### Frontend (`twiggy-genie-food`)

The Vercel Vite project builds from the repository root. Its production and preview environment has:

| Variable | Value |
|---|---|
| `VITE_API_BASE` | `https://twiggy-genie-api-delta.vercel.app` |

`scripts/vercel-build.mjs` refuses to build unless `VITE_API_BASE` is a public HTTPS origin. Vite bakes the value into the static bundle, so redeploy the frontend after changing it.

### Redeploying / recreating your own free copy

1. **Create the free database** (no card):
   ```sh
   turso auth signup   # or: turso auth login
   turso group create twiggy --location aws-ap-south-1 --wait
   turso db create twiggy-genie --group twiggy --wait
   turso db tokens create twiggy-genie
   ```
   Use the `libsql://...` URL from `turso db show twiggy-genie` and the printed token. Keep the free plan and leave overages disabled.
2. **Create the backend Vercel project** from the `backend-deploy` branch with the FastAPI preset, then set the six environment variables in the table above. Deploy with `vercel --prod` (or connect the project to the branch).
3. **Create the frontend Vercel project** from the repository root with the Vite preset, set `VITE_API_BASE` to the backend project's stable HTTPS origin, and deploy.
4. **Verify:** `GET /api/health`, sign up/sign in on the frontend, add a dish, place an order, reload to confirm the session persists, and call `/mcp` with an `Authorization: Bearer <token>` header from an MCP client. Test a forbidden `Origin` on `/mcp` and confirm `403`.

Cost check: Vercel Hobby is free and card-free for both the static frontend and Python serverless functions. Turso's free plan is card-free; the account quota shows 5 GB storage, 500M rows read, 10M rows written per month, 100 databases, and overages disabled. This assignment's usage is a tiny fraction of that, no paid LLM key is configured, and there is no paid disk or trial. **Render's free web service has an ephemeral filesystem and no persistent disk**, and persistent disks are paid, so it is not used for SQLite storage.

### Optional local tunnel and Railway fallbacks (not the active deployment)

- `start_free_tunnel.sh` / `start_free_tunnel.ps1` can expose a local FastAPI instance over a temporary Cloudflare quick tunnel for demos. It requires the local computer to stay online, the URL changes on restart, and it is **not** used by the live production frontend or backend. If you test a tunnel, point a separate preview/local frontend at it rather than changing the production `VITE_API_BASE`.
- A single-service Railway deployment is possible using the root `Dockerfile` and a Railway volume for SQLite, but new accounts may be placed on a trial or require payment details. Check billing first and do not add a card. If you use one service instead of Vercel + Turso, set `TWIGGY_CORS_ORIGINS` and `TWIGGY_MCP_ALLOWED_ORIGINS` to that service's exact HTTPS origin and optionally set `VITE_API_BASE` on a Vercel frontend to its origin. Local and Vercel runs use the bundled `data/` files automatically; the root Dockerfile/Compose path still expects the dataset mounted read-only via `TWIGGY_DATA_DIR` (or uploaded to the Railway volume), so keep that mount/upload when using the Docker fallback.

## Test and evaluate

Run the backend tests and build the frontend (the bundled `data/` files are used automatically unless `TWIGGY_DATA_DIR` is set):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm run build
```

On macOS/Linux, use `.venv/bin/python` in place of the Windows Python path. Run the supplied-intent evaluation:

```powershell
.\.venv\Scripts\python.exe evals\run_m6_evals.py --limit 40 --data-dir data --output evals\latest-report.json
```

The evaluation creates isolated test users and exercises authenticated REST, agent, and MCP flows.

### Latest evaluation

The checked-in evaluation report records this rule-based run:

| Metric | Result |
|---|---:|
| Intents completed | 40 / 40 |
| Constraint violations | 0 / 115 |
| Average tool calls per intent | 32.27 |
| p50 / p95 latency | 702.3 ms / 1,204.0 ms |
| Estimated LLM cost per intent | $0.00 |

The cost is zero because this run uses deterministic rules and makes no paid LLM calls.

### Example failure and fix

During conversational testing, a Jain-profile request for “Mysore Masala Dosa” incorrectly added Paneer Butter Masala to the cart. That was **one unintended cart mutation**. The fix now rejects the non-Jain-friendly dish, explains why, and suggests compatible alternatives, resulting in **zero cart mutations** for that request. A regression test covers the case. In the supplied-intent evaluation, the before/after results remained 40/40 successful with 0/115 constraint violations; average tool calls changed from 32.02 to 32.27, p50 latency from 699.9 ms to 702.3 ms, and p95 from 1,154.0 ms to 1,204.0 ms. See [ARCHITECTURE.md](ARCHITECTURE.md) for the design details.

## Evaluation token and MCP

The evaluator endpoint creates a fresh isolated test user. Send the returned token as a bearer token when calling protected REST routes or MCP. Against the live deployment:

```sh
curl -sS -X POST https://twiggy-genie-api-delta.vercel.app/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Locally, use `http://127.0.0.1:8000/api/eval/token` instead. The response contains `{"token":"..."}`. Supported diets are `veg`, `jain`, `eggetarian`, and `nonveg`.

The production MCP endpoint is `https://twiggy-genie-api-delta.vercel.app/mcp` (local: `http://127.0.0.1:8000/mcp`). It uses Streamable HTTP and exposes eight tools:

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

Example Claude Desktop server entry (replace the token; never commit a real token):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-api-delta.vercel.app/mcp",
      "transport": "streamable-http",
      "headers": {
        "Authorization": "Bearer YOUR_TOKEN_HERE"
      }
    }
  }
}
```

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, ETA calculation, order-confirmation flow, guardrails, and injection defenses. The seed JSON files live in `data/` for reproducible deployment; keep database credentials, local SQLite files, and API keys out of GitHub. The backend test suite currently contains 37 tests.

**Developed by [@dvya207](https://github.com/dvya207)**
