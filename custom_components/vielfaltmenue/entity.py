"""Base entity for VielfaltMenü."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VielfaltMenueCoordinator


class VielfaltMenueEntity(CoordinatorEntity[VielfaltMenueCoordinator]):
    """Common device info."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: VielfaltMenueCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_translation_key = key
        api = coordinator.api
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name=f"VielfaltMenü {api.display_name or entry.title}",
            manufacturer="VielfaltMenü",
            model=api.institution,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://bestellung.vielfaltmenue.com/",
        )
