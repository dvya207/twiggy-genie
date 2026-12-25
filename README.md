# Twiggy Genie

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-UI-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-Frontend-646CFF?logo=vite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)
![MCP](https://img.shields.io/badge/Model_Context_Protocol-Tools-7B61A8)

## About

Twiggy Genie is a food discovery and ordering app built for the AccioJob India AI Open Round 2 assignment. Users can order through the web chat or connect an AI assistant to its Model Context Protocol (MCP) server.

| Service | Live URL |
|---|---|
| Web app | https://twiggy-geniee-psi.vercel.app |
| Backend API | https://twiggy-genie-api-delta.vercel.app |
| Health check | https://twiggy-genie-api-delta.vercel.app/api/health |

The backend origin root (`https://twiggy-genie-api-delta.vercel.app/`) redirects to the health check (`/api/health`).

**Deployment — $0, no card, no trials, live through 31 January 2027.** Vercel Hobby hosts the React frontend (project `twiggy-genie-food`, repo `dvya207/twiggy-genie` `main`) and the FastAPI serverless backend (project `twiggy-genie-api`, region `bom1`, built from the `backend-deploy` branch). Turso's free plan stores accounts, carts, confirmations, orders, and chat context in Mumbai (`aws-ap-south-1`) over HTTPS with the `libsql` driver, so no data lives on a laptop. The backend runs the deterministic rules agent (`TWIGGY_LLM_ENABLED=0`) and makes no paid LLM calls. Verified live on 2026-12-25: frontend `200`, health `200` (120 restaurants, 3,000 dishes, 40 intents, `agent: rules`), a full MCP lifecycle over public HTTPS, and streaming order-status SSE.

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

The backend uses Python, FastAPI, SQLite-compatible storage, and FastMCP; the web app uses React and Vite. Locally, data is stored in SQLite (`instance/twiggy.sqlite3`) unless `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` are set, in which case the backend uses the remote Turso database through `remote_db.py`.

## Run locally

You need Python 3.12+, Node.js 20+, and npm. The supplied seed JSON files (`restaurants.json`, `dishes.json`, `intents.json`) are bundled read-only under `data/`, so the app starts without extra dataset setup. Set `TWIGGY_DATA_DIR` only if you want to point to a different copy of the dataset.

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

Open the Vite URL printed in the terminal (usually `http://127.0.0.1:5173`). Check API health at `http://127.0.0.1:8000/api/health`.

### macOS / Linux

From the repository folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install
.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, run `npm run dev` from the repository folder and open the URL it prints. Vite proxies `/api` and `/mcp` to the API.

To use the remote database locally instead of SQLite, set both environment variables before starting the API (keep the token in an untracked `.env` file or Vercel environment variables; never commit it):

```sh
export TURSO_DATABASE_URL="libsql://<database>.<account>.aws-ap-south-1.turso.io"
export TURSO_AUTH_TOKEN="<database-token>"
```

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

The evaluation creates isolated test users and exercises authenticated REST, agent, and MCP flows. The test suite currently contains 37 tests.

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

During conversational testing, a Jain-profile request for "Mysore Masala Dosa" incorrectly added Paneer Butter Masala to the cart. That was **one unintended cart mutation**. The fix now rejects the non-Jain-friendly dish, explains why, and suggests compatible alternatives, resulting in **zero cart mutations** for that request. A regression test covers the case. In the supplied-intent evaluation, the before/after results remained 40/40 successful with 0/115 constraint violations; average tool calls changed from 32.02 to 32.27, p50 latency from 699.9 ms to 702.3 ms, and p95 from 1,154.0 ms to 1,204.0 ms. See [ARCHITECTURE.md](ARCHITECTURE.md) for the design details.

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

## Project structure (diagrammatic)

```mermaid
graph LR
    F[Frontend]:::frontend -->|proxies /api, /mcp| B[Backend]
    B:::backend -->|reads/writes| D[Database]
    B:::backend -->|8 tools via MCP| M[MCP server]
    M:::mcp -->|bearer auth| B
    B -->|eval token POST| T[Tests / eval]
    C1:::deployment -->|build + deploy| F
    C2:::deployment -->|build + deploy| B
    C3:::deployment -->|stores state| D
    style F fill:#E3F2FD,stroke:#1565C0
    style B fill:#FFF3E0,stroke:#EF6C00
    style D fill:#E8F5E9,stroke:#2E7D32
    style M fill:#F3E5F5,stroke:#7B1FA2
    style T fill:#FAFAFA,stroke:#616161
    style C1 fill:#FFEBEE,stroke:#C62828
    style C2 fill:#FFEBEE,stroke:#C62828
    style C3 fill:#FFEBEE,stroke:#C62828
```

**Frontend** (React + Vite): UI + `order_status` SSE listener; proxies `/api` and `/mcp` to backend.

**Backend** (FastAPI, Vercel `bom1`): root `→ 307 → /api/health` (200 JSON); MCP `/mcp` with 8 tools + bearer auth; deterministic rules (`TWIGGY_LLM_ENABLED=0`); dataset: 120 restaurants / 3,000 dishes.

**Database** (Turso free, Mumbai `aws-ap-south-1`): group `twiggy`, DB `twiggy-genie`. Env `TURSO_DATABASE_URL` + `TURSO_AUTH_TOKEN` in Vercel. Falls back to local SQLite (`instance/twiggy.sqlite3`, gitignored).

**MCP server** (Streamable HTTP, `stateless_http + json_response`): 8 typed tools with schemas. Per-user bearer auth (`401` missing/invalid, `403` bad `Origin`). Public HTTPS at `https://twiggy-genie-api-delta.vercel.app/mcp`.

**Tests & evaluation**: 37 unit/integration tests; M6 eval: 40/40 intents, 0/115 violations, $0.00 cost. Eval token via `POST /api/eval/token`.

**Deployment** (Vercel Hobby + Turso free, card-free): live through 31 Jan 2027. Frontend `twiggy-genie-psi.vercel.app`, backend origin redirects `GET / → 307 → /api/health`.
```


## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, ETA calculation, order-confirmation flow, guardrails, and injection defenses. The seed JSON files live in `data/` for reproducible deployment; keep database credentials, local SQLite files, and API keys out of GitHub.

**Developed by [@dvya207](https://github.com/dvya207)**
