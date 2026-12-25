# Twiggy Genie — Requirements Checklist

_Updated 2026-12-25. Live deployment: frontend https://twiggy-geniee-psi.vercel.app, backend https://twiggy-genie-api-delta.vercel.app (health `/api/health`, MCP `/mcp`). Status combines local tests with live public-HTTPS verification. Hidden-grader results and external desktop MCP client testing are not claimed._

## Mandatory requirements (M1–M6)

| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| M1 | Auth & profile: signup/login; profile with address/city, diet (`veg`, `eggetarian`, `nonveg`, `jain`), allergens, default budget; strict per-user isolation | Verified locally + live | Visible sign-up/sign-in account gate; `GET /api/auth/session` accepts only registered-account sessions (guest/eval tokens 401); PBKDF2 password hashing, hashed bearer tokens, HttpOnly cookie, email validation/normalization, logout invalidation, profile CRUD, all four diet enums validated and enforced, user-scoped carts/orders/conversations/confirmations. Local workflow tests cover validation, duplicate email, wrong password, logout, and isolation. Live checks verified signup, `Secure; SameSite=None; HttpOnly` cookie, session, profile PATCH, logout invalidation, and Turso persistence across serverless requests. UI/HTTP expose no database rows or file paths. |
| M2 | Commerce API: seeded search filters (cuisine, veg, price, rating, delivery ETA), Haversine distance ETA, lifecycle simulator, closed restaurants rejected | Verified locally + live | `search_restaurants_impl` filters the authenticated user's city by cuisine, diet/veg, price, rating, open state, spice, and ETA; ETA = dish prep time + Haversine travel at 3.5 min/km. Orders progress `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`; closed restaurants cannot accept additions or placements. Live `/api/health` reports 120 restaurants, 3,000 dishes, 40 intents; live `/api/restaurants` and MCP `search_restaurants`/`get_menu` succeeded. |
| M3 | MCP server: remote Streamable HTTP at `/mcp`, per-user bearer auth, typed schemas, exact eight tools, expiring/invalid confirmation rejection | Verified locally + live over public HTTPS (external desktop client not tested) | FastMCP 2.14.7 stateless Streamable HTTP with a DB-backed bearer verifier. Missing/invalid tokens return 401; disallowed Origin returns 403 (verified live). Official FastMCP client connected to `https://twiggy-genie-api-delta.vercel.app/mcp` and verified `tools/list` (exact eight tools) plus `search_restaurants → get_menu → add → view_cart → preview → place → track → cancel`. Raw JSON-RPC on the public endpoint also verified initialize/tools/list and protected order flow. |
| M4 | Genie agent: natural-language ordering over the same MCP tools, multi-turn cart editing, one clarifying question when ambiguous, preview + explicit confirmation | Verified locally + live streaming endpoint | Rule-based agent plus optional LLM tool-calling agent. Supports cart add/remove/clear/quantity, typo-tolerant dish matching, profile-block explanations, honest no-match alternatives, previews, explicit `yes`/`no` confirmation, and high-value acknowledgement. LLM `place_order` is blocked in code unless a preview was shown and the current message explicitly confirms. Live `/api/agent/stream` emitted SSE `tool` (19), `token` (10), and `done` events. Production uses rules mode (`TWIGGY_LLM_ENABLED=0`). |
| M5 | Code guardrails: allergens, diet, re-confirmation above ₹2,000, ignore injected menu text | Verified locally (+ live core flow) | Diet/allergen/open checks are enforced in shared server-side commerce functions on add, preview, and place. Confirmation IDs expire after five minutes, are cart/user/total bound and single-use. Orders above ₹2,000 require `high_value_ack`. Restaurant descriptions are sanitized and treated as data. Regression tests cover guardrails; live MCP add/preview/place exercised the same server-side confirmation path. |
| M6 | Reproducible eval: ≥25 of 40 supplied intents end to end, reporting task success, constraint violations, average tool calls, latency, cost | Verified locally (report reproducible; public deployment live) | `evals/run_m6_evals.py` runs all 40 supplied intents against isolated users over authenticated HTTP/agent/MCP routes. Latest rule-based report in `evals/latest-report.json`: **40/40 task success, 0/115 constraint violations, 32.27 average tool calls/intent, p50 702.3 ms, p95 1204.0 ms, $0.00** estimated LLM cost. The eval itself was an in-process local run, not a hidden-grader result. |

## Good-to-have features (G1–G3)

| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| G1 | Streaming replies in the Genie UI with readable tool-call trace | Verified live endpoint + locally | `POST /api/agent/stream` SSE emits `status`, `tool`, `token`, `done`; React UI renders streamed reply and tool trace. Live production SSE verified `tool`/`token`/`done` events. |
| G2 | Preference memory from past orders | Verified live endpoint + locally | Persisted order history powers `preference_memory()`, `/api/suggestions`, and "what is my usual order?" replies. Live `/api/suggestions` returned context/memory payload; local tests cover the memory behavior. |
| G3 | Live order-status tracking pushed into chat via SSE | Verified live endpoint + locally | `GET /api/orders/{order_id}/stream` emits named `order_status` SSE events with status and remaining ETA; ownership enforced. The React client subscribes with `addEventListener('order_status', ...)` so the status panel and cancel button update live. Live production stream emitted a `PLACED` event; the simulator reaches `DELIVERED` after 150 seconds, after which cancel is rejected and hidden. |

## Bonus features

| Feature | Status | Notes |
|---------|--------|-------|
| Time-of-day / weather-aware suggestions | Verified live + locally | Deterministic local time/weather context powers `/api/suggestions` and chat suggestion intents; live `/api/suggestions` returned time/weather/suggestion context. No external weather API key or cost. |
| Hinglish support | Locally tested (partial coverage not overclaimed) | Deterministic dish-order, confirmation, vague-request, and suggestion handling is covered by workflow regressions; naturalness varies and full Hinglish coverage is not claimed. |

## Tests, build, and deployment

- Backend: `python -m unittest discover -s tests` → **37 tests pass** (2026-12-25, including Turso adapter code path and order-stream/cancel-window regression).
- Frontend: `npm run build` → production build succeeds.
- M6 eval: `python evals/run_m6_evals.py --limit 40 --data-dir data --output evals/latest-report.json`.
- Seed data: supplied `restaurants.json`, `dishes.json`, and `intents.json` are bundled read-only under `data/`; `TWIGGY_DATA_DIR` remains an optional external override.
- Cost/uptime posture: Vercel Hobby frontend + Python serverless backend (Mumbai `bom1`) and Turso free SQLite-compatible database (Mumbai `aws-ap-south-1`), no card/trial/paid plan, no LLM key in production, no dependency on the local laptop or tunnel. Local demo tunnel processes were stopped and live health/frontend remained `200`.
- Production configuration: backend environment has `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, exact `TWIGGY_CORS_ORIGINS`/`TWIGGY_MCP_ALLOWED_ORIGINS`, `TWIGGY_LLM_ENABLED=0`, `TWIGGY_COOKIE_SECURE=1`; frontend has `VITE_API_BASE=https://twiggy-genie-api-delta.vercel.app`.

## Not yet complete / not claimed

- Real external desktop MCP client testing (Claude Desktop / Cursor / Inspector UI); public-HTTPS transport and the official FastMCP client are verified.
- Hidden 15 adversarial grader tasks and their results.
- Physical-device/browser interaction QA after the final deployment; API/SSE and bundle checks were performed live.
- Dish-specific imagery (absent from the supplied dataset).
- Paid uptime SLA (not part of the free deployment; optional external uptime monitoring can be added).
