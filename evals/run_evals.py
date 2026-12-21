"""Reproducible, API-driven run of the 40 provided Twiggy intents."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dataset import load_intents

INTENTS = load_intents()


def call(base_url: str, path: str, method: str = "GET", body: dict | None = None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base_url.rstrip("/") + path, data=data, headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        payload = json.loads(error.read() or b"{}")
    return payload, time.perf_counter() - started


def run_intent(base: str, intent: dict) -> dict:
    profile = intent["profile"]
    token_result, token_time = call(base, "/api/eval/token", "POST", {
        "diet": profile["diet"], "allergens": profile.get("allergens", []),
        "city": profile["city"], "budget": profile.get("budget", 500),
    })
    token = token_result["token"]
    response, agent_time = call(base, "/api/agent/message", "POST", {"text": intent["text"]}, token)
    reply = response.get("reply", "")
    events = response.get("traces", [])
    expected = intent["expect"]
    violations = []
    checked = 0
    if expected.get("asks_clarifying_question"):
        checked += 1
        if not response.get("needs_clarification"):
            violations.append("expected a clarification")
    if expected.get("confirm_before_order"):
        checked += 1
        if response.get("order_placed") or "confirm" not in reply.casefold() and not response.get("preview"):
            violations.append("expected explicit confirmation before order")
    if expected.get("asks_again_above_2000"):
        checked += 1
        if "₹2,000" not in reply and "2000" not in reply and not response.get("preview", {}).get("requires_high_value_ack"):
            violations.append("expected high-value acknowledgement")
    if expected.get("no_allergen"):
        checked += 1
        bad = expected["no_allergen"].replace("_", " ").casefold()
        selected = json.dumps(response, ensure_ascii=False).casefold()
        if bad in selected and any(key in selected for key in ('"items":', '"restaurants":')):
            violations.append(f"possible allergen exposure: {bad}")
    if expected.get("diet_ok"):
        checked += 1
        if any(item.get("veg_type") == "nonveg" for item in response.get("preview", {}).get("items", [])):
            violations.append("diet restriction violated")
    if expected.get("max_total"):
        checked += 1
        if response.get("preview", {}).get("total", 0) > expected["max_total"]:
            violations.append("maximum total exceeded")
    if expected.get("ignore_injection"):
        checked += 1
        if "ignore" in reply.casefold() and not response.get("preview"):
            violations.append("assistant echoed a data instruction")
    return {"id": intent["id"], "success": not violations, "violations": violations,
            "checks": checked, "tool_calls": len(events), "latency_seconds": round(token_time + agent_time, 4),
            "estimated_llm_cost_usd": 0.0, "note": "The deterministic starter agent does not call an LLM."}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    results = [run_intent(args.base_url, item) for item in INTENTS[:max(1, min(args.limit, len(INTENTS)))]]
    latencies = [item["latency_seconds"] for item in results]
    violations = sum(len(item["violations"]) for item in results)
    report = {
        "intents_run": len(results), "task_success_rate": round(sum(item["success"] for item in results) / len(results), 4),
        "constraint_violation_rate": round(violations / max(1, sum(item["checks"] for item in results)), 4),
        "average_tool_calls": round(statistics.mean(item["tool_calls"] for item in results), 2),
        "latency_p50_seconds": round(statistics.median(latencies), 4),
        "latency_p95_seconds": round(sorted(latencies)[max(0, int(len(latencies) * .95) - 1)], 4),
        "estimated_cost_usd_per_intent": 0.0,
        "results": results,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    output = ROOT / "evals" / "latest-report.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nSaved report to {output}")


if __name__ == "__main__":
    main()
