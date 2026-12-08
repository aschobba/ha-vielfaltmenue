"""Config flow for VielfaltMenü."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
    TimeSelector,
)

from .api import VielfaltMenueApi, VielfaltMenueAuthError, VielfaltMenueError
from .const import (
    CONF_CUSTOMER_NUMBER,
    CONF_MEAL_DONE,
    CONF_ORDER_DEADLINE,
    DEFAULT_MEAL_DONE,
    DEFAULT_ORDER_DEADLINE,
    CONF_WEEKS_AHEAD,
    DEFAULT_WEEKS_AHEAD,
    DOMAIN,
    MAX_WEEKS_AHEAD,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class VielfaltMenueConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    async def _try_login(self, customer_number: str, password: str) -> tuple[dict, VielfaltMenueApi | None]:
        api = VielfaltMenueApi(async_create_clientsession(self.hass), customer_number, password)
        try:
            await api.login()
        except VielfaltMenueAuthError:
            return {"base": "invalid_auth"}, None
        except VielfaltMenueError:
            return {"base": "cannot_connect"}, None
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error during login")
            return {"base": "unknown"}, None
        return {}, api

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            customer_number = user_input[CONF_CUSTOMER_NUMBER].strip()
            errors, api = await self._try_login(customer_number, user_input[CONF_PASSWORD])
            if not errors and api is not None:
                await self.async_set_unique_id(customer_number)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=api.display_name or customer_number,
                    data={
                        CONF_CUSTOMER_NUMBER: customer_number,
                        CONF_PASSWORD: user_input[CONF_PASSWORD],
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CUSTOMER_NUMBER): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors, _ = await self._try_login(
                entry.data[CONF_CUSTOMER_NUMBER], user_input[CONF_PASSWORD]
            )
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"customer_number": entry.data[CONF_CUSTOMER_NUMBER]},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VielfaltMenueOptionsFlow()


class VielfaltMenueOptionsFlow(OptionsFlow):
    """How many weeks ahead to load."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    CONF_WEEKS_AHEAD: int(user_input[CONF_WEEKS_AHEAD]),
                    CONF_ORDER_DEADLINE: str(user_input[CONF_ORDER_DEADLINE])[:5],
                    CONF_MEAL_DONE: str(user_input[CONF_MEAL_DONE])[:5],
                }
            )
        opts = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_WEEKS_AHEAD,
                        default=opts.get(CONF_WEEKS_AHEAD, DEFAULT_WEEKS_AHEAD),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=0, max=MAX_WEEKS_AHEAD, step=1, mode=NumberSelectorMode.BOX
                        )
                    ),
                    vol.Required(
                        CONF_ORDER_DEADLINE,
                        default=opts.get(CONF_ORDER_DEADLINE, DEFAULT_ORDER_DEADLINE),
                    ): TimeSelector(),
                    vol.Required(
                        CONF_MEAL_DONE,
                        default=opts.get(CONF_MEAL_DONE, DEFAULT_MEAL_DONE),
                    ): TimeSelector(),
                }
            ),
        )
