"""VielfaltMenü: show the school lunch you ordered in Home Assistant."""

from __future__ import annotations

from datetime import date

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import VielfaltMenueApi, VielfaltMenueAuthError, VielfaltMenueError
from .const import CONF_CUSTOMER_NUMBER, DOMAIN
from .coordinator import VielfaltMenueConfigEntry, VielfaltMenueCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.CALENDAR, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_SKIP_DAY = "skip_day"
SERVICE_UNSKIP_DAY = "unskip_day"
ATTR_DATES = "dates"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"

SKIP_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DATES): vol.All(cv.ensure_list, [cv.date]),
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
    }
)


def _coordinators(hass: HomeAssistant, call: ServiceCall) -> list[VielfaltMenueCoordinator]:
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED and (entry_id is None or e.entry_id == entry_id)
    ]
    if not entries:
        raise ServiceValidationError("Keine geladene VielfaltMenü-Integration gefunden")
    return [e.runtime_data for e in entries]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the skip services once."""

    async def _handle(call: ServiceCall) -> None:
        days: list[date] = call.data[ATTR_DATES]
        skip = call.service == SERVICE_SKIP_DAY
        for coordinator in _coordinators(hass, call):
            await coordinator.async_set_skipped(days, skip)

    hass.services.async_register(DOMAIN, SERVICE_SKIP_DAY, _handle, schema=SKIP_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_UNSKIP_DAY, _handle, schema=SKIP_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VielfaltMenueConfigEntry) -> bool:
    """Set up VielfaltMenü from a config entry."""
    api = VielfaltMenueApi(
        async_create_clientsession(hass),
        entry.data[CONF_CUSTOMER_NUMBER],
        entry.data[CONF_PASSWORD],
    )
    try:
        await api.login()
    except VielfaltMenueAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except VielfaltMenueError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = VielfaltMenueCoordinator(hass, entry, api)
    await coordinator.async_load_skipped()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: VielfaltMenueConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VielfaltMenueConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
