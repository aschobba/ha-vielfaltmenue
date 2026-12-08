"""Data coordinator for VielfaltMenü."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    DayPlan,
    HistoryRow,
    VielfaltMenueApi,
    VielfaltMenueAuthError,
    VielfaltMenueError,
)
from .const import (
    CONF_MEAL_DONE,
    CONF_ORDER_DEADLINE,
    CONF_WEEKS_AHEAD,
    DEFAULT_MEAL_DONE,
    DEFAULT_ORDER_DEADLINE,
    DEFAULT_WEEKS_AHEAD,
    DOMAIN,
    FULL_REFRESH_INTERVAL,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type VielfaltMenueConfigEntry = ConfigEntry[VielfaltMenueCoordinator]


class VielfaltMenueCoordinator(DataUpdateCoordinator[dict[date, DayPlan]]):
    """Fetch the current week plus the following weeks."""

    config_entry: VielfaltMenueConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: VielfaltMenueConfigEntry,
        api: VielfaltMenueApi,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.api = api
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.skipped")
        self.skipped: set[date] = set()
        self.history: list[HistoryRow] = []
        self.history_since: date | None = None
        self._last_full: datetime | None = None

    # --- days deliberately left without an order -------------------------

    async def async_load_skipped(self) -> None:
        stored = await self._store.async_load() or {}
        self.skipped = set()
        for raw in stored.get("days", []):
            try:
                self.skipped.add(date.fromisoformat(raw))
            except ValueError:
                continue

    async def _async_save_skipped(self) -> None:
        # Forget skips that are more than a week old.
        cutoff = dt_util.now().date() - timedelta(days=7)
        self.skipped = {d for d in self.skipped if d >= cutoff}
        await self._store.async_save({"days": sorted(d.isoformat() for d in self.skipped)})

    async def async_set_skipped(self, days: list[date], skip: bool) -> None:
        if skip:
            self.skipped.update(days)
        else:
            self.skipped.difference_update(days)
        await self._async_save_skipped()
        self.async_update_listeners()

    def is_skipped(self, day: date) -> bool:
        return day in self.skipped

    @property
    def weeks_ahead(self) -> int:
        return int(self.config_entry.options.get(CONF_WEEKS_AHEAD, DEFAULT_WEEKS_AHEAD))

    @staticmethod
    def _parse_time(raw: object, fallback: time) -> time:
        try:
            hh, mm = str(raw).split(":")[:2]
            return time(int(hh), int(mm))
        except ValueError:
            return fallback

    @property
    def deadline_time(self) -> time:
        return self._parse_time(
            self.config_entry.options.get(CONF_ORDER_DEADLINE, DEFAULT_ORDER_DEADLINE),
            time(11, 0),
        )

    @property
    def meal_done_time(self) -> time:
        return self._parse_time(
            self.config_entry.options.get(CONF_MEAL_DONE, DEFAULT_MEAL_DONE), time(12, 30)
        )

    def next_meal_start(self) -> date:
        """First day 'Next meal' looks at: today until lunch is over, then tomorrow."""
        now = dt_util.now()
        if now.time() >= self.meal_done_time:
            return now.date() + timedelta(days=1)
        return now.date()

    def order_deadline(self, day: date) -> datetime:
        """Last moment to place a new order for `day`: previous Mon-Fri at deadline_time."""
        prev = day - timedelta(days=1)
        while prev.weekday() >= 5:
            prev -= timedelta(days=1)
        return datetime.combine(prev, self.deadline_time, tzinfo=dt_util.get_default_time_zone())

    def can_still_order(self, plan: DayPlan) -> bool:
        """Site still shows the day as open and our deadline has not passed."""
        return plan.orderable and dt_util.now() < self.order_deadline(plan.day)

    def is_unordered(self, plan: DayPlan) -> bool:
        """Meals on offer, none ordered, and not deliberately skipped."""
        return bool(plan.offered_meals) and not plan.ordered_meals and not self.is_skipped(plan.day)

    def needs_order(self, plan: DayPlan) -> bool:
        return self.is_unordered(plan) and self.can_still_order(plan)

    def range_total(self, days: list[date]) -> float | None:
        """Sum of ordered meals and extras on the given days."""
        data = self.data or {}
        if not any(d in data for d in days):
            return None
        total = 0.0
        for d in days:
            plan = data.get(d)
            if plan is None:
                continue
            for item in plan.offered:
                if item.ordered:
                    total += (item.price_value or 0.0) * max(item.quantity_ordered, 1)
        return round(total, 2)

    def week_total(self, monday: date) -> float | None:
        return self.range_total([monday + timedelta(days=i) for i in range(7)])

    def range_stats(self, days: list[date]) -> dict:
        """Counts for statistics: meals, menu lines, food types, milk."""
        data = self.data or {}
        labels = {"V": "vegetarisch", "F": "fisch", "G": "gefluegel", "S": "schwein", "R": "rind", "L": "lamm"}
        meals = 0
        by_line: dict[str, int] = {}
        by_type: dict[str, int] = {v: 0 for v in labels.values()}
        milk: dict[str, int] = {}
        dishes: list[str] = []
        for d in days:
            plan = data.get(d)
            if plan is None:
                continue
            for m in plan.ordered_meals:
                meals += 1
                by_line[m.group] = by_line.get(m.group, 0) + 1
                dishes.append(m.name)
                for tag in m.tags:
                    if tag in labels:
                        by_type[labels[tag]] += 1
            for e in plan.ordered_extras:
                milk[e.group] = milk.get(e.group, 0) + max(e.quantity_ordered, 1)
        return {
            "meals": meals,
            "menu_lines": by_line,
            "food_types": by_type,
            "milk": milk,
            "milk_total": sum(milk.values()),
            "dishes": dishes,
        }

    def cart_items(self) -> list:
        today = dt_util.now().date()
        return [
            i
            for d, plan in (self.data or {}).items()
            if d >= today
            for i in plan.offered
            if i.in_cart
        ]

    async def _async_update_data(self) -> dict[date, DayPlan]:
        """Every 15 min: current + upcoming weeks (cart, orders).

        Once an hour additionally the past weeks back to the previous month
        (monthly totals) and the order history.
        """
        today = dt_util.now().date()
        monday = today - timedelta(days=today.weekday())
        last = monday + timedelta(weeks=self.weeks_ahead)
        now_ts = dt_util.utcnow()
        full = (
            not self.data
            or self._last_full is None
            or now_ts - self._last_full >= FULL_REFRESH_INTERVAL
        )
        if full:
            # Start at the week holding the 1st of the previous month (for monthly totals).
            first_prev = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            start = first_prev - timedelta(days=first_prev.weekday())
        else:
            start = monday
        weeks: list[date] = []
        cur = start
        while cur <= last:
            weeks.append(cur)
            cur += timedelta(weeks=1)

        fetched: dict[date, DayPlan] = {}
        try:
            for week_monday in weeks:
                year, week, _ = week_monday.isocalendar()
                for item in await self.api.get_week(year, week):
                    fetched.setdefault(item.day, DayPlan(item.day)).offered.append(item)
        except VielfaltMenueAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except VielfaltMenueError as err:
            raise UpdateFailed(str(err)) from err

        if full:
            days = fetched
        else:
            # Keep the older weeks from the last full refresh, replace the rest.
            days = {d: p for d, p in (self.data or {}).items() if d < monday}
            days.update(fetched)

        if full:
            # Order history (last 12 months). Optional: a failure keeps the old data.
            since = today - timedelta(days=365)
            try:
                self.history = await self.api.get_order_history(since, last + timedelta(days=6))
                self.history_since = since
            except VielfaltMenueError as err:
                _LOGGER.warning("Order history not available: %s", err)
            self._last_full = now_ts

        return dict(sorted(days.items()))

    def ranking(self, main_meals: bool, limit: int = 10) -> list[dict]:
        """Dishes by how often they were ordered (cancellations netted per day)."""
        per_day: dict[tuple[date, str, str], int] = {}
        for row in self.history:
            if row.is_main_meal != main_meals:
                continue
            key = (row.day, row.group if not main_meals else "", row.dish if main_meals else row.group or row.dish)
            per_day[key] = per_day.get(key, 0) + row.quantity
        counts: dict[str, dict] = {}
        for (day, _grp, name), qty in per_day.items():
            if qty <= 0:
                continue
            entry = counts.setdefault(name, {"name": name, "count": 0, "last": day})
            entry["count"] += qty if not main_meals else 1
            entry["last"] = max(entry["last"], day)
        ranked = sorted(counts.values(), key=lambda e: (-e["count"], -e["last"].toordinal(), e["name"]))
        return [
            {"rank": i + 1, "name": e["name"], "count": e["count"], "last_ordered": e["last"].isoformat()}
            for i, e in enumerate(ranked[:limit])
        ]
