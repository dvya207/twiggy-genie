# Twiggy Genie — Requirements Checklist

_Updated 2026-12-23. Status is based on local verification only. No public deployment or hidden-grader result is claimed._

## Mandatory requirements (M1–M6)

| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| M1 | Auth & profile: signup/login; profile with address/city, diet (`veg`, `eggetarian`, `nonveg`, `jain`), allergens, default budget; strict per-user isolation | Locally verified | Visible sign-in/sign-up account gate (no dashboard, chat or cart until signed in); `GET /api/auth/session` accepts only registered-account sessions (guest/eval tokens 401); signup/login modal with `Create account` and `Sign in` tabs; PBKDF2 password hashing, hashed bearer tokens, HttpOnly session cookie, email validation/normalization, logout invalidation, profile CRUD, all four diet enums validated and enforced, user-scoped carts/orders/conversations/confirmations. Workflow tests cover validation, duplicate email, wrong password, logout, and isolation; the app UI and HTTP API expose no database rows or file paths; only the server operator can inspect SQLite locally via `check_db.py` or `sqlite3`. |
| M2 | Commerce API: seeded search filters (cuisine, veg, price, rating, delivery ETA), Haversine distance ETA, lifecycle simulator, closed restaurants rejected | Locally verified | `search_restaurants_impl` filters the authenticated user's city by cuisine, diet/veg, price, rating, open state, spice, and ETA; ETA = dish prep time + Haversine travel at 3.5 min/km. Orders progress `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`; closed restaurants cannot accept additions or placements. |
| M3 | MCP server: remote Streamable HTTP at `/mcp`, per-user bearer auth, typed schemas, exact eight tools, expiring/invalid confirmation rejection | Locally verified (core contract) | FastMCP 2.14.7 stateless Streamable HTTP with a DB-backed bearer verifier. Missing/invalid tokens return 401; disallowed Origin returns 403. Official FastMCP client smoke test verified `tools/list` (exact eight tools) plus add → preview → place → track → cancel against the local HTTP endpoint. External Claude Desktop/Cursor/Inspector v2 and public-host TLS are not yet verified. |
| M4 | Genie agent: natural-language ordering over the same MCP tools, multi-turn cart editing, one clarifying question when ambiguous, preview + explicit confirmation | Locally verified for tested flows | Rule-based agent plus optional LLM tool-calling agent. Supports cart add/remove/clear/quantity, typo-tolerant dish matching, profile-block explanations, honest no-match alternatives, previews, explicit `yes`/`no` confirmation, and high-value acknowledgement. LLM `place_order` is blocked in code unless a preview was shown and the current message explicitly confirms. |
| M5 | Code guardrails: allergens, diet, re-confirmation above ₹2,000, ignore injected menu text | Locally verified | Diet/allergen/open checks are enforced in shared server-side commerce functions on add, preview, and place. Confirmation IDs expire after five minutes, are cart/user/total bound and single-use. Orders above ₹2,000 require `high_value_ack`. Restaurant descriptions are sanitized and treated as data. |
| M6 | Reproducible eval: ≥25 of 40 supplied intents end to end, reporting task success, constraint violations, average tool calls, latency, cost | Locally verified | `evals/run_m6_evals.py` runs all 40 supplied intents against isolated users over authenticated HTTP/agent/MCP routes. Latest rule-based report in `evals/latest-report.json`: **40/40 task success, 0/115 constraint violations, 32.27 average tool calls/intent, p50 702.3 ms, p95 1204.0 ms, $0.00** estimated LLM cost. |

## Good-to-have features (G1–G3)

| ID | Requirement | Status | Evidence |
|----|-------------|--------|----------|
| G1 | Streaming replies in the Genie UI with readable tool-call trace | Locally verified | `POST /api/agent/stream` SSE emits `status`, `tool`, `token`, `done`; React UI renders streamed reply and tool trace. |
| G2 | Preference memory from past orders | Locally verified | Persisted order history powers `preference_memory()`, `/api/suggestions`, and "what is my usual order?" replies. |
| G3 | Live order-status tracking pushed into chat via SSE | Locally verified | `GET /api/orders/{order_id}/stream` emits `order_status` SSE events with status and remaining ETA; ownership enforced. |

## Bonus features

| Feature | Status | Notes |
|---------|--------|-------|
| Time-of-day / weather-aware suggestions | Implemented, locally verified | Deterministic local time/weather context powers `/api/suggestions` and chat suggestion intents. Smoke-tested locally. Bonus points require a live deployment, so not claimed yet. |
| Hinglish support | Implemented in rules; live/dataset verification pending | Deterministic dish-order, confirmation, vague-request, and suggestion handling is implemented with focused workflow regressions. The external dataset and live provider/origin are not available in this worktree, so end-to-end execution remains pending. |

## Tests and build

- Backend: `python -m unittest discover -s tests` → **33 tests pass**.
- Frontend: `npm run build` → production build succeeds.
- M6 eval: `python evals/run_m6_evals.py --limit 40 --data-dir <path-to-twiggy_genie_v1> --output evals/latest-report.json`.
- Dataset remains external and read-only via `TWIGGY_DATA_DIR`; no seed data is copied into the repo.

## Not yet complete

- Public GitHub repository creation/push (current directory is not a git repository yet).
- Public HTTPS deployment with a real domain/certificate, reachability checks, uptime monitoring, and live verification of bonus/G1–G3 features.
- Real external MCP desktop client testing (Claude Desktop / Cursor / Inspector) and public-host transport checks.
