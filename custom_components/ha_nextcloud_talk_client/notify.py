"""Notify platform for the Nextcloud Talk client integration."""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.components.notify import NotifyEntity
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_DATA,
    ATTR_MESSAGE,
    ATTR_TARGET,
    DOMAIN,
    SERVICE_SEND_MESSAGE,
)
from .coordinator import NextcloudTalkCoordinator

_LOGGER = logging.getLogger(__name__)

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_TARGET): vol.All(cv.ensure_list, [cv.string]),
        vol.Required(ATTR_MESSAGE): cv.string,
        vol.Optional(ATTR_DATA, default={}): {cv.string: cv.string},
    }
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the notify entity and the attachment-capable service."""
    coordinator: NextcloudTalkCoordinator = entry.runtime_data
    async_add_entities([NextcloudTalkNotifyEntity(coordinator)])

    async def _async_send_message_service(call: ServiceCall) -> None:
        await coordinator.async_send(
            list(call.data[ATTR_TARGET]),
            call.data[ATTR_MESSAGE],
            call.data.get(ATTR_DATA) or None,
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_MESSAGE,
        _async_send_message_service,
        schema=SERVICE_SCHEMA,
    )
    entry.async_on_unload(
        lambda: hass.services.async_remove(DOMAIN, SERVICE_SEND_MESSAGE)
    )


class NextcloudTalkNotifyEntity(NotifyEntity):
    """Notify entity backed by Nextcloud Talk."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:chat-outline"

    def __init__(self, coordinator: NextcloudTalkCoordinator) -> None:
        self._coordinator = coordinator
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_notify"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name=coordinator.config_entry.title,
            manufacturer="Nextcloud",
            model="Talk",
            configuration_url=coordinator.config_entry.data[CONF_URL],
        )

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        targets = self._coordinator.rooms
        if not targets:
            _LOGGER.error(
                "No conversations configured; set them in the integration options"
            )
            return
        await self._coordinator.async_send(targets, message)
