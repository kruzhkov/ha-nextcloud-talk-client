"""Config flow for the Nextcloud Talk client integration."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector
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
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.URL)
        ),
        vol.Required(CONF_USERNAME): selector.TextSelector(),
        vol.Required(CONF_PASSWORD): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
    }
)


def _normalize_url(value: str) -> str | None:
    """Validate and normalize the Nextcloud base URL."""
    url = (value or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return url


class NextcloudTalkConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the UI configuration."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = _normalize_url(user_input.get(CONF_URL, ""))
            if url is None:
                errors[CONF_URL] = "invalid_url"
            else:
                data = {**user_input, CONF_URL: url}
                try:
                    client = NextcloudTalkClient(
                        async_get_clientsession(self.hass),
                        data[CONF_URL],
                        data[CONF_USERNAME],
                        data[CONF_PASSWORD],
                    )
                    await client.async_init()
                except NextcloudTalkAuthError:
                    errors["base"] = "invalid_auth"
                except NextcloudTalkConnectionError:
                    errors["base"] = "cannot_connect"
                except Exception:  # noqa: BLE001
                    _LOGGER.exception(
                        "Unexpected error while validating Nextcloud Talk"
                    )
                    errors["base"] = "unknown"
                else:
                    await self.async_set_unique_id(
                        f"{data[CONF_URL]}|{data[CONF_USERNAME]}".lower()
                    )
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"Nextcloud Talk ({data[CONF_USERNAME]})",
                        data=data,
                    )
        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NextcloudTalkOptionsFlow()


class NextcloudTalkOptionsFlow(OptionsFlow):
    """Options: conversations to listen to and poll interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            rooms = user_input.get(CONF_ROOMS) or []
            if isinstance(rooms, str):
                rooms = [rooms]
            data = {
                CONF_ROOMS: [str(room) for room in rooms if str(room).strip()],
                CONF_PULL_INTERVAL: int(
                    user_input.get(CONF_PULL_INTERVAL, DEFAULT_PULL_INTERVAL) or 0
                ),
            }
            return self.async_create_entry(data=data)

        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_ROOMS, default=list(options.get(CONF_ROOMS, []))
                ): selector.TextSelector(
                    selector.TextSelectorConfig(multiple=True)
                ),
                vol.Optional(
                    CONF_PULL_INTERVAL,
                    default=int(
                        options.get(CONF_PULL_INTERVAL, DEFAULT_PULL_INTERVAL) or 0
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=MAX_PULL_INTERVAL,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="s",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
