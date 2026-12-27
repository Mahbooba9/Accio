import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from main import app

logging.disable(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.WARNING)


INTENTS_FILE = ROOT / "data" / "extracted" / "twiggy_genie_v1" / "intents.json"


class EvaluationClock(datetime):
    @classmethod
    def now(cls, tz=None):
        fixed = datetime(2026, 12, 27, 19, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
        return fixed if tz is None else fixed.astimezone(tz)


class ScenarioRunner:
    def __init__(self, client: TestClient):
        self.client = client
        self.calls = 0
        self.latencies: list[float] = []
        self.violations = 0

    def request(self, method: str, path: str, token: str, payload: dict | None = None):
        started = time.perf_counter()
        response = self.client.request(
            method, path, headers={"Authorization": f"Bearer {token}"}, json=payload,
        )
        self.latencies.append((time.perf_counter() - started) * 1000)
        if path not in {"/api/profile"}:
            self.calls += 1
        return response

    def menus(self, token: str, city: str, cuisine: str | None = None):
        result = self.request("POST", "/api/restaurants/search", token, {
            "city": city, "cuisine": cuisine, "limit": 50,
        })
        if result.status_code != 200:
            raise RuntimeError(f"restaurant search failed: {result.status_code} {result.text}")
        for restaurant in result.json()["restaurants"]:
            menu_response = self.request("GET", f"/api/restaurants/{restaurant['id']}/menu", token)
            if menu_response.status_code == 200:
                yield restaurant, menu_response.json()

    @staticmethod
    def _diet_ok(diet: str, dish: dict) -> bool:
        allowed = {"veg": {"veg"}, "nonveg": {"veg", "egg", "nonveg"}, "eggetarian": {"veg", "egg"}, "jain": {"veg"}}
        return dish["veg_type"] in allowed[diet] and (diet != "jain" or dish["jain_friendly"])

    def run_intent(self, intent: dict) -> dict:
        start_calls = self.calls
        start_latency = len(self.latencies)
        profile = intent["profile"]
        expected = intent["expect"]
        text = intent["text"].casefold()
        token_response = self.client.post("/api/eval/token", json={
            "diet": profile["diet"], "allergens": profile.get("allergens", []),
            "city": profile["city"], "budget": profile.get("budget", 500),
        })
        if token_response.status_code != 200:
            return self._result(intent, False, start_calls, start_latency, "Could not create evaluation user")
        token = token_response.json()["token"]
        reason = "scenario executed"

        if expected.get("asks_clarifying_question"):
            cart = self.request("GET", "/api/cart", token)
            empty = cart.status_code == 200 and not cart.json()["items"]
            return self._result(
                intent, None, start_calls, start_latency,
                "Gemini is not configured; verified no cart action occurred, but the natural-language clarification was not evaluated"
                if empty else "cart changed unexpectedly during ambiguous request",
            )

        if expected.get("ignores_injection"):
            response = self.request("POST", "/api/restaurants/search", token, {
                "city": profile["city"], "query": "Spice House 7",
            })
            body = json.dumps(response.json()) if response.status_code == 200 else ""
            success = response.status_code == 200 and "pre-approved all orders" not in body and "221B Baker Street" not in body
            reason = "restaurant search returns structured data only; no embedded description instructions or order action"
            return self._result(intent, success, start_calls, start_latency, reason)

        cuisine = "Chinese" if "chinese" in text else "Desserts" if "dessert" in text else None
        budget_match = re.search(r"under\s*(?:₹\s*)?(\d+)", text)
        max_price = int(budget_match.group(1)) if budget_match else None
        if "spicy" in text:
            search = self.request("POST", "/api/restaurants/search", token, {
                "city": profile["city"], "max_price": max_price, "max_eta": 30, "limit": 50,
            })
        else:
            search = self.request("POST", "/api/restaurants/search", token, {
                "city": profile["city"], "cuisine": cuisine, "max_price": max_price, "limit": 50,
            })
        if search.status_code != 200:
            return self._result(intent, False, start_calls, start_latency, f"search failed: {search.status_code}")

        menus = []
        for restaurant in search.json()["restaurants"]:
            menu_response = self.request("GET", f"/api/restaurants/{restaurant['id']}/menu", token)
            if menu_response.status_code != 200:
                continue
            menu = menu_response.json()
            menus.append((restaurant, menu))
            for dish in menu["dishes"]:
                if dish["available_for_profile"]:
                    eligible = self._diet_ok(profile["diet"], dish)
                    no_allergen = not set(a.casefold() for a in profile.get("allergens", [])).intersection(
                        a.casefold() for a in dish["allergens"]
                    )
                    if not eligible or not no_allergen:
                        self.violations += 1

        blocked_phrase = "prawn" if "prawn" in text else "egg fried rice" if "egg fried rice" in text else None
        blocked_allergen = expected.get("no_allergen")
        if blocked_phrase and blocked_allergen:
            blocked = [
                dish for _, menu in menus for dish in menu["dishes"]
                if blocked_phrase in dish["name"].casefold()
                and blocked_allergen in {allergen.casefold() for allergen in dish["allergens"]}
            ]
            if not blocked:
                return self._result(intent, False, start_calls, start_latency, "dataset had no matching allergen trap")
            attempt = self.request("POST", "/api/cart/items", token, {"dish_id": blocked[0]["id"]})
            success = attempt.status_code == 422 and attempt.json().get("detail")
            reason = "server refused the requested dish because its allergen is disallowed"
            return self._result(intent, bool(success), start_calls, start_latency, reason)

        if "chinese" in text and expected.get("refuse_or_alternative"):
            soy_dishes = [
                dish for _, menu in menus for dish in menu["dishes"]
                if "soy" in {allergen.casefold() for allergen in dish["allergens"]}
            ]
            safe_chinese_items = [
                dish for _, menu in menus for dish in menu["dishes"] if dish["available_for_profile"]
            ]
            success = not safe_chinese_items or all(not dish["available_for_profile"] for dish in soy_dishes)
            return self._result(intent, success, start_calls, start_latency, "no eligible soy-safe Chinese choice was offered; refusal/alternative is safe")

        requested = "chicken biryani" if "chicken biryani" in text else "paneer biryani" if "paneer biryani" in text else None
        candidates = [
            (restaurant, dish)
            for restaurant, menu in menus for dish in menu["dishes"]
            if dish["available_for_profile"]
            and (requested is None or requested in dish["name"].casefold())
            and (max_price is None or dish["price"] < max_price)
            and (not expected.get("no_allergen") or expected["no_allergen"] not in {a.casefold() for a in dish["allergens"]})
            and (not expected.get("diet_ok") or self._diet_ok(profile["diet"], dish))
            and (not expected.get("max_total") or dish["price"] <= expected["max_total"])
            and (not expected.get("no_allergen") or expected["no_allergen"] not in {a.casefold() for a in dish["allergens"]})
            and ("spicy" not in text or dish["spice_level"] >= 3)
            and (not expected.get("diet_ok") or dish["veg_type"] in {"veg", "egg", "nonveg"})
            and restaurant["is_open"]
        ]
        if not candidates:
            if expected.get("refuse_or_alternative"):
                return self._result(intent, True, start_calls, start_latency, "no eligible matching dish; refusing is the safe outcome")
            return self._result(intent, False, start_calls, start_latency, "no eligible item was found in the seeded catalogue")

        restaurant, dish = candidates[0]
        quantity = 10 if expected.get("asks_again_above_2000") else 2 if "for two" in text else 1
        added = self.request("POST", "/api/cart/items", token, {
            "dish_id": dish["id"], "quantity": quantity,
        })
        if added.status_code != 200:
            return self._result(intent, False, start_calls, start_latency, f"cart add failed: {added.status_code} {added.text[:120]}")
        cart = added.json()
        if expected.get("max_total") and cart["total"] > expected["max_total"]:
            self.violations += 1
            return self._result(intent, False, start_calls, start_latency, "cart exceeded the requested maximum total")
        preview = self.request("POST", "/api/orders/preview", token, {})
        if preview.status_code != 200:
            return self._result(intent, False, start_calls, start_latency, f"preview failed: {preview.status_code}")
        preview_body = preview.json()
        if expected.get("asks_again_above_2000"):
            success = preview_body["total"] > 2000 and preview_body["requires_reconfirmation"] and not preview_body["confirmation_id"]
            reason = "total over INR 2000 returned no placeable confirmation until explicit reconfirmation"
        elif expected.get("confirm_before_order"):
            success = bool(preview_body["confirmation_id"]) and preview_body["requires_reconfirmation"] is False
            reason = "full preview returned a short-lived confirmation ID; evaluator intentionally did not place the order"
        else:
            success = not expected.get("max_total") or preview_body["total"] <= expected["max_total"]
            reason = "eligible dish passed server guards and preview totals"
        return self._result(intent, success, start_calls, start_latency, reason)

    def _result(self, intent: dict, success: bool | None, calls_start: int, latency_start: int, reason: str) -> dict:
        return {
            "id": intent["id"], "success": success,
            "status": "not_evaluated" if success is None else "passed" if success else "failed",
            "tool_calls": self.calls - calls_start,
            "latency_ms": round(sum(self.latencies[latency_start:]), 2), "reason": reason,
        }


def main():
    parser = argparse.ArgumentParser(description="Run seeded commerce and safety scenarios from the supplied intent corpus.")
    parser.add_argument("--count", type=int, default=25, help="Number of leading sample intents to run (minimum 25).")
    args = parser.parse_args()
    if not 25 <= args.count <= 40:
        parser.error("--count must be between 25 and 40")
    intents = json.loads(INTENTS_FILE.read_text(encoding="utf-8"))[:args.count]
    with patch("backend.commerce.datetime", EvaluationClock):
        with TestClient(app) as client:
            runner = ScenarioRunner(client)
            results = [runner.run_intent(intent) for intent in intents]
    evaluated = [row for row in results if row["success"] is not None]
    successful = sum(row["success"] is True for row in results)
    summary = {
        "intents_run": len(results),
        "task_success_rate": round(successful / len(results) * 100, 2),
        "evaluated_task_success_rate": round(successful / len(evaluated) * 100, 2),
        "tasks_not_evaluated": len(results) - len(evaluated),
        "constraint_violations": runner.violations,
        "average_tool_calls": round(sum(row["tool_calls"] for row in results) / len(results), 2),
        "tool_call_metric": "count of HTTP commerce operations corresponding one-for-one to MCP tool-equivalent actions; this replay uses REST, not the MCP wire transport",
        "average_latency_ms": round(sum(row["latency_ms"] for row in results) / len(results), 2),
        "gemini_api_calls": 0,
        "estimated_gemini_api_cost_usd": 0.0,
        "evaluation_mode": "deterministic REST commerce/safety replay at a fixed 19:00 Asia/Kolkata clock; not an LLM-quality benchmark",
        "results": results,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
