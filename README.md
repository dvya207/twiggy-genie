# Twiggy Genie

Twiggy Genie is a food discovery and ordering app built for the AccioJob India AI Open Round 2 assignment. Users can order through the web chat or connect an AI assistant to its Model Context Protocol (MCP) server.

> **Verification status:** Core requirements and evaluation are verified locally. A public deployment and testing with an external MCP client are not yet verified.

## Assignment requirements

| Requirement | What Twiggy Genie provides |
|---|---|
| **M1 — Accounts and profiles** | Sign-up/sign-in and user profiles with delivery details, diet, allergens, and budget. Carts and orders are scoped to each user. |
| **M2 — Commerce API** | Reads the supplied 120-restaurant, 3,000-dish dataset. Searches by cuisine, diet, price, rating, and ETA (dish prep time plus Haversine travel time); blocks closed restaurants. |
| **M3 — MCP server** | Per-user authenticated Streamable HTTP at `/mcp`, with eight typed tools. `place_order` rejects invalid, expired, or mismatched confirmations. |
| **M4 — Genie agent** | Natural-language chat for finding food and editing carts; asks one clarifying question when needed, previews the order, then waits for explicit confirmation. |
| **M5 — Guardrails** | Server-side diet/allergen checks, high-value order re-confirmation above ₹2,000, and protection against instructions embedded in restaurant data. |
| **M6 — Evaluation** | Reproducible tests against the supplied intents, reporting task success, constraint violations, tool calls, latency, and estimated cost. |
| **G1–G3 — Good-to-have** | Streaming replies with a readable tool trace, preference memory, and live order-status updates. |
| **Bonus** | Rules-based Hinglish ordering and time/weather-aware food suggestions. Live-provider behavior is not claimed. |

The backend uses Python, FastAPI, SQLite, and FastMCP; the web app uses React and Vite. LLM-backed chat is optional. Without an LLM key, the deterministic rules agent runs locally. SQLite supports this single-instance setup; a multi-instance production deployment should use shared transactional storage.

## Run locally

You need Python 3.12+, Node.js 20+, and npm. Keep the provided dataset in its original folder; it must contain `restaurants.json`, `dishes.json`, and `intents.json`.

### Windows PowerShell

Run from the repository folder. Replace the example dataset path with its actual location:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm install
$env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Leave the API running. In a second PowerShell window, change to the repository folder and run:

```powershell
npm run dev
```

Open the Vite URL printed in the terminal (usually `http://127.0.0.1:5173`). Check API health at `http://127.0.0.1:8000/api/health`. Set `TWIGGY_DATA_DIR` again in any PowerShell window where you restart the API.

### macOS / Linux

From the repository folder:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install
export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal, run `npm run dev` from the repository folder and open the URL it prints. Vite proxies `/api` and `/mcp` to the API.

## Local database

Application data is stored in SQLite at `instance/twiggy.sqlite3` by default. It contains user profiles, hashed session tokens, carts, confirmations, orders, and chat context. The supplied JSON files are the separate, read-only restaurant and dish dataset. The database is not displayed in the webpage.

To inspect a local database for a demo, open `instance\twiggy.sqlite3` in [DB Browser for SQLite](https://sqlitebrowser.org/dl/), select **Browse Data**, and choose the `orders` table. Place a test order first if the table is empty. Do not share the database file, `users` table, or `tokens` table: these may contain personal details and authentication data. The local `instance/` folder and `.env` are gitignored.

## Test and evaluate

Run the backend tests and build the frontend:

```powershell
$env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
npm run build
```

Run the supplied-intent evaluation:

```powershell
.\.venv\Scripts\python.exe evals\run_m6_evals.py --limit 40 --data-dir $env:TWIGGY_DATA_DIR --output evals\latest-report.json
```

On macOS/Linux, use `export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"` and `.venv/bin/python` in place of the Windows Python path. The evaluation creates isolated test users and exercises authenticated REST, agent, and MCP flows. Results are local verification, not a public-host or hidden-grader result.

### Latest local evaluation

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

The evaluator endpoint creates a fresh isolated test user. Send the returned token as a bearer token when calling protected REST routes or MCP:

```sh
curl -sS -X POST http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response contains `{"token":"..."}`. Supported diets are `veg`, `jain`, `eggetarian`, and `nonveg`.

The local MCP endpoint is `http://127.0.0.1:8000/mcp` and uses Streamable HTTP. Its eight tools are:

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

Example Claude Desktop server entry (replace the token; never commit a real token):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://127.0.0.1:8000/mcp",
      "transport": "streamable-http",
      "headers": {
        "Authorization": "Bearer YOUR_TOKEN_HERE"
      }
    }
  }
}
```

## Status and architecture

There is no public production URL to report yet. Public HTTPS deployment, production persistence/backup checks, and testing from an external MCP client remain outstanding. Keep the dataset, SQLite file, and API keys out of GitHub.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, ETA calculation, order-confirmation flow, guardrails, and injection defenses. The backend test suite currently contains 35 tests.

---

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-UI-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-Frontend-646CFF?logo=vite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)
![MCP](https://img.shields.io/badge/Model_Context_Protocol-Tools-7B61A8)

**Developed by [@dvya207](https://github.com/dvya207)**
