"""Calendar with the ordered meals."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import DayPlan
from .coordinator import VielfaltMenueConfigEntry, VielfaltMenueCoordinator
from .entity import VielfaltMenueEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VielfaltMenueConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([VielfaltMenueCalendar(entry.runtime_data)])


def _event_for(plan: DayPlan, skipped: bool) -> CalendarEvent | None:
    meals = plan.ordered_meals
    if not meals:
        if skipped and plan.offered_meals:
            return CalendarEvent(
                start=plan.day,
                end=plan.day + timedelta(days=1),
                summary="Kein Essen (bewusst nicht bestellt)",
                description="Angebot: " + " / ".join(m.name for m in plan.offered_meals),
                uid=f"vielfaltmenue-{plan.day.isoformat()}",
            )
        return None
    lines = [f"{m.group}: {m.name}" for m in meals]
    extras = plan.ordered_extras
    if extras:
        lines.append(
            "Dazu: "
            + ", ".join(
                f"{e.quantity_ordered}× {e.name}" if e.quantity_ordered > 1 else e.name
                for e in extras
            )
        )
    return CalendarEvent(
        start=plan.day,
        end=plan.day + timedelta(days=1),
        summary=" + ".join(m.name for m in meals),
        description="\n".join(lines),
        uid=f"vielfaltmenue-{plan.day.isoformat()}",
    )


class VielfaltMenueCalendar(VielfaltMenueEntity, CalendarEntity):
    """All-day events for every day with an ordered meal."""

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "meals")

    def _events(self) -> list[CalendarEvent]:
        events = (
            _event_for(p, self.coordinator.is_skipped(p.day))
            for p in (self.coordinator.data or {}).values()
        )
        return [e for e in events if e is not None]

    @property
    def event(self) -> CalendarEvent | None:
        today = dt_util.now().date()
        for ev in self._events():
            if ev.end > today:
                return ev
        return None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        start: date = dt_util.as_local(start_date).date()
        end: date = dt_util.as_local(end_date).date()
        return [ev for ev in self._events() if ev.start <= end and ev.end > start]
