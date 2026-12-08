"""Binary sensor: something unsaved in the VielfaltMenü cart."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VielfaltMenueConfigEntry, VielfaltMenueCoordinator
from .entity import VielfaltMenueEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VielfaltMenueConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([CartOpenSensor(entry.runtime_data)])


class CartOpenSensor(VielfaltMenueEntity, BinarySensorEntity):
    """On while orders or cancellations wait in the cart and are not confirmed."""

    _attr_icon = "mdi:cart-arrow-right"

    def __init__(self, coordinator: VielfaltMenueCoordinator) -> None:
        super().__init__(coordinator, "cart_open")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.cart_items())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        items = self.coordinator.cart_items()
        return {
            "items": [
                {
                    "date": i.day.isoformat(),
                    "name": i.name,
                    "menu_line": i.group,
                    "action": "abbestellen" if i.ordered else "bestellen",
                }
                for i in items
            ],
            "dates": sorted({i.day.isoformat() for i in items}),
        }
