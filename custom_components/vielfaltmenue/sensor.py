"""Sensors: today's / tomorrow's / next meal and days still to order."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .api import DayPlan
from .coordinator import VielfaltMenueConfigEntry, VielfaltMenueCoordinator
from .entity import VielfaltMenueEntity

NOT_ORDERED = "Nichts bestellt"
SKIPPED = "Bewusst nicht bestellt"
NO_MEAL = "Kein Essen"
NO_MILK = "Keine"

# Deadlines and "today" move with the clock, not only with new data.
CLOCK_REFRESH = timedelta(minutes=5)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VielfaltMenueConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            DayMealSensor(coordinator, "meal_today", 0),
            DayMealSensor(coordinator, "meal_tomorrow", 1),
            NextMealSensor(coordinator),
            OpenDaysSensor(coordinator),
            NextUnorderedDaySensor(coordinator),
            MilkSensor(coordinator, "milk_today", 0),
            MilkSensor(coordinator, "milk_tomorrow", 1),
            WeekCostSensor(coordinator, "cost_this_week", 0),
            WeekCostSensor(coordinator, "cost_next_week", 1),
            MonthCostSensor(coordinator, "cost_this_month", 0),
            MonthCostSensor(coordinator, "cost_last_month", -1),
            TopDishesSensor(coordinator),
        ]
    )


class _ClockSensor(VielfaltMenueEntity, SensorEntity):
    """Re-evaluates its state every few minutes."""

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_interval(self.hass, self._tick, CLOCK_REFRESH)
        )

    @callback
    def _tick(self, _now: datetime) -> None:
        self.async_write_ha_state()

    def _state_for(self, plan: DayPlan | None) -> str:
        if plan is None or not plan.offered_meals:
            return NO_MEAL
        meals = plan.ordered_meals
        if not meals:
            return SKIPPED if self.coordinator.is_skipped(plan.day) else NOT_ORDERED
        return " + ".join(m.name for m in meals)[:255]

    def _attrs_for(self, plan: DayPlan | None, day: date) -> dict[str, Any]:
        attrs: dict[str, Any] = {"date": day.isoformat()}
        if plan is None:
            return attrs
        meals = plan.ordered_meals
        attrs["menu_line"] = ", ".join(m.group for m in meals) or None
        attrs["meals"] = [m.as_dict() for m in meals]
        attrs["extras"] = [e.as_dict() for e in plan.ordered_extras]
        attrs["offered"] = [m.as_dict() for m in plan.offered_meals]
        attrs["order_deadline"] = self.coordinator.order_deadline(day).isoformat()
        attrs["order_open"] = self.coordinator.can_still_order(plan)
        attrs["cancel_open"] = plan.orderable
        attrs["skipped"] = self.coordinator.is_skipped(day)
        return attrs


class DayMealSensor(_ClockSensor):
    """Meal for today (offset 0) or tomorrow (offset 1)."""

    _attr_icon = "mdi:silverware-fork-knife"

    def __init__(self, coordinator: VielfaltMenueCoordinator, key: str, offset: int) -> None:
        super().__init__(coordinator, key)
        self._offset = offset

    @property
    def _day(self) -> date:
        return dt_util.now().date() + timedelta(days=self._offset)

    @property
    def native_value(self) -> str:
        return self._state_for((self.coordinator.data or {}).get(self._day))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        day = self._day
        return self._attrs_for((self.coordinator.data or {}).get(day), day)


class NextMealSensor(_ClockSensor):
    """Next ordered meal from today on."""

    _attr_icon = "mdi:food"

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "meal_next")

    def _next(self) -> DayPlan | None:
        start = self.coordinator.next_meal_start()
        for day, plan in (self.coordinator.data or {}).items():
            if day >= start and plan.ordered_meals:
                return plan
        return None

    @property
    def native_value(self) -> str | None:
        plan = self._next()
        return self._state_for(plan) if plan else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        plan = self._next()
        return self._attrs_for(plan, plan.day) if plan else {}


class OpenDaysSensor(_ClockSensor):
    """Days with meals on offer whose order deadline has not passed, but nothing ordered."""

    _attr_icon = "mdi:cart-remove"
    _attr_native_unit_of_measurement = "Tage"

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "days_not_ordered")

    def _open_days(self) -> list[date]:
        today = dt_util.now().date()
        return [
            day
            for day, plan in (self.coordinator.data or {}).items()
            if day >= today and self.coordinator.needs_order(plan)
        ]

    @property
    def native_value(self) -> int:
        return len(self._open_days())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        days = self._open_days()
        nxt = days[0] if days else None
        return {
            "dates": [d.isoformat() for d in days],
            "next_date": nxt.isoformat() if nxt else None,
            "next_deadline": self.coordinator.order_deadline(nxt).isoformat() if nxt else None,
            "deadlines": {
                d.isoformat(): self.coordinator.order_deadline(d).isoformat() for d in days
            },
            "skipped": sorted(
                d.isoformat()
                for d in self.coordinator.skipped
                if d >= dt_util.now().date()
            ),
        }


class NextUnorderedDaySensor(_ClockSensor):
    """Date of the next day with meals on offer but nothing ordered (skips excluded)."""

    _attr_icon = "mdi:calendar-alert"
    _attr_device_class = SensorDeviceClass.DATE

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "next_unordered_day")

    def _next(self) -> DayPlan | None:
        today = dt_util.now().date()
        for day, plan in (self.coordinator.data or {}).items():
            if day >= today and self.coordinator.is_unordered(plan):
                return plan
        return None

    @property
    def native_value(self) -> date | None:
        plan = self._next()
        return plan.day if plan else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        plan = self._next()
        if plan is None:
            return {}
        days_left = (plan.day - dt_util.now().date()).days
        return {
            "order_open": self.coordinator.can_still_order(plan),
            "order_deadline": self.coordinator.order_deadline(plan.day).isoformat(),
            "days_until": days_left,
            "offered": [m.as_dict() for m in plan.offered_meals],
        }


class MilkSensor(_ClockSensor):
    """Ordered drinks / extras (milk) for today or tomorrow."""

    _attr_icon = "mdi:cup"

    def __init__(self, coordinator: VielfaltMenueCoordinator, key: str, offset: int) -> None:
        super().__init__(coordinator, key)
        self._offset = offset

    def _plan(self) -> tuple[date, DayPlan | None]:
        day = dt_util.now().date() + timedelta(days=self._offset)
        return day, (self.coordinator.data or {}).get(day)

    @property
    def native_value(self) -> str:
        _, plan = self._plan()
        extras = plan.ordered_extras if plan else []
        if not extras:
            return NO_MILK
        return ", ".join(
            f"{e.quantity_ordered}× {e.group}" if e.quantity_ordered > 1 else e.group
            for e in extras
        )[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        day, plan = self._plan()
        attrs: dict[str, Any] = {"date": day.isoformat()}
        if plan is not None:
            attrs["ordered"] = [e.as_dict() for e in plan.ordered_extras]
            attrs["available"] = sorted(
                {i.group for i in plan.offered if not i.is_main_meal}
            )
            attrs["order_open"] = self.coordinator.can_still_order(plan)
        return attrs


class WeekCostSensor(_ClockSensor):
    """Total of ordered meals and extras in this / next week."""

    _attr_icon = "mdi:cash"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: VielfaltMenueCoordinator, key: str, offset: int) -> None:
        super().__init__(coordinator, key)
        self._offset = offset

    def _monday(self) -> date:
        today = dt_util.now().date()
        return today - timedelta(days=today.weekday()) + timedelta(weeks=self._offset)

    @property
    def native_value(self) -> float | None:
        return self.coordinator.week_total(self._monday())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        monday = self._monday()
        data = self.coordinator.data or {}
        meals = extras = 0
        for i in range(7):
            plan = data.get(monday + timedelta(days=i))
            if plan:
                meals += len(plan.ordered_meals)
                extras += sum(max(e.quantity_ordered, 1) for e in plan.ordered_extras)
        return {
            "week_start": monday.isoformat(),
            "meals": meals,
            "milk_and_extras": extras,
        }


def _month_days(today: date, offset: int) -> list[date]:
    first = today.replace(day=1)
    if offset < 0:
        first = (first - timedelta(days=1)).replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return [first + timedelta(days=i) for i in range((nxt - first).days)]


class MonthCostSensor(_ClockSensor):
    """Ordered total for a calendar month (what the monthly invoice should show)."""

    _attr_icon = "mdi:receipt-text"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: VielfaltMenueCoordinator, key: str, offset: int) -> None:
        super().__init__(coordinator, key)
        self._offset = offset

    def _days(self) -> list[date]:
        return _month_days(dt_util.now().date(), self._offset)

    @property
    def native_value(self) -> float | None:
        return self.coordinator.range_total(self._days())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        days = self._days()
        stats = self.coordinator.range_stats(days)
        stats.pop("dishes", None)
        return {"month": days[0].strftime("%Y-%m"), **stats}


class TopDishesSensor(VielfaltMenueEntity, SensorEntity):
    """Most ordered dishes from the order history; state = number one."""

    _attr_icon = "mdi:trophy"

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "top_dishes")

    @property
    def native_value(self) -> str | None:
        top = self.coordinator.ranking(main_meals=True, limit=1)
        return top[0]["name"][:255] if top else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        top = self.coordinator.ranking(main_meals=True, limit=10)
        all_meals = self.coordinator.ranking(main_meals=True, limit=10_000)
        return {
            "top10": top,
            "top10_text": [f"{e['rank']}. {e['name']} ({e['count']}×)" for e in top],
            "distinct_dishes": len(all_meals),
            "meals_total": sum(e["count"] for e in all_meals),
            "drinks": self.coordinator.ranking(main_meals=False, limit=10),
            "since": self.coordinator.history_since.isoformat()
            if self.coordinator.history_since
            else None,
        }
