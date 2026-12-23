"""Config flow for the Nextcloud Talk client integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_PULL_INTERVAL,
    CONF_ROOMS,
    DEFAULT_PULL_INTERVAL,
    DOMAIN,
    MAX_PULL_INTERVAL,
)
from .nextcloudtalkclient import (
    NextcloudTalkAuthError,
    NextcloudTalkClient,
    NextcloudTalkConnectionError,
    NextcloudTalkError,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): cv.url,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class NextcloudTalkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI configuration."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            client = NextcloudTalkClient(
                async_get_clientsession(self.hass),
                user_input[CONF_URL],
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            try:
                await client.async_init()
            except NextcloudTalkAuthError:
                errors["base"] = "invalid_auth"
            except NextcloudTalkConnectionError:
                errors["base"] = "cannot_connect"
            except NextcloudTalkError:
                _LOGGER.exception("Unexpected error while validating Nextcloud Talk")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(
                    f"{user_input[CONF_URL]}|{user_input[CONF_USERNAME]}".lower()
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Nextcloud Talk ({user_input[CONF_USERNAME]})",
                    data=user_input,
                )
        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NextcloudTalkOptionsFlow()


class NextcloudTalkOptionsFlow(OptionsFlow):
    """Options: rooms to listen and poll interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ROOMS, default=list(options.get(CONF_ROOMS, []))
                ): cv.ensure_list,
                vol.Optional(
                    CONF_PULL_INTERVAL,
                    default=int(
                        options.get(CONF_PULL_INTERVAL, DEFAULT_PULL_INTERVAL) or 0
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_PULL_INTERVAL)),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
