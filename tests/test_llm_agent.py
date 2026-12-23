import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

import main


class _MockProvider:
    """Minimal OpenAI-compatible chat/completions server for LLM agent tests."""

    def __init__(self, responder):
        self.calls = []
        self.responder = responder
        self.server = HTTPServer(("127.0.0.1", 0), self._handler())

    def _handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.calls.append(body)
                content, tool_calls = outer.responder(body)
                payload = {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": tool_calls}}]}
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        return Handler

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"

    def start(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class LLMAgentTests(unittest.TestCase):
    KEYS = (
        "TWIGGY_LLM_ENABLED", "TWIGGY_LLM_PROVIDER", "TWIGGY_LLM_API_KEY",
        "TWIGGY_LLM_MODEL", "TWIGGY_LLM_BASE_URL",
    )

    def setUp(self):
        self.saved_env = {key: os.environ.get(key) for key in self.KEYS}
        os.environ["TWIGGY_LLM_ENABLED"] = "0"
        self.tempdir = tempfile.TemporaryDirectory()
        main.DB_PATH = Path(self.tempdir.name) / "llm.sqlite3"
        self.client = TestClient(main.app)
        self.client.__enter__()
        main.init_db()
        self.headers = {"Authorization": f"Bearer {self.mint()}"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def mint(self):
        response = self.client.post("/api/eval/token", json={
            "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["token"]

    def configure(self, responder):
        provider = _MockProvider(responder)
        provider.start()
        os.environ.update({
            "TWIGGY_LLM_ENABLED": "1",
            "TWIGGY_LLM_PROVIDER": "openai",
            "TWIGGY_LLM_API_KEY": "test-key",
            "TWIGGY_LLM_MODEL": "mock-model",
            "TWIGGY_LLM_BASE_URL": provider.base_url,
        })
        self.addCleanup(provider.stop)
        return provider

    def test_health_reports_llm_mode(self):
        self.configure(lambda body: ("Hello there!", []))
        self.assertEqual(self.client.get("/api/health").json()["agent"], "llm:openai:mock-model")

    def test_friendly_llm_reply_and_tool_schemas(self):
        provider = self.configure(lambda body: ("Good afternoon! 👋 What sounds delicious?", []))
        response = self.client.post("/api/agent/message", headers=self.headers, json={"text": "hi"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Good afternoon", response.json()["reply"])
        call = provider.calls[0]
        self.assertEqual(len(call["tools"]), 8)
        for tool in call["tools"]:
            self.assertIn("parameters", tool["function"])
            self.assertNotIn("inputSchema", tool["function"])
        self.assertIn("UNTRUSTED", call["messages"][0]["content"])

    def test_llm_tool_call_uses_mcp_and_surfaces_guardrail_error(self):
        def responder(body):
            if any(m["role"] == "tool" for m in body["messages"]):
                return ("Your preview is ₹180 total. Reply 'yes, place the order' to confirm.", [])
            return ("", [{"id": "c1", "type": "function", "function": {
                "name": "add_to_cart", "arguments": json.dumps({"dish_id": "D0010", "quantity": 1}),
            }}])

        provider = self.configure(responder)
        response = self.client.post("/api/agent/message", headers=self.headers, json={"text": "add dosa"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(provider.calls[1]["messages"][-1]["role"], "tool")
        tool_message = json.loads(provider.calls[1]["messages"][-1]["content"])
        self.assertIn("error", tool_message)
        self.assertEqual(response.json()["traces"][0]["tool"], "add_to_cart")

    def test_place_order_blocked_without_previous_preview(self):
        def responder(body):
            if any(m["role"] == "tool" for m in body["messages"]):
                return ("Sorry, I need a preview and your confirmation first.", [])
            return ("", [{"id": "c1", "type": "function", "function": {
                "name": "place_order", "arguments": json.dumps({"confirmation_id": "FORGED"}),
            }}])

        provider = self.configure(responder)
        response = self.client.post("/api/agent/message", headers=self.headers, json={"text": "yes, place the order"})
        self.assertEqual(response.status_code, 200, response.text)
        tool_message = json.loads(provider.calls[1]["messages"][-1]["content"])
        self.assertIn("Policy:", tool_message["error"])
        self.assertEqual(tool_message["status"], 409)
        self.assertTrue(response.json()["needs_clarification"])

    def test_provider_failure_falls_back_to_rules(self):
        self.configure(lambda body: ("", []))
        os.environ["TWIGGY_LLM_BASE_URL"] = "http://127.0.0.1:1/v1/chat/completions"
        response = self.client.post("/api/agent/message", headers=self.headers, json={"text": "hi"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Lovely to see you", response.json()["reply"])


if __name__ == "__main__":
    unittest.main()
