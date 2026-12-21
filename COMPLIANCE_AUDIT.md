# Round 2 Assignment Compliance Audit

**Audit date:** 2026-12-21
**Scope:** Source assignment PDF, supplied v1 dataset, current local production-style container, code/tests, and desktop/mobile UI renders.
**Decision:** **M1–M6 are locally verified against the supplied requirements; public deployment readiness is not claimed.** The project deliberately uses the permitted Python alternative (FastAPI + FastMCP + React/Vite). It does not use the preferred Next.js/TypeScript + Postgres + TypeScript MCP SDK + Vercel AI SDK stack. Dish photography remains unavailable in the supplied dataset.

## Stack interpretation

The PDF presents Next.js/TypeScript + Postgres as the recommended path, then explicitly permits FastAPI + FastMCP with a React or Next.js frontend as an equally valid alternative. The current repository follows that alternative. A rewrite is not required by that wording, and during a seven-day build it would create substantial migration risk. The trade-offs are documented: the assistant is deterministic rather than Vercel-AI-SDK-powered, SQLite is single-instance rather than production-scale Postgres, and public transport/auth interoperability still needs deployment testing.

## Mandatory requirements: PASS / FAIL

| Requirement | Status | Evidence / gap |
|---|---|---|
| M1 — Auth and profile | **PASS (local verification)** | Signup/login, all four diets, address/allergens/budget, hashed password and bearer-token storage, user-scoped carts and order queries. Automated checks cover different-user cart isolation and cross-user order access; an additional local named-volume restart check preserved user, token, cart, and order. Public database/hosting setup remains outstanding. |
| M2 — Commerce API | **PASS (local verification)** | Uses all 120 restaurants/3,000 dishes; filters, Haversine-based ETA plus prep time, city-only profile coordinates, closed-restaurant rejection, and elapsed-time order lifecycle. Final audit corrected requested-city filtering so results remain scoped to the authenticated user's profile city. Tests cover discovery, menus, closed restaurants, and order lifecycle. |
| M3 — Authenticated MCP | **PASS for the verified core contract; protocol edge partial** | Official FastMCP stateless Streamable HTTP at `/mcp`; actual FastMCP client connected with bearer auth; all eight named tools were listed and invoked in a complete order lifecycle. Missing/invalid-token 401 responses are verified; typed schemas and Origin rejection are covered. Public network/TLS and newer mirrored-protocol-header mismatch behavior have not been tested. |
| M4 — Genie agent | **PASS for supplied scenarios; deterministic NLP scope noted** | Added persisted per-user conversation context, profile updates (city/diet/allergens/budget), MCP-backed restaurant/menu discovery, safe alternatives, cart add/remove/clear/quantity, actual previews, explicit conversational yes/no, ambiguous-consent refusal, and a separate high-value acknowledgement. Focused workflow tests cover these behaviors. This is a deterministic intent/rules assistant, not a general LLM or Vercel AI SDK implementation; broader free-form language remains a limitation. |
| M5 — Deterministic guardrails | **PASS (local verification)** | Diet/allergen/open-state checks occur in server-side commerce paths; preview and placement recheck orderability; confirmation IDs are expiring, single-use, user/cart/total bound; >₹2,000 requires acknowledgement. Restaurant descriptions are treated as data by the deterministic agent. Regression tests cover allergens, diet, closed restaurants, high-value acknowledgements, stale/reused confirmations, user ownership, and prompt-injection text. |
| M6 — Reproducible end-to-end evals | **PASS (local, 40 supplied intents)** | `evals/run_m6_evals.py` runs all 40 supplied intent IDs against isolated app state. It calls authenticated REST/agent and actual authenticated `/mcp` HTTP routes, checks real discovery/menu constraints, validates preview/cart totals and conversational consent for order cases, checks persisted orders/cart changes, and independently smoke-tests all eight tools plus auth/isolation. Latest run: 40/40 task success, 0/115 checked-constraint violations, 32.02 average measured MCP/agent tool calls per intent, p50 436 ms, p95 820.9 ms. This is in-process local HTTP testing, not public-host testing or a hidden-grader result. |
| Supplied dataset integrity | **PASS** | Configurable `TWIGGY_DATA_DIR`; deployment mounts original directory read-only and excludes it from the image build. Source JSON permissions remained 0600 and content was not copied or modified during audit. |
| User-requested dish imagery | **FAIL / unavailable in source data** | The supplied dataset contains only JSON/CSV files; neither restaurant nor dish records have image URL/path fields, and no image files are present. Current UI displays abstract restaurant artwork, not dish-specific images. Adding imagery would require an approved external image source or user-supplied assets; no fabricated dish-photo mapping was introduced. |
| Docker Compose and persistent state | **PASS locally; production operations PARTIAL** | Compose validates, image builds, health check passes; dataset is read-only mounted; SQLite WAL/full synchronous settings and persistent named volume were checked across container restarts. Single-instance only. Backup/restore, production domain, production volume management, and live hosting remain unconfigured. |
| HTTPS/public endpoint | **PARTIAL / NOT VERIFIED** | Caddy automatic-HTTPS reverse-proxy configuration is present; backend is bound to loopback and exact domain is used for Origin/CORS allowlists. No production DNS name, host, firewall, valid public certificate, external reachability, or uptime monitoring was supplied or verified. |

Updated implementation evidence during this audit: restaurant discovery remains scoped to the authenticated user's city. Added 6 focused M4 tests (21 backend tests pass total) and a reproducible 40-intent M6 runner. Compose includes Caddy for automatic HTTPS; Compose configuration, image build, and Caddyfile parsing/validation pass locally. Caddy was not started for a real public domain, so no certificate or public endpoint was verified.

## Authentication, isolation, MCP, and order-flow verification

- Signup/login and `/api/profile` persist against the durable local Compose volume. User bearer tokens survive restarts; password hashes and token hashes are persisted rather than raw passwords/tokens.
- Cart and order database queries are user-scoped. Automated tests verify separate carts and block another user from tracking an order. Persistent-volume smoke test verified an account, cart, and order after container restart.
- FastMCP client authenticated to the actual local container endpoint. `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order` each returned successful results in the lifecycle check. The new M6 runner exercises the authenticated MCP HTTP routes in-process for each supplied intent, plus a separate full eight-tool lifecycle.
- In Delhi and Pune, exact chicken biryani was unavailable. The agent returned real available chicken dishes, communicated that it was offering alternatives and would await confirmation, and successful order-placement tests used preview confirmation IDs. Quantity changes, stale/reused IDs, high-value acknowledgements, and cancellation are covered by tests.
- The UI requests a cart preview before exposing its “Confirm & place order” button; the server additionally requires a fresh cart-bound confirmation ID. In chat, exact clear affirmative language is required after preview; ambiguous “sounds good” does not place an order, and “no” cancels without placement. High-value orders require a distinct acknowledgement of the amount.

## Desktop/mobile UI check

Headless Chromium renders at 1440×1000 and 390×844 showed the built React app, loaded restaurant data, no obvious horizontal overflow at those sizes, and the expected responsive one-column mobile layout. This was a visual render check, not exhaustive interaction/accessibility testing on physical devices. CSS sets a 360px minimum body width; 320px-wide viewports are not verified.

## Optional improvements (not mandatory M1–M6)

- G1 streaming chat is not implemented; tool traces are collapsible but replies are not streamed.
- G2 preference memory from past orders is not implemented.
- G3 an SSE order-status endpoint exists, but live status is not pushed into the assistant chat UI.
- No bonus feature (voice, Hinglish, group order, or equivalent) was verified.
- Broaden scenario coverage and run current MCP Inspector/Cursor/Claude Desktop validation against the real public HTTPS origin.

## Remaining steps before public deployment

1. Select the production host and DNS domain, point DNS to it, and permit inbound 80/443 (and UDP 443 if HTTP/3 is desired). Set private `.env` values: data mount path, readable UID/GID, and `TWIGGY_DOMAIN`.
2. Start the Compose stack with Caddy, verify certificate issuance/renewal, HTTPS redirects/origin allowlists, external `/api/health`, and authenticated `/mcp` from a remote network.
3. Define volume backup/restore and retention procedures; verify recovery. Keep the current SQLite deployment to one API instance or migrate to managed transactional Postgres before scaling horizontally.
4. For stronger production confidence, add external network MCP interoperability testing and broaden M4 language coverage beyond the supplied 40 deterministic scenarios. The local M6 requirement of at least 25 supplied intents has been exceeded (40 executed); keep the report reproducible and rerun it after material changes.
5. Obtain approved dish-specific image assets or URLs if those are a product/assignment requirement; validate licensing, image-to-dish mapping, responsive sizing, and accessible alt text.
6. Run physical-device/browser interaction QA and establish external uptime monitoring for the assignment evaluation window.

## Known limitations

- No public deployment has occurred. Local container checks do not prove internet reachability, certificate behavior, public database durability, or uptime.
- The conversational assistant is deterministic and does not use the preferred Vercel AI SDK; do not describe it as a general-purpose LLM agent. M4/M6 status is local verification only.
- The dataset has no images, so dish-specific imagery cannot be verified or displayed from it.
- FastMCP was exercised with a current installed client locally, but assignment-grader interoperability and the public endpoint's TLS/DNS behavior remain unverified.
- SQLite persistent volume is appropriate only for a single API instance and needs operational backup/restore testing.

