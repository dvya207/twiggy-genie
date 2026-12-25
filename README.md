# Twiggy Genie

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-UI-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-Frontend-646CFF?logo=vite&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)
![MCP](https://img.shields.io/badge/Model_Context_Protocol-Tools-7B61A8)

Twiggy Genie is a food discovery and ordering app built for the AccioJob India AI Open Round 2 assignment. Users can order through the web chat or connect an AI assistant to its Model Context Protocol (MCP) server.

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
| **Bonus** | Rules-based Hinglish ordering and time/weather-aware food suggestions. |

The backend uses Python, FastAPI, SQLite, and FastMCP; the web app uses React and Vite. Optional LLM chat supports Groq through `GROQ_API_KEY`. The local session and checked-in evaluation report use the deterministic rules agent; Groq was not used for those runs. SQLite supports this single-instance setup; a multi-instance deployment should use shared transactional storage.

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

## Free HTTPS without expiration (Cloudflare quick tunnel)

This option needs **no card, no paid plan, and no 30-day trial**. It exposes the API and built React app running on your own machine over HTTPS via `cloudflared`. Trade-offs: the URL changes whenever the tunnel restarts, your machine must stay online, and account-less quick tunnels have no uptime guarantee. For a fixed URL through 31 Jan 2027 at zero cost, point a free dynamic DNS name (for example DuckDNS) at your machine and serve it with Caddy on ports 80/443 (requires router port forwarding).

```powershell
# 1. Start FastAPI with the original read-only dataset and the tunnel origin allowed
$env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
$env:TWIGGY_LLM_ENABLED = '0'
$env:TWIGGY_CORS_ORIGINS = 'https://<your-tunnel>.trycloudflare.com'
$env:TWIGGY_MCP_ALLOWED_ORIGINS = 'https://<your-tunnel>.trycloudflare.com'
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000

# 2. In another terminal, start the free tunnel
cloudflared.exe tunnel --url http://127.0.0.1:8000 --no-autoupdate
```

Set `TWIGGY_CORS_ORIGINS` / `TWIGGY_MCP_ALLOWED_ORIGINS` to the URL printed by `cloudflared` and restart the API once. Verify `https://<your-tunnel>.trycloudflare.com/api/health`, `POST /api/eval/token`, and `POST /mcp`. Never add a paid LLM key to a public deployment unless you intend to use it; the deterministic rules agent needs no key.

For Windows, `start_free_tunnel.ps1` automates all of this: it reuses a running `cloudflared` tunnel (or starts one), reads the current `trycloudflare.com` URL from its log, and starts/restarts the API with that origin allowed. Register it as a logon task so the app comes back after a reboot:

```powershell
$script = 'C:\path\to\twiggy-genie-main\start_free_tunnel.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
Register-ScheduledTask -TaskName 'TwiggyGenieFreeTunnel' -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Force
Start-ScheduledTask -TaskName 'TwiggyGenieFreeTunnel'
```

Because the quick-tunnel URL changes on restart, run `Start-ScheduledTask -TaskName 'TwiggyGenieFreeTunnel'` after any tunnel/PC restart and use the new URL printed by the script.

## Deploy Vercel frontend + free persistent backend (no card)

This all-free split deployment uses **Vercel Hobby** for the static React frontend and a **free Cloudflare quick tunnel** to the local FastAPI backend. SQLite stays on your local disk (`instance/twiggy.sqlite3` by default), so accounts, carts and orders survive tunnel restarts and Vercel redeployments. No paid plan, card, trial, or managed database is required. Trade-offs: your computer must stay online, the quick-tunnel URL changes whenever the tunnel restarts, and quick tunnels have no uptime guarantee.

1. **Start the backend and tunnel.** Put your future Vercel production origin in `TWIGGY_FRONTEND_ORIGINS` so CORS and `/mcp` accept the browser requests from Vercel.

   Linux/macOS:
   ```sh
   export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"
   export TWIGGY_FRONTEND_ORIGINS="https://<your-project>.vercel.app"
   ./start_free_tunnel.sh
   ```

   Windows PowerShell:
   ```powershell
   $env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
   $env:TWIGGY_FRONTEND_ORIGINS = 'https://<your-project>.vercel.app'
   .\start_free_tunnel.ps1
   ```

   To start it automatically at logon, pass the paths/origins as task arguments because scheduled tasks do not inherit the current shell's environment variables:
   ```powershell
   $script = 'C:\path\to\twiggy-genie-main\start_free_tunnel.ps1'
   $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -DatasetDir `"C:\path\to\twiggy_genie_v1`" -FrontendOrigins `"https://<your-project>.vercel.app`""
   $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arguments
   Register-ScheduledTask -TaskName 'TwiggyGenieFreeTunnel' -Action $action -Trigger (New-ScheduledTaskTrigger -AtLogOn) -Force
   Start-ScheduledTask -TaskName 'TwiggyGenieFreeTunnel'
   ```

   The script prints the current `https://<tunnel>.trycloudflare.com` URL. Only exact origins are allowed; add each Vercel preview/deployment origin you use to `TWIGGY_FRONTEND_ORIGINS` (or use only the stable production domain). Do not use `*`.

2. **Import this repository in Vercel.** Use the Vite framework preset. `vercel.json` runs `npm run build:vercel`, which refuses to build unless `VITE_API_BASE` is a public HTTPS origin. Add this project environment variable and redeploy:

   | Vercel variable | Value |
   |---|---|
   | `VITE_API_BASE` | `https://<tunnel>.trycloudflare.com` (printed by the backend script, no trailing slash) |

   Vite bakes `VITE_API_BASE` into the static bundle at build time. Whenever the tunnel URL changes, update the Vercel variable and redeploy the frontend.

3. **Verify the split flow.** Check the backend health URL (`https://<tunnel>.trycloudflare.com/api/health`), then sign up and sign in on the Vercel URL, add a dish, place an order, reload the page, and confirm the session stays signed in. Over HTTPS the backend sets a `Secure; SameSite=None; HttpOnly` cookie for cross-site requests, and split mode also keeps the bearer token in the browser as a fallback when a browser blocks third-party cookies. Signing out clears both. If the backend is behind a proxy that does not send `X-Forwarded-Proto: https`, set `TWIGGY_COOKIE_SECURE=1` on the backend.

4. **Keep data longer.** Back up `instance/twiggy.sqlite3` (or the path in `TWIGGY_DB_PATH`) with a file copy while the backend is stopped, or use `sqlite3 instance/twiggy.sqlite3 ".backup 'twiggy-backup.sqlite3'"`. Keep the SQLite deployment to one backend instance; do not point multiple processes at the same file. `TWIGGY_DATA_DIR` is read-only input data and `TWIGGY_DB_PATH` is the durable state.

5. **Free-of-cost check.** Vercel Hobby is free for a static frontend and does not require a card. Cloudflare quick tunnels need no account, card, or expiry date (only the local machine staying online). Local SQLite has no storage fee and persists across restarts. **Render's free web service has an ephemeral filesystem and no persistent disk**, so SQLite is erased on restart, spin-down, or redeploy; persistent disks are paid. Railway may place new accounts on a trial or require payment details, so do not add a card there for this all-free path.

## Deploy on Railway without migrating SQLite

The Docker image can run as one Railway service: FastAPI serves the built React app and `/mcp`, while a Railway volume preserves SQLite. The app remains single-instance; do not add replicas. Railway's Free plan includes $5/month of resource usage, and new accounts may begin on a trial. **Before deploying, check Railway's Billing page and do not continue if your account is on a trial or asks for payment details.** Never add a card for this deployment. The app code does not deploy or change your Railway billing plan.

1. In Railway, create a project and deploy this GitHub repository as a Docker service. Railway will use the root `Dockerfile`.
2. Attach one volume to the service at `/var/lib/twiggy`. Set these service variables:

   | Variable | Value |
   |---|---|
   | `RAILWAY_RUN_UID` | `0` |
   | `TWIGGY_DB_PATH` | `/var/lib/twiggy/twiggy.sqlite3` |
   | `TWIGGY_DATA_DIR` | `/var/lib/twiggy/data` |
   | `TWIGGY_CORS_ORIGINS` | `https://<your-railway-domain>` |
   | `TWIGGY_MCP_ALLOWED_ORIGINS` | `https://<your-railway-domain>` |

   The entrypoint uses root only to prepare the mounted database directory, then drops privileges to the `twiggy` user before starting FastAPI. Add any MCP client's documented Origin to `TWIGGY_MCP_ALLOWED_ORIGINS` if that client sends one; do not use `*`.
3. Keep the original dataset outside this public repository. From the repository folder, link the Railway CLI to your project, then in PowerShell set the path to the folder containing `restaurants.json`, `dishes.json`, and `intents.json`. Upload each file to the attached volume:

   ```powershell
   $env:TWIGGY_DATA_DIR = 'C:\path\to\twiggy_genie_v1'
   railway volume files --volume <volume-id> upload "$env:TWIGGY_DATA_DIR\restaurants.json" /data/restaurants.json
   railway volume files --volume <volume-id> upload "$env:TWIGGY_DATA_DIR\dishes.json" /data/dishes.json
   railway volume files --volume <volume-id> upload "$env:TWIGGY_DATA_DIR\intents.json" /data/intents.json
   ```

   The volume's `/data` folder appears to the app as `/var/lib/twiggy/data`. Railway's [volume file commands](https://docs.railway.com/cli/volume) support these uploads. Upload the dataset before expecting the service to pass its health check; the source files are required at application startup. If the first deployment fails because the files are missing, upload them and redeploy.
4. Generate a Railway public domain and set both origin variables above to its exact HTTPS origin. Configure the service health check to `/api/health`; Railway injects `PORT`, which the Docker image now uses. The public MCP URL is `https://<your-railway-domain>/mcp`.
5. Test health, signup/login, a cart/order flow, then restart or redeploy and confirm the SQLite state remains on the volume. Test the MCP endpoint from the external client you plan to use.

The generated Railway domain provides HTTPS, so Vercel and Caddy are not needed for this single-service setup. If you use Vercel only for the frontend instead, set `VITE_API_BASE=https://<your-railway-domain>` on Vercel and include both the Railway domain and the exact Vercel origin in `TWIGGY_CORS_ORIGINS` and `TWIGGY_MCP_ALLOWED_ORIGINS`. If you enable Railway's Serverless setting, expect idle sleep and a wake-up delay. A Free service can stop when it exhausts its monthly included usage; persistent volume data is separate from the running container. For a strictly no-card path, use the free tunnel deployment above instead.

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

On macOS/Linux, use `export TWIGGY_DATA_DIR="/absolute/path/to/twiggy_genie_v1"` and `.venv/bin/python` in place of the Windows Python path. The evaluation creates isolated test users and exercises authenticated REST, agent, and MCP flows.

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

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the data model, ETA calculation, order-confirmation flow, guardrails, and injection defenses. Keep the dataset, SQLite file, and API keys out of GitHub. The backend test suite currently contains 36 tests.

**Developed by [@dvya207](https://github.com/dvya207)**
