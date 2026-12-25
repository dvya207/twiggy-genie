# G1, G2, G3 — Good-to-Have Features Explained

In the Round 2 assignment PDF, **G1–G3 are the three "Good to Have" product features**, not LLM model tiers. The earlier version of this file incorrectly described them as Groq model generations and included a live API key; that content has been removed.

| ID | Assignment feature | Current status (2026-12-25) | Evidence / caveat |
|----|--------------------|-----------------------------|-------------------|
| G1 | Streaming replies in the Genie web UI with a readable tool-call trace | Implemented, verified live endpoint + locally | `POST /api/agent/stream` emits SSE `status`, `tool`, `token`, and `done` events; the React UI renders streamed text and the tool trace. Live production SSE at `https://twiggy-genie-api-delta.vercel.app` emitted `tool`/`token`/`done` events; local workflow tests cover the UI flow. |
| G2 | Preference memory from past orders (e.g., "your usual from ...?") | Implemented, verified live endpoint + locally | `preference_memory()` reads the user's persisted order history; `/api/suggestions` and chat requests such as "what is my usual order?" use it. Live `/api/suggestions` returned context/memory payload; local workflow tests cover order-history memory. |
| G3 | Live order-status tracking pushed into the chat via SSE or WebSocket | Implemented, verified live endpoint + locally | `GET /api/orders/{order_id}/stream` streams `order_status` events including status and remaining ETA; ownership is enforced. Live production SSE emitted a `PLACED` order-status event; local workflow tests cover tracking. |

The app is live on the free Vercel Hobby + Turso deployment (web app `https://twiggy-geniee-psi.vercel.app`, API/MCP `https://twiggy-genie-api-delta.vercel.app`). G1–G3 and deterministic time/weather suggestions are verified live at the HTTP/SSE level; bonus scoring from the assignment grader is not known.

## LLM provider note

The optional LLM-backed chat agent (`llm_agent.py`) uses an OpenAI-compatible API (Groq, OpenAI, OpenRouter, or Gemini). Provider settings belong only in the local, git-ignored `.env` file — never commit API keys or paste them into documentation. With no key configured, or when the provider is unavailable, the app falls back to the deterministic rule-based agent over the same eight MCP tools. See `README.md` and `ARCHITECTURE.md` for current setup and eval metrics.
