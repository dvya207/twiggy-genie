# Twiggy Genie — Working Notes (Historical)

> **Status note (2026-12-23):** This file records earlier development notes and is superseded by `README.md`, `ARCHITECTURE.md`, and `COMPLIANCE_AUDIT.md` for current status and metrics. Claims below about completed bonus features or "30/30 bonus points" are **not** verified. In particular, Hinglish support is only partial and is not claimed as a working bonus.

## Earlier items

1. **Manual order cancel button** — implemented in `src/main.jsx` / `src/styles.css`; calls `cancel_order` for orders in `PLACED` or `ACCEPTED` state. Locally smoke-tested.
2. **Hinglish prompt guidance** — `llm_agent.py` includes optional LLM prompt guidance to mirror Hinglish, but this depends on the external LLM provider, was not verified end-to-end (Groq free-tier quota was exhausted), and the deterministic rule-based agent only recognizes a few suggestion triggers. Treat Hinglish as partial/unclaimed until dedicated tests and a live run exist.
3. **Multi-item cart workflow** — the cart supports multiple dishes; UI menu browsing adds multiple items. In chat, each order-intent turn currently adds the matched dish and refreshes a preview; users can continue adding items or say `no`/`clear cart` to adjust. Explicit multi-item parsing in a single sentence (e.g., "biryani and raita") is not comprehensively covered by tests.

## Current verification

- Backend tests at the time of this historical note: `python -m unittest discover -s tests` → 33 passing (2026-12-23); current suite is 36 passing.
- M6 rule-based eval: 40/40 intents, 0/115 constraint violations, 32.27 average tool calls, p50 702.3 ms, p95 1204.0 ms, $0.00 estimated LLM cost.
- At the time of this 2026-12-23 note no public deployment existed; the app is now live on Vercel Hobby + Turso. See `README.md`, `COMPLIANCE_AUDIT.md`, and `REQUIREMENTS_CHECKLIST.md` for current status.
