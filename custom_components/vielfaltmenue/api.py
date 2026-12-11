"""Small client for the VielfaltMenü ordering site (read-only).

There is no official API. This mirrors what the ordering web page does:

1. POST the customer number and password to /frontend/login and get a token.
2. GET <ibs>/<frame>/Mealplan/Weekplan?year=..&week=.. with that token.
   The answer is HTML; every dish carries data-* attributes with date,
   name, price and order status.

Nothing here places or changes orders.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from html.parser import HTMLParser
import json
import logging

import aiohttp

from .const import DEFAULT_FRAME, IBS_BASE_URL, LOGIN_URL

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)


class VielfaltMenueError(Exception):
    """Generic error talking to VielfaltMenü."""


class VielfaltMenueAuthError(VielfaltMenueError):
    """Login rejected or token no longer valid."""


@dataclass(slots=True)
class MealItem:
    """One dish (or extra such as milk) offered on one day."""

    day: date
    group: str
    name: str
    price: str | None
    quantity_ordered: int
    quantity_in_cart: int
    order_status: str | None
    orderable: bool
    cart_raw: str = ""

    @property
    def in_cart(self) -> bool:
        """Something for this dish sits in the cart (order or cancellation) unsaved."""
        return self.cart_raw.strip() != ""

    @property
    def tags(self) -> set[str]:
        """Food markers from the trailing '(V)', '(S, R)', ... in the name."""
        import re

        found: set[str] = set()
        for grp in re.findall(r"\(([A-Z ,]+)\)", self.name):
            found.update(t.strip() for t in grp.split(",") if t.strip())
        return found

    @property
    def ordered(self) -> bool:
        return self.quantity_ordered > 0 or self.order_status == "2"

    @property
    def price_value(self) -> float | None:
        if not self.price:
            return None
        raw = self.price.replace("€", "").replace("\xa0", "").strip().replace(".", "").replace(",", ".")
        try:
            return float(raw)
        except ValueError:
            return None

    @property
    def is_main_meal(self) -> bool:
        group = self.group.casefold()
        return "menü" in group or "menu" in group

    def as_dict(self) -> dict:
        return {
            "date": self.day.isoformat(),
            "menu_line": self.group,
            "name": self.name,
            "price": self.price,
            "quantity": self.quantity_ordered,
        }


@dataclass(slots=True)
class DayPlan:
    """Everything known about one day."""

    day: date
    offered: list[MealItem] = field(default_factory=list)

    @property
    def ordered_meals(self) -> list[MealItem]:
        return [i for i in self.offered if i.ordered and i.is_main_meal]

    @property
    def ordered_extras(self) -> list[MealItem]:
        return [i for i in self.offered if i.ordered and not i.is_main_meal]

    @property
    def offered_meals(self) -> list[MealItem]:
        return [i for i in self.offered if i.is_main_meal]

    @property
    def orderable(self) -> bool:
        """True while the order deadline for this day has not passed."""
        return any(i.orderable for i in self.offered_meals)


def _to_int(value: str | None) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


class _WeekplanParser(HTMLParser):
    """Collect dishes from the Weekplan HTML."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[MealItem] = []
        self._group = ""
        self._in_group_name = False
        self._group_buf: list[str] = []
        self._node_disabled = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        classes = a.get("class", "").split()

        if tag == "div":
            if "menu-group-node-name" in classes:
                self._in_group_name = True
                self._group_buf = []
            elif "order-menu-node-disabled" in classes:
                self._node_disabled = True
            elif "order-menu-node" in classes:
                self._node_disabled = False
            return

        if "data-date" in a and "data-name" in a:
            try:
                day = datetime.strptime(a["data-date"].strip(), "%d.%m.%Y").date()
            except ValueError:
                _LOGGER.debug("Unparsable date %s", a["data-date"])
                return
            self.items.append(
                MealItem(
                    day=day,
                    group=self._group,
                    name=" ".join(a["data-name"].split()),
                    price=(a.get("data-price") or None),
                    quantity_ordered=_to_int(a.get("data-quantity-ordered")),
                    quantity_in_cart=_to_int(a.get("data-quantity-in-shopping-cart")),
                    order_status=a.get("data-order-status"),
                    cart_raw=a.get("data-quantity-in-shopping-cart") or "",
                    orderable=not self._node_disabled
                    and "readonly" not in a
                    and "disabled" not in a,
                )
            )

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._in_group_name:
            self._group = " ".join("".join(self._group_buf).split())
            self._in_group_name = False

    def handle_data(self, data: str) -> None:
        if self._in_group_name:
            self._group_buf.append(data)


@dataclass(slots=True)
class HistoryRow:
    """One line of the order history (quantity -1 = cancellation)."""

    ordered_on: date | None
    day: date
    quantity: int
    group: str
    name: str

    @property
    def is_main_meal(self) -> bool:
        group = self.group.casefold()
        return "menü" in group or "menu" in group

    @property
    def dish(self) -> str:
        """Main dish without the dessert after ' | '."""
        return self.name.split(" | ")[0].strip()


class _HistoryParser(HTMLParser):
    """Rows of <tbody id="order-history-body">."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._in_body = False
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tbody" and dict(attrs).get("id") == "order-history-body":
            self._in_body = True
        elif self._in_body and tag == "tr":
            self._row = []
        elif self._in_body and tag == "td" and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "tbody":
            self._in_body = False
        elif tag == "td" and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _parse_de_date(raw: str) -> date | None:
    try:
        return datetime.strptime(raw.strip(), "%d.%m.%Y").date()
    except ValueError:
        return None


def parse_order_history(html: str) -> list[HistoryRow]:
    parser = _HistoryParser()
    parser.feed(html)
    parser.close()
    out: list[HistoryRow] = []
    for cells in parser.rows:
        if len(cells) < 4:
            continue
        day = _parse_de_date(cells[1])
        if day is None:
            continue
        text = cells[3]
        group, sep, name = text.partition(" -")
        if not sep:
            group, name = "", text
        out.append(
            HistoryRow(
                ordered_on=_parse_de_date(cells[0]),
                day=day,
                quantity=_to_int(cells[2].replace("+", "")) if cells[2].strip().lstrip("-").isdigit() else 0,
                group=group.strip(),
                name=" ".join(name.split()),
            )
        )
    return out


_EN_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_EN_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _js_date_string(d: date) -> str:
    """Same format as JavaScript's Date.toDateString(), e.g. 'Tue Dec 08 2026'."""
    return f"{_EN_DAYS[d.weekday()]} {_EN_MONTHS[d.month - 1]} {d.day:02d} {d.year}"


def parse_weekplan(html: str) -> list[MealItem]:
    """Parse the Weekplan HTML into dishes."""
    parser = _WeekplanParser()
    parser.feed(html)
    parser.close()
    return parser.items


class VielfaltMenueApi:
    """Read-only access to one VielfaltMenü customer account."""

    def __init__(
        self, session: aiohttp.ClientSession, customer_number: str, password: str
    ) -> None:
        self._session = session
        self._customer_number = customer_number
        self._password = password
        self._token: str | None = None
        self.frame = DEFAULT_FRAME
        self.display_name: str | None = None
        self.institution: str | None = None

    async def login(self) -> None:
        """Log in and remember the token."""
        try:
            async with self._session.post(
                LOGIN_URL,
                data={"username": self._customer_number, "password": self._password},
                headers={"Accept": "application/json", "Accept-Language": "de"},
                timeout=TIMEOUT,
            ) as resp:
                # Wrong customer number or password: HTTP 401 with "login fehlgeschlagen".
                # Only this counts as an authentication problem; everything else
                # (maintenance page, HTML instead of JSON, 5xx) is temporary.
                if resp.status in (401, 403, 422):
                    raise VielfaltMenueAuthError(f"Login rejected ({resp.status})")
                if resp.status != 200:
                    raise VielfaltMenueError(f"Login failed with HTTP {resp.status}")
                body = await resp.text()
        except aiohttp.ClientError as err:
            raise VielfaltMenueError(f"Connection error: {err}") from err

        try:
            data = json.loads(body)
        except ValueError as err:
            _LOGGER.debug("Unexpected login answer: %s", body[:200])
            raise VielfaltMenueError(
                "Login answered without JSON (server busy or under maintenance?)"
            ) from err
        if not isinstance(data, dict) or not data.get("token"):
            _LOGGER.debug("Unexpected login answer: %s", str(data)[:200])
            raise VielfaltMenueError("Login answered without a token")

        self._token = str(data["token"])
        self.frame = str(data.get("iframe") or DEFAULT_FRAME)
        adresse = data.get("adresse") or {}
        einrichtung = data.get("einrichtung") or {}
        name = " ".join(
            p for p in (adresse.get("Name2"), adresse.get("Name1")) if p
        ).strip()
        self.display_name = name or None
        self.institution = (einrichtung.get("Name1") or None)

    async def _get_week_html(self, year: int, week: int) -> str:
        url = f"{IBS_BASE_URL}/{self.frame}/Mealplan/Weekplan"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Auth": self._token or "",
            "X-Requested-With": "XMLHttpRequest",
            "Accept-Language": "de",
        }
        try:
            async with self._session.get(
                url,
                params={"year": year, "week": week},
                headers=headers,
                timeout=TIMEOUT,
            ) as resp:
                # The web page treats 403 and 500 as "session expired".
                if resp.status in (401, 403, 500):
                    raise VielfaltMenueAuthError(f"Token rejected ({resp.status})")
                if resp.status != 200:
                    raise VielfaltMenueError(f"Weekplan failed with HTTP {resp.status}")
                return await resp.text()
        except aiohttp.ClientError as err:
            raise VielfaltMenueError(f"Connection error: {err}") from err

    async def get_order_history(self, start: date, end: date) -> list[HistoryRow]:
        """Order history between two delivery dates (read-only)."""
        if self._token is None:
            await self.login()
        url = f"{IBS_BASE_URL}/{self.frame}/Account/Orderhistory"
        params = {"from": _js_date_string(start), "to": _js_date_string(end), "search": ""}

        async def _fetch() -> str:
            headers = {
                "Authorization": f"Bearer {self._token}",
                "Auth": self._token or "",
                "X-Requested-With": "XMLHttpRequest",
                "Accept-Language": "de",
            }
            try:
                async with self._session.get(
                    url, params=params, headers=headers, timeout=TIMEOUT
                ) as resp:
                    if resp.status in (401, 403, 500):
                        raise VielfaltMenueAuthError(f"Token rejected ({resp.status})")
                    if resp.status != 200:
                        raise VielfaltMenueError(f"Order history failed with HTTP {resp.status}")
                    return await resp.text()
            except aiohttp.ClientError as err:
                raise VielfaltMenueError(f"Connection error: {err}") from err

        try:
            html = await _fetch()
        except VielfaltMenueAuthError:
            await self.login()
            html = await self._retry_after_login(_fetch)
        return parse_order_history(html)

    async def get_week(self, year: int, week: int) -> list[MealItem]:
        """Return the dishes of one ISO week, logging in again if needed."""
        if self._token is None:
            await self.login()
        try:
            html = await self._get_week_html(year, week)
        except VielfaltMenueAuthError:
            await self.login()
            html = await self._retry_after_login(lambda: self._get_week_html(year, week))
        return parse_weekplan(html)

    @staticmethod
    async def _retry_after_login(fetch) -> str:
        """Second try with a fresh token.

        Login just worked, so a rejection now is a server problem (e.g. HTTP 500
        during maintenance), not wrong credentials: report it as a temporary
        error instead of asking the user to log in again.
        """
        try:
            return await fetch()
        except VielfaltMenueAuthError as err:
            raise VielfaltMenueError(f"Server rejected request after fresh login: {err}") from err
