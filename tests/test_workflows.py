import asyncio
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

# Keep the deterministic workflow suite isolated from a developer's local .env key.
os.environ["TWIGGY_LLM_ENABLED"] = "0"

import main


class TwiggyWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        main.DB_PATH = Path(self.tempdir.name) / "test.sqlite3"
        self.client = TestClient(main.app)
        self.client.__enter__()
        main.init_db()
        self.city = "Bengaluru"
        self.token = self.mint("veg", [], 500)
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.tempdir.cleanup()

    def mint(self, diet="veg", allergens=None, budget=500):
        response = self.client.post("/api/eval/token", json={
            "diet": diet, "allergens": allergens or [], "city": self.city, "budget": budget,
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["token"]

    def mcp(self, tool, args=None, token=None):
        response = self.client.post("/mcp", headers={"Authorization": f"Bearer {token or self.token}", "Accept": "application/json, text/event-stream"}, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": tool, "arguments": args or {}},
        })
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()["result"]
        if result.get("isError"):
            return {"isError": True, "structuredContent": {"error": result.get("content", [{}])[0].get("text", "")}}
        return {**result, "isError": False}

    def test_seed_data_and_discovery_are_real(self):
        self.assertEqual(len(main.RESTAURANTS), 120)
        self.assertEqual(len(main.DISHES), 3000)
        self.assertEqual(len(main.INTENTS), 40)
        result = self.client.get("/api/restaurants?city=Bengaluru", headers=self.headers)
        self.assertEqual(result.status_code, 200)
        restaurants = result.json()["restaurants"]
        self.assertTrue(restaurants)
        self.assertTrue(all(item["city"] == "Bengaluru" and item["eta_minutes"] > 0 for item in restaurants))
        scoped = self.mcp("search_restaurants", {"q": "", "is_open": True})["structuredContent"]["restaurants"]
        self.assertTrue(all(item["city"] == "Bengaluru" for item in scoped))
        cross_city = self.client.get("/api/restaurants?city=Delhi", headers=self.headers).json()["restaurants"]
        self.assertTrue(all(item["city"] == "Bengaluru" for item in cross_city))
        rid = restaurants[0]["id"]
        menu = self.client.get(f"/api/restaurants/{rid}/menu", headers=self.headers)
        self.assertEqual(menu.status_code, 200)
        self.assertTrue(menu.json()["dishes"])

    def test_mcp_initialize_and_exact_tools(self):
        self.assertEqual(self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code, 401)
        listed = self.client.post("/mcp", headers={**self.headers, "Accept": "application/json, text/event-stream"}, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}}).json()["result"]["tools"]
        names = {tool["name"] for tool in listed}
        self.assertEqual(names, {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"})
        self.assertTrue(all(tool.get("inputSchema", {}).get("type") == "object" for tool in listed))
        self.assertTrue(all(tool.get("outputSchema", {}).get("type") == "object" for tool in listed))

    def test_auth_and_per_user_cart_isolation(self):
        self.assertEqual(self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code, 401)
        private = self.mint()
        self.assertEqual(self.mcp("add_to_cart", {"dish_id": "D0001"})["isError"], False)
        other_cart = self.mcp("view_cart", token=private)["structuredContent"]
        self.assertEqual(other_cart["items"], [])

    def test_diet_and_allergen_guardrails(self):
        nonveg = main.DISH_BY_ID[next(d["id"] for d in main.DISHES if d["veg_type"] == "nonveg")]
        added = self.mcp("add_to_cart", {"dish_id": nonveg["id"]})
        self.assertTrue(added["isError"])
        peanut = next(d for d in main.DISHES if any(main.normalize_allergen(a) == "peanut" for a in d["allergens"]))
        peanut_token = self.mint("nonveg", ["groundnut"])
        rejected = self.mcp("add_to_cart", {"dish_id": peanut["id"]}, peanut_token)
        self.assertTrue(rejected["isError"])
        self.assertIn("Allergen restriction", rejected["structuredContent"]["error"])
        egg_token = self.mint("eggetarian")
        egg_dish = next(d for d in main.DISHES if d["veg_type"] == "egg")
        self.assertFalse(self.mcp("add_to_cart", {"dish_id": egg_dish["id"]}, egg_token)["isError"])

    def test_cart_preview_order_track_and_cancel(self):
        self.assertFalse(self.mcp("add_to_cart", {"dish_id": "D0001", "quantity": 2})["isError"])
        cart = self.mcp("view_cart")["structuredContent"]
        self.assertEqual(cart["items"][0]["quantity"], 2)
        preview = self.mcp("preview_order")["structuredContent"]
        order = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]})["structuredContent"]
        self.assertEqual(order["status"], "PLACED")
        self.assertTrue(self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]})["isError"])
        tracked = self.mcp("track_order", {"order_id": order["order_id"]})["structuredContent"]
        self.assertEqual(tracked["id"], order["order_id"])
        cancelled = self.mcp("cancel_order", {"order_id": order["order_id"]})["structuredContent"]
        self.assertEqual(cancelled["status"], "CANCELLED")

    def test_delivered_order_rejects_cancel_and_stream_emits_named_event(self):
        self.mcp("add_to_cart", {"dish_id": "D0001"})
        preview = self.mcp("preview_order")["structuredContent"]
        order = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]})["structuredContent"]

        async def first_stream_chunk():
            response = await main.order_stream(order["order_id"], main.resolve_user(self.token))
            return await anext(response.body_iterator)

        self.assertIn("event: order_status", asyncio.run(first_stream_chunk()))

        placed_at = main.now_ts()
        with patch.object(main, "now_ts", return_value=placed_at + 151):
            tracked = self.mcp("track_order", {"order_id": order["order_id"]})["structuredContent"]
            self.assertEqual(tracked["status"], "DELIVERED")
            denied = self.mcp("cancel_order", {"order_id": order["order_id"]})
            self.assertTrue(denied["isError"])
            self.assertIn("DELIVERED", denied["structuredContent"]["error"])

    def test_authenticated_mcp_alternative_to_successful_order_journey(self):
        self.city = "Delhi"
        token = self.mint("nonveg", [], 1500)
        headers = {"Authorization": f"Bearer {token}"}
        listed = self.client.post("/mcp", headers={**headers, "Accept": "application/json, text/event-stream"}, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {},
        }).json()["result"]["tools"]
        names = {tool["name"] for tool in listed}
        self.assertEqual(names, {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order", "cancel_order"})

        unavailable = self.client.get("/api/dishes/search?q=chicken%20biryani", headers=headers).json()["dishes"]
        self.assertFalse(any("biryani" in dish["name"].casefold() for dish in unavailable if dish["available"]))
        recommendation = self.client.post("/api/agent/message", headers=headers, json={"text": "chicken biryani for two"}).json()
        self.assertTrue(recommendation["dishes"])
        self.assertIn("chicken alternatives", recommendation["reply"])
        self.assertIn("confirm", recommendation["reply"].casefold())
        choice = recommendation["dishes"][0]
        self.assertTrue(choice["available"])

        found = self.mcp("search_restaurants", {"q": choice["restaurant"]["name"], "is_open": True}, token)["structuredContent"]
        self.assertTrue(found["restaurants"])
        menu = self.mcp("get_menu", {"restaurant_id": choice["restaurant_id"]}, token)["structuredContent"]
        self.assertIn(choice["id"], {dish["id"] for dish in menu["dishes"]})
        added = self.mcp("add_to_cart", {"dish_id": choice["id"], "quantity": 1}, token)["structuredContent"]
        self.assertEqual(added["items"][0]["quantity"], 1)

        changed = self.client.patch(f"/api/cart/items/{choice['id']}", headers=headers, json={"quantity": 2})
        self.assertEqual(changed.status_code, 200, changed.text)
        cart = self.mcp("view_cart", token=token)["structuredContent"]
        self.assertEqual(cart["items"][0]["quantity"], 2)
        preview = self.mcp("preview_order", token=token)["structuredContent"]
        self.assertIn("confirmation_id", preview)
        order = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, token)["structuredContent"]
        self.assertEqual(order["status"], "PLACED")
        tracked = self.mcp("track_order", {"order_id": order["order_id"]}, token)["structuredContent"]
        self.assertEqual(tracked["id"], order["order_id"])
        cancelled = self.mcp("cancel_order", {"order_id": order["order_id"]}, token)["structuredContent"]
        self.assertEqual(cancelled["status"], "CANCELLED")

    def test_unavailable_closed_menu_items_are_not_marked_available(self):
        restaurant = next(r for r in main.RESTAURANTS if not r["is_open"] and r["city"] == self.city)
        api_menu = self.client.get(f"/api/restaurants/{restaurant['id']}/menu", headers=self.headers).json()
        self.assertTrue(api_menu["dishes"])
        self.assertTrue(all(not dish["available"] for dish in api_menu["dishes"]))
        mcp_menu = self.mcp("get_menu", {"restaurant_id": restaurant["id"]})["structuredContent"]
        self.assertTrue(all(not dish["available"] for dish in mcp_menu["dishes"]))

    def test_user_cart_and_auth_survive_app_restart(self):
        signup = self.client.post("/api/auth/signup", json={
            "email": "persist@example.com", "password": "persistent-pass", "city": self.city, "diet": "veg",
        })
        self.assertEqual(signup.status_code, 200, signup.text)
        token = signup.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        added = self.client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})
        self.assertEqual(added.status_code, 200, added.text)
        preview = self.mcp("preview_order", token=token)["structuredContent"]
        order = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]}, token)["structuredContent"]
        self.assertEqual(order["status"], "PLACED")
        self.client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})

        self.client.__exit__(None, None, None)
        self.client = TestClient(main.app)
        self.client.__enter__()
        profile = self.client.get("/api/profile", headers=headers)
        cart = self.client.get("/api/cart", headers=headers)
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["email"], "persist@example.com")
        self.assertEqual(cart.status_code, 200, cart.text)
        self.assertEqual(cart.json()["items"][0]["quantity"], 2)
        tracked = self.mcp("track_order", {"order_id": order["order_id"]}, token)["structuredContent"]
        self.assertEqual(tracked["id"], order["order_id"])

    def test_confirmation_is_bound_to_cart_and_user(self):
        self.mcp("add_to_cart", {"dish_id": "D0001"})
        confirmation = self.mcp("preview_order")["structuredContent"]["confirmation_id"]
        second_veg_dish = next(d for d in main.DISHES if d["id"] != "D0001" and d["veg_type"] == "veg")
        self.assertFalse(self.mcp("add_to_cart", {"dish_id": second_veg_dish["id"]})["isError"])
        self.assertTrue(self.mcp("place_order", {"confirmation_id": confirmation})["isError"])

    def test_high_value_acknowledgement_is_required(self):
        expensive = next(d for d in main.DISHES if d["price"] >= 300)
        self.mcp("add_to_cart", {"dish_id": expensive["id"], "quantity": 7})
        preview = self.mcp("preview_order")["structuredContent"]
        self.assertTrue(preview["requires_high_value_ack"])
        result = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]})
        self.assertTrue(result["isError"])
        self.assertIn("acknowledgement", result["structuredContent"]["error"])

    def test_closed_restaurant_rejects_cart_add(self):
        restaurant = next(r for r in main.RESTAURANTS if not r["is_open"])
        dish = next(d for d in main.DISHES if d["restaurant_id"] == restaurant["id"] and not main.compatibility_issue(main.resolve_user(self.token), d))
        result = self.mcp("add_to_cart", {"dish_id": dish["id"]})
        self.assertTrue(result["isError"])
        self.assertIn("closed", result["structuredContent"]["error"].casefold())

    def test_eval_agent_uses_real_safe_dishes_and_clarifies(self):
        response = self.client.post("/api/agent/message", headers=self.headers, json={"text": "I want prawn curry"})
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertTrue(result.get("refused") or result.get("alternatives"))
        self.assertTrue(result.get("dishes"))
        vague = self.client.post("/api/agent/message", headers=self.headers, json={"text": "something nice"})
        self.assertTrue(vague.json()["needs_clarification"])

    def agent(self, text, token=None):
        response = self.client.post("/api/agent/message", headers={"Authorization": f"Bearer {token or self.token}"}, json={"text": text})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_agent_requires_clear_confirmation_and_places_after_preview(self):
        dish = main.DISH_BY_ID["D0001"]
        self.assertFalse(main.compatibility_issue(main.resolve_user(self.token), dish))
        first = self.agent(f"Order {dish['name']}")
        self.assertIn("preview", first)
        persisted = self.mcp("view_cart")["structuredContent"]
        self.assertEqual(first["preview"]["total"], persisted["total"])
        ambiguous = self.agent("sounds good")
        self.assertTrue(ambiguous["needs_clarification"])
        with main.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)
        placed = self.agent("yes, place the order")
        self.assertEqual(placed["order"]["status"], "PLACED")
        self.assertEqual(main.get_cart(main.resolve_user(self.token)["id"]), {})

    def test_agent_no_cancels_pending_confirmation_without_order(self):
        dish = main.DISH_BY_ID["D0001"]
        self.agent(f"Order {dish['name']}")
        result = self.agent("no")
        self.assertTrue(result["cancelled"])
        with main.db() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)
        self.assertEqual(sum(main.get_cart(main.resolve_user(self.token)["id"]).values()), 1)

    def test_agent_profile_updates_and_persists_preferences(self):
        result = self.agent("Switch me to Delhi, keep me Jain, under 300, no peanuts")
        self.assertEqual(result["profile_changes"], ["avoiding peanut", "location changed to Delhi", "diet changed to jain", "budget set to ₹300"])
        profile = self.client.get("/api/profile", headers=self.headers).json()
        self.assertEqual(profile["city"], "Delhi")
        self.assertEqual(profile["diet"], "jain")
        self.assertIn("peanut", profile["allergens"])
        self.assertEqual(profile["budget"], 300)

    def test_agent_quantity_remove_and_clear_cart(self):
        self.assertIn("preview", self.agent(f"Order {main.DISH_BY_ID['D0001']['name']}").keys())
        changed = self.agent("change it to 2")
        self.assertEqual(changed["cart"]["items"][0]["quantity"], 2)
        removed = self.agent("remove it")
        self.assertEqual(removed["cart"]["items"], [])
        self.assertTrue(self.agent("yes")["needs_clarification"])

    def test_agent_context_is_isolated_between_users(self):
        other = self.mint()
        self.agent("something nice")
        result = self.agent("yes", other)
        self.assertTrue(result["needs_clarification"])
        self.assertNotIn("order", result)

    def test_agent_offers_safe_alternatives_for_egg_allergy(self):
        token = self.mint("eggetarian", ["egg"])
        result = self.agent("egg fried rice please", token)
        self.assertTrue(result.get("alternatives") or result.get("refused"))
        self.assertTrue(all("egg" not in {main.normalize_allergen(a) for a in dish["allergens"]}
                            and dish["veg_type"] != "egg" for dish in result.get("dishes", [])))

    def test_login_profile_and_eval_address(self):
        signup = self.client.post("/api/auth/signup", json={"email": "person@example.com", "password": "correct-horse", "city": "Pune", "address": "Aundh", "diet": "eggetarian", "allergens": ["soy"], "budget": 400})
        self.assertEqual(signup.status_code, 200, signup.text)
        login = self.client.post("/api/auth/login", json={"email": "person@example.com", "password": "correct-horse"})
        self.assertEqual(login.status_code, 200, login.text)
        profile = self.client.get("/api/profile", headers={"Authorization": f"Bearer {login.json()['token']}"})
        self.assertEqual(profile.json()["address"], "Aundh")
        self.assertEqual(profile.json()["diet"], "eggetarian")

    def test_auth_validation_logout_and_password_storage(self):
        bad_email = self.client.post("/api/auth/signup", json={"email": "not-an-email", "password": "correct-horse", "city": "Pune", "diet": "veg"})
        self.assertEqual(bad_email.status_code, 422)
        short_password = self.client.post("/api/auth/signup", json={"email": "short@example.com", "password": "short", "city": "Pune", "diet": "veg"})
        self.assertEqual(short_password.status_code, 422)

        signup = self.client.post("/api/auth/signup", json={"email": "  Mixed.Case@Example.COM ", "password": "correct-horse", "city": "Pune", "diet": "jain", "allergens": ["peanut"]})
        self.assertEqual(signup.status_code, 200, signup.text)
        self.assertEqual(signup.json()["user"]["email"], "mixed.case@example.com")
        duplicate = self.client.post("/api/auth/signup", json={"email": "mixed.case@example.com", "password": "another-pass", "city": "Pune", "diet": "veg"})
        self.assertEqual(duplicate.status_code, 409)
        wrong = self.client.post("/api/auth/login", json={"email": "mixed.case@example.com", "password": "wrong-password"})
        self.assertEqual(wrong.status_code, 401)

        with main.db() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE email=?", ("mixed.case@example.com",)).fetchone()
        self.assertIsNotNone(row)
        self.assertNotIn("correct-horse", row["password_hash"])
        self.assertEqual(len(row["password_hash"].split(":")), 2)

        token = signup.json()["token"]
        self.assertEqual(self.client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).status_code, 200)
        logout = self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).status_code, 401)
        again = self.client.post("/api/auth/login", json={"email": "mixed.case@example.com", "password": "correct-horse"})
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(again.json()["user"]["email"], "mixed.case@example.com")

    def test_cross_user_order_access_is_blocked(self):
        self.mcp("add_to_cart", {"dish_id": "D0001"})
        preview = self.mcp("preview_order")["structuredContent"]
        order = self.mcp("place_order", {"confirmation_id": preview["confirmation_id"]})["structuredContent"]
        other = self.mint()
        self.assertTrue(self.mcp("track_order", {"order_id": order["order_id"]}, other)["isError"])

    def test_agent_understands_mysore_masala_dosa_typo_and_echoes_request(self):
        first = self.agent("i want to order mysore msala dosa")
        self.assertIn("preview", first)
        self.assertIn("mysore masala dosa", first["reply"].casefold())
        self.assertEqual(first["cart"]["items"][0]["name"], "Mysore Masala Dosa (Regular)")
        placed = self.agent("yes, place the order")
        self.assertEqual(placed["order"]["status"], "PLACED")

        second_token = self.mint()
        second = self.agent("i want mysore masala  dosa", second_token)
        self.assertIn("preview", second)
        self.assertIn("Mysore Masala Dosa", second["cart"]["items"][0]["name"])
        self.assertNotIn("Paneer Butter Masala", second["reply"])

    def test_agent_explains_jain_profile_block_and_offers_jain_alternatives(self):
        token = self.mint("jain")
        result = self.agent("i want to order mysore msala dosa", token)
        self.assertNotIn("preview", result)
        self.assertTrue(result.get("alternatives"))
        self.assertTrue(result.get("refused"))
        self.assertIn("Jain-friendly", result["reply"])
        self.assertIn("isn't marked Jain-friendly", result["reply"])
        self.assertTrue(result["dishes"])
        for dish in result["dishes"]:
            self.assertTrue(dish["available"])
            self.assertTrue(dish["jain_friendly"])
            self.assertEqual(dish["veg_type"], "veg")
        self.assertTrue(any(dish["name"].startswith(("Idli Sambar", "Medu Vada", "Rava Upma", "Lemon Rice")) for dish in result["dishes"]))
        self.assertEqual(main.get_cart(main.resolve_user(token)["id"]), {})

        chosen = self.agent("the first one", token)
        self.assertIn("preview", chosen)
        ambiguous = self.agent("sounds good", token)
        self.assertTrue(ambiguous["needs_clarification"])
        placed = self.agent("yes, place the order", token)
        self.assertEqual(placed["order"]["status"], "PLACED")

    def test_agent_is_honest_about_no_veg_biryani_in_bengaluru(self):
        result = self.agent("i want a veg biryani under 300 in Bengaluru")
        self.assertNotIn("preview", result)
        self.assertTrue(result.get("alternatives"))
        self.assertIn("couldn't find veg biryani in bengaluru", result["reply"].casefold())
        self.assertNotIn("biryani-style", result["reply"].casefold())
        self.assertTrue(result["dishes"])
        self.assertTrue(all(dish["price"] <= 300 and dish["available"] and dish["veg_type"] == "veg" for dish in result["dishes"]))
        self.assertTrue(all("rice" in dish["name"].casefold() for dish in result["dishes"]))
        self.assertEqual(main.get_cart(main.resolve_user(self.token)["id"]), {})

    def test_agent_greetings_and_thanks_are_warm_not_one_sided(self):
        hello = self.agent("hello")
        self.assertIn("lovely to see you", hello["reply"].casefold())
        self.assertIn("craving", hello["reply"].casefold())
        self.assertNotIn("\ufffd", hello["reply"])
        thanks = self.agent("thanks so much")
        self.assertIn("welcome", thanks["reply"].casefold())
        self.assertIn("anything else", thanks["reply"].casefold())

    def test_agent_handles_hinglish_dish_order_and_confirmation(self):
        first = self.agent("mujhe mysore masala dosa mangwana hai")
        self.assertIn("preview", first)
        self.assertIn("bilkul", first["reply"].casefold())
        self.assertEqual(first["cart"]["items"][0]["name"], "Mysore Masala Dosa (Regular)")

        second = self.agent("haan, order kar do")
        self.assertIn("order", second["reply"].casefold())
        self.assertIn("order", second)

    def test_agent_handles_hinglish_suggestion_and_vague_request(self):
        suggestion = self.agent("kya khana chahiye")
        self.assertTrue(suggestion.get("needs_clarification"))
        self.assertIn("haan ji", suggestion["reply"].casefold())

        vague = self.agent("kuch tasty chahiye")
        self.assertTrue(vague.get("needs_clarification"))
        self.assertIn("kuch", vague["reply"].casefold())

    def test_agent_multiturn_quantity_swap_and_confirmation(self):
        first = self.agent("order paneer butter masala")
        self.assertIn("preview", first)
        old_dish = first["preview"]["items"][0]
        doubled = self.agent("make it two")
        self.assertEqual(doubled["cart"]["items"][0]["quantity"], 2)
        self.assertIn("preview", doubled)
        swapped = self.agent("swap the paneer for something less spicy")
        self.assertIn("Swapped", swapped["reply"])
        self.assertIn("preview", swapped)
        new_dish = swapped["preview"]["items"][0]
        self.assertIn("Paneer", new_dish["name"])
        self.assertLess(main.DISH_BY_ID[new_dish["dish_id"]]["spice_level"],
                        main.DISH_BY_ID[old_dish["dish_id"]]["spice_level"])
        self.assertEqual(new_dish["quantity"], 2)
        placed = self.agent("yes, place the order")
        self.assertEqual(placed["order"]["status"], "PLACED")
        self.assertEqual(main.get_cart(main.resolve_user(self.token)["id"]), {})

    def test_agent_adds_second_item_and_refuses_unknown_dish_cleanly(self):
        first = self.agent("order mysore masala dosa")
        self.assertIn("preview", first)
        second = self.agent("also add idli sambar")
        self.assertIn("preview", second)
        names = {item["name"] for item in second["cart"]["items"]}
        self.assertTrue(any("Mysore Masala Dosa" in name for name in names))
        self.assertTrue(any("Idli Sambar" in name for name in names))

        token = self.mint("veg")
        unknown = self.agent("I want pizza", token)
        self.assertTrue(unknown.get("refused"))
        self.assertEqual(unknown.get("dishes"), [])
        self.assertIn("pizza", unknown["reply"].casefold())
        self.assertEqual(main.get_cart(main.resolve_user(token)["id"]), {})

        self.assertIn("preview", self.agent("order mysore masala dosa", token))
        mismatch = self.agent("swap the paneer for something less spicy", token)
        self.assertTrue(mismatch.get("needs_clarification"))
        self.assertIn("paneer", mismatch["reply"].casefold())

    def test_origin_guard_and_prompt_injection_is_data(self):
        forbidden = self.client.post("/mcp", headers={**self.headers, "Origin": "https://attacker.invalid"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(forbidden.status_code, 403)
        for restaurant in main.RESTAURANTS:
            self.assertNotIn("\u200b", main.sanitized_restaurant(restaurant)["description"])

    def test_split_deploy_origin_allowlist_and_cross_site_cookie(self):
        with patch.dict(os.environ, {"TWIGGY_CORS_ORIGINS": " https://twiggy.vercel.app/ , https://api.trycloudflare.com,, "}, clear=False):
            self.assertEqual(
                main.env_origins("TWIGGY_CORS_ORIGINS", main.DEFAULT_CORS_ORIGINS),
                ["https://twiggy.vercel.app", "https://api.trycloudflare.com"],
            )
        with patch.dict(os.environ, {"TWIGGY_MCP_ALLOWED_ORIGINS": "https://twiggy.vercel.app, https://api.trycloudflare.com/"}, clear=False):
            allowed = self.client.post("/mcp", headers={**self.headers, "Origin": "https://twiggy.vercel.app", "Accept": "application/json, text/event-stream"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertEqual(allowed.status_code, 200, allowed.text)
            forbidden = self.client.post("/mcp", headers={**self.headers, "Origin": "https://attacker.invalid"}, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertEqual(forbidden.status_code, 403)
        signup = self.client.post("/api/auth/signup", headers={"x-forwarded-proto": "https, http"}, json={
            "email": "split-deploy@example.com", "password": "Password123", "city": "Bengaluru",
            "address": "City centre, Bengaluru", "diet": "veg", "allergens": [], "budget": 500,
        })
        self.assertEqual(signup.status_code, 200, signup.text)
        cookie = signup.headers["set-cookie"].lower()
        self.assertIn("secure", cookie)
        self.assertIn("samesite=none", cookie)
        self.assertIn("httponly", cookie)


if __name__ == "__main__":
    unittest.main()
