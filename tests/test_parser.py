"""Parser tests without Home Assistant (only aiohttp is needed)."""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"

# Load the integration's api.py as part of a stand-in package, so its
# relative imports work without importing Home Assistant.
_pkg = types.ModuleType("vm")
_pkg.__path__ = [str(ROOT / "custom_components" / "vielfaltmenue")]
sys.modules["vm"] = _pkg

from vm import api  # noqa: E402


class WeekplanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.items = api.parse_weekplan((FIXTURES / "weekplan.html").read_text(encoding="utf-8"))

    def test_groups_and_names(self) -> None:
        self.assertEqual(self.items[0].group, "A Menü")
        self.assertEqual(
            self.items[0].name, "Testgericht Eins mit Beilage & Soße (V)"
        )

    def test_ordered_and_orderable(self) -> None:
        by_name = {i.name: i for i in self.items}
        self.assertFalse(by_name["Testgericht Eins mit Beilage & Soße (V)"].orderable)
        spirelli = next(i for i in self.items if i.name.startswith("Testgericht Zwei"))
        self.assertTrue(spirelli.ordered)
        self.assertTrue(spirelli.orderable)
        self.assertEqual(spirelli.price_value, 3.62)

    def test_extras_and_tags(self) -> None:
        milk = next(i for i in self.items if i.group == "Testmilch")
        self.assertFalse(milk.is_main_meal)
        self.assertTrue(milk.ordered)
        self.assertEqual(milk.tags, {"V"})

    def test_day_plan(self) -> None:
        plan = api.DayPlan(date(2026, 12, 10))
        plan.offered = [i for i in self.items if i.day == date(2026, 12, 10)]
        self.assertEqual([m.name for m in plan.ordered_meals], ["Testgericht Fünf"])
        self.assertEqual([e.group for e in plan.ordered_extras], ["Testmilch"])

    def test_cart(self) -> None:
        self.assertFalse(any(i.in_cart for i in self.items))
        html = (FIXTURES / "weekplan.html").read_text(encoding="utf-8").replace(
            'data-date="11.12.2026" data-name="Testgericht &quot;Sechs',
            'data-quantity-in-shopping-cart="1" data-date="11.12.2026" data-name="Testgericht &quot;Sechs',
        )
        self.assertTrue(any(i.in_cart for i in api.parse_weekplan(html)))


class OrderHistoryTest(unittest.TestCase):
    def test_rows(self) -> None:
        rows = api.parse_order_history((FIXTURES / "orderhistory.html").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].group, "B Menü")
        self.assertEqual(rows[0].dish, "Testgericht Sieben (G)")
        self.assertEqual(rows[1].quantity, -1)
        self.assertFalse(rows[1].is_main_meal)

    def test_js_date_string(self) -> None:
        self.assertEqual(api._js_date_string(date(2026, 12, 8)), "Tue Dec 08 2026")


class ReauthTest(unittest.TestCase):
    """Server errors after a fresh login must not look like wrong credentials."""

    def _api(self, login_ok: bool, fetch_fails: str):
        class Fake(api.VielfaltMenueApi):
            calls = 0

            async def login(self):
                if not login_ok:
                    raise api.VielfaltMenueAuthError("Login rejected (401)")
                self._token = "new"

            async def _get_week_html(self, year, week):
                Fake.calls += 1
                if fetch_fails == "always" or (fetch_fails == "first" and Fake.calls == 1):
                    raise api.VielfaltMenueAuthError("403")
                return "<main></main>"

        fake = Fake(None, "1", "x")
        fake._token = "old"
        return fake

    def test_expired_token_relogin(self) -> None:
        asyncio.run(self._api(True, "first").get_week(2026, 51))

    def test_server_error_is_not_auth(self) -> None:
        with self.assertRaises(api.VielfaltMenueError) as ctx:
            asyncio.run(self._api(True, "always").get_week(2026, 51))
        self.assertNotIsInstance(ctx.exception, api.VielfaltMenueAuthError)

    def test_wrong_password_is_auth(self) -> None:
        with self.assertRaises(api.VielfaltMenueAuthError):
            asyncio.run(self._api(False, "always").get_week(2026, 51))


class LoginAnswerTest(unittest.TestCase):
    """Only HTTP 401/403/422 means wrong credentials; odd answers are temporary."""

    def _login(self, status: int, body: str):
        class Resp:
            def __init__(self):
                self.status = status

            async def text(self):
                return body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

        class Session:
            def post(self, *a, **k):
                return Resp()

        client = api.VielfaltMenueApi(Session(), "1", "x")
        asyncio.run(client.login())
        return client

    def test_ok(self) -> None:
        c = self._login(200, '{"token": "abc", "iframe": "f", "adresse": {"Name1": "B", "Name2": "A"}}')
        self.assertEqual(c.frame, "f")
        self.assertEqual(c.display_name, "A B")

    def test_wrong_password(self) -> None:
        with self.assertRaises(api.VielfaltMenueAuthError):
            self._login(401, '"login fehlgeschlagen"')

    def test_html_is_temporary(self) -> None:
        with self.assertRaises(api.VielfaltMenueError) as ctx:
            self._login(200, "<html>Wartungsarbeiten</html>")
        self.assertNotIsInstance(ctx.exception, api.VielfaltMenueAuthError)

    def test_no_token_is_temporary(self) -> None:
        with self.assertRaises(api.VielfaltMenueError) as ctx:
            self._login(200, "{}")
        self.assertNotIsInstance(ctx.exception, api.VielfaltMenueAuthError)

    def test_server_error_is_temporary(self) -> None:
        with self.assertRaises(api.VielfaltMenueError) as ctx:
            self._login(503, "")
        self.assertNotIsInstance(ctx.exception, api.VielfaltMenueAuthError)


if __name__ == "__main__":
    unittest.main()
