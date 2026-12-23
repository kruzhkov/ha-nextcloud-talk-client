"""DataUpdateCoordinator for the Nextcloud Talk client integration."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_PULL_INTERVAL,
    CONF_ROOMS,
    DEFAULT_PULL_INTERVAL,
    DOMAIN,
    EVENT_NCTALK_COMMAND,
)
from .nextcloudtalkclient import NextcloudTalkClient, NextcloudTalkError

_LOGGER = logging.getLogger(__name__)


class NextcloudTalkCoordinator(DataUpdateCoordinator[None]):
    """Polls Talk conversations and fires events for incoming messages."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.rooms: list[str] = list(entry.options.get(CONF_ROOMS, []))
        pull_interval = int(
            entry.options.get(CONF_PULL_INTERVAL, DEFAULT_PULL_INTERVAL) or 0
        )
        self.listening = pull_interval > 0 and bool(self.rooms)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} ({entry.title})",
            update_interval=timedelta(seconds=pull_interval) if self.listening else None,
        )
        self.client = NextcloudTalkClient(
            async_get_clientsession(hass),
            entry.data[CONF_URL],
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
        )
        self.client.handler = self._async_handle_message

    async def async_setup(self) -> None:
        await self.client.async_init()
        for room in self.rooms:
            await self.client.async_join_room(room)

    async def _async_update_data(self) -> None:
        try:
            await self.client.async_get_rooms_info()
            for room_name in self.rooms:
                room = self.client.find_room(room_name)
                if room is None or not room.token or room.unread_messages <= 0:
                    continue
                for message in await self.client.async_receive_message(room_name):
                    accepted = await self._async_handle_message(
                        room_name,
                        message.get("actorId", ""),
                        message.get("actorDisplayName", ""),
                        message.get("message", ""),
                    )
                    if accepted:
                        await self.client.async_mark_read_message(
                            room_name, message.get("id", 0)
                        )
        except NextcloudTalkError as err:
            raise UpdateFailed(str(err)) from err

    async def _async_handle_message(
        self, room: str, sender: str, sender_name: str, message: str
    ) -> bool:
        self.hass.bus.async_fire(
            EVENT_NCTALK_COMMAND,
            {
                "message": message,
                "sender": sender,
                "sender_name": sender_name,
                "room": room,
            },
        )
        return True

    async def async_send(
        self,
        targets: list[str],
        message: str,
        attachments: dict[str, str] | None = None,
    ) -> None:
        """Send a message (and optional attachments) to Talk conversations."""
        uploaded: list[str] = []
        try:
            for file_name, file_path in (attachments or {}).items():
                status = await self.client.async_upload_file(file_name, file_path)
                if status in (200, 201, 202, 204):
                    uploaded.append(file_name)
                else:
                    raise HomeAssistantError(
                        f"Cannot upload attachment {file_name} (HTTP {status})"
                    )
            for target in targets:
                if await self.client.async_ensure_room(target) is None:
                    raise HomeAssistantError(
                        f"Unknown conversation {target}: cannot resolve or create it"
                    )
                for file_name in uploaded:
                    status = await self.client.async_send_file(target, file_name)
                    if status not in (200, 201, 202, 204):
                        raise HomeAssistantError(
                            f"Cannot share attachment {file_name} in {target} (HTTP {status})"
                        )
                status = await self.client.async_send_message(target, message)
                if status != 201:
                    raise HomeAssistantError(
                        f"Cannot send message to {target} (HTTP {status})"
                    )
        except NextcloudTalkError as err:
            raise HomeAssistantError(str(err)) from err
