"""Async client for the Nextcloud Talk (spreed) API."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

import aiohttp

_LOGGER = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=30)


class NextcloudTalkError(Exception):
    """Base error for the Nextcloud Talk client."""


class NextcloudTalkAuthError(NextcloudTalkError):
    """Invalid credentials."""


class NextcloudTalkConnectionError(NextcloudTalkError):
    """Cannot connect to Nextcloud."""


@dataclass
class Room:
    """Runtime state of a Talk conversation."""

    token: str = ""
    last_read_message: int = 0
    unread_messages: int = 0
    listen: bool = False


class NextcloudTalkClient:
    """Minimal asynchronous Nextcloud Talk client."""

    api_version = "v4"
    poll_interval = 5

    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str,
        username: str,
        password: str,
    ) -> None:
        self._session = session
        self.base_url = base_url.rstrip("/")
        self.url = f"{self.base_url}/ocs/v2.php/apps/spreed/api"
        self._auth = aiohttp.BasicAuth(username, password)
        self._headers = {"OCS-APIRequest": "true", "Accept": "application/json"}
        self.rooms: dict[str, Room] = {}
        self.attachments_folder = ""
        self.attachments_allowed = False
        self.webdav_root = ""
        self.handler: Callable[[str, str, str, str], Awaitable[bool]] | None = None

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> tuple[int, Any]:
        merged = {**self._headers, **(headers or {})}
        try:
            async with self._session.request(
                method, url, auth=self._auth, headers=merged, timeout=TIMEOUT, **kwargs
            ) as resp:
                status = resp.status
                if status in (401, 403):
                    raise NextcloudTalkAuthError(f"Authentication failed (HTTP {status})")
                if status == 304:
                    return status, None
                if "json" in resp.headers.get("Content-Type", ""):
                    return status, await resp.json(content_type=None)
                return status, await resp.text()
        except aiohttp.ClientError as err:
            raise NextcloudTalkConnectionError(str(err)) from err
        except TimeoutError as err:
            raise NextcloudTalkConnectionError("Timeout while talking to Nextcloud") from err

    async def async_init(self) -> None:
        """Fetch capabilities and detect the API version."""
        status, caps = await self._request(
            "GET", f"{self.base_url}/ocs/v1.php/cloud/capabilities"
        )
        if status != 200 or not isinstance(caps, dict):
            raise NextcloudTalkConnectionError(
                f"Unexpected capabilities response (HTTP {status})"
            )
        try:
            spreed = caps["ocs"]["data"]["capabilities"]["spreed"]
            core = caps["ocs"]["data"]["capabilities"]["core"]
            self.attachments_folder = spreed["config"]["attachments"]["folder"]
            self.attachments_allowed = spreed["config"]["attachments"]["allowed"]
            self.webdav_root = core["webdav-root"]
            features = spreed.get("features", [])
        except (KeyError, TypeError) as err:
            raise NextcloudTalkConnectionError(
                "Nextcloud Talk (spreed) is not available on this server"
            ) from err
        self.api_version = "v4" if "conversation-v4" in features else "v1"

    def find_room(self, room_name: str) -> Room | None:
        """Find a conversation by configured name or by token."""
        room = self.rooms.get(room_name)
        if room is not None:
            return room
        lowered = room_name.lower()
        for name, candidate in self.rooms.items():
            if name.lower() == lowered:
                return candidate
        for candidate in self.rooms.values():
            if candidate.token and candidate.token == room_name:
                return candidate
        return None

    async def async_join_room(self, room_name: str) -> None:
        room = self.find_room(room_name)
        if room is None:
            room = self.rooms[room_name] = Room()
        room.listen = True
        if not room.token:
            await self.async_get_rooms_info()

    async def async_ensure_room(self, room_name: str) -> Room | None:
        """Resolve a conversation by name/token, creating it on demand."""
        room = self.find_room(room_name)
        if room is not None and room.token:
            return self.rooms.setdefault(room_name, room)
        await self.async_get_rooms_info(create_missing=False)
        room = self.find_room(room_name)
        if room is not None and room.token:
            return self.rooms.setdefault(room_name, room)
        room_info = await self._async_create_room(room_name)
        if room_info is None:
            return None
        token = room_info.get("token", "")
        if not token:
            return None
        if room is None:
            room = next((r for r in self.rooms.values() if r.token == token), None)
        if room is None:
            room = self.rooms.setdefault(room_name, Room())
        room.token = token
        room.last_read_message = room_info.get(
            "lastReadMessage", room.last_read_message
        )
        room.unread_messages = room_info.get("unreadMessages", room.unread_messages)
        self.rooms.setdefault(room_name, room)
        return room

    async def async_get_rooms_info(self, create_missing: bool = True) -> None:
        status, room_json = await self._request(
            "GET", f"{self.url}/{self.api_version}/room"
        )
        if status != 200 or not isinstance(room_json, dict):
            _LOGGER.warning("Cannot fetch conversations (HTTP %s)", status)
            return
        server_rooms = room_json.get("ocs", {}).get("data") or []
        by_name: dict[str, dict[str, Any]] = {}
        by_token: dict[str, dict[str, Any]] = {}
        for room_info in server_rooms:
            if not isinstance(room_info, dict):
                continue
            token = room_info.get("token") or ""
            name = room_info.get("name") or room_info.get("displayName") or token
            if name:
                by_name.setdefault(name.lower(), room_info)
            if token:
                by_token[token] = room_info
                if name not in self.rooms:
                    self.rooms[name] = Room(token=token)
        for name, client_room in list(self.rooms.items()):
            server_room = by_name.get(name.lower())
            if server_room is None and client_room.token:
                server_room = by_token.get(client_room.token)
            if server_room is None:
                if not create_missing or client_room.token:
                    continue
                server_room = await self._async_create_room(name)
                if server_room is None:
                    continue
            client_room.token = server_room.get("token", client_room.token)
            client_room.last_read_message = server_room.get("lastReadMessage", 0)
            client_room.unread_messages = server_room.get("unreadMessages", 0)

    async def _async_create_room(self, room_name: str) -> dict[str, Any] | None:
        status, resp_json = await self._request(
            "POST",
            f"{self.url}/{self.api_version}/room",
            data={"roomType": "1", "invite": room_name, "roomName": room_name},
        )
        if status not in (200, 201) or not isinstance(resp_json, dict):
            _LOGGER.error("Cannot create conversation %s (HTTP %s)", room_name, status)
            return None
        data = resp_json.get("ocs", {}).get("data")
        candidates = data if isinstance(data, list) else [data]
        rooms = [
            room_info
            for room_info in candidates
            if isinstance(room_info, dict) and room_info.get("token")
        ]
        if not rooms:
            return None
        lowered = room_name.lower()
        for room_info in rooms:
            name = room_info.get("name") or room_info.get("displayName") or ""
            if name.lower() == lowered:
                return room_info
        return rooms[0]

    async def async_send_message(self, room_name: str, message: str = "") -> int:
        room = await self.async_ensure_room(room_name)
        if room is None or not room.token:
            _LOGGER.error("Unknown conversation %s", room_name)
            return 0
        status, _ = await self._request(
            "POST", f"{self.url}/v1/chat/{room.token}", data={"message": message}
        )
        if status != 201:
            _LOGGER.error("Cannot send message to %s (HTTP %s)", room_name, status)
        return status

    async def async_upload_file(self, file_name: str, file_path: str) -> int:
        try:
            content = await asyncio.to_thread(Path(file_path).read_bytes)
        except OSError as err:
            _LOGGER.error("Cannot read attachment %s: %s", file_path, err)
            return 0
        url = f"{self.base_url}/{self.webdav_root}{self.attachments_folder}/{file_name}"
        status, _ = await self._request("PUT", url, data=content)
        if status not in (200, 201, 202, 204):
            _LOGGER.error("Upload of %s failed (HTTP %s)", file_name, status)
        return status

    async def async_send_file(self, room_name: str, file_name: str) -> int:
        room = await self.async_ensure_room(room_name)
        if room is None or not room.token:
            _LOGGER.error("Unknown conversation %s", room_name)
            return 0
        share_url = f"{self.base_url}/ocs/v2.php/apps/files_sharing/api/v1/shares"
        data = {
            "shareType": "10",
            "shareWith": room.token,
            "path": f"{self.attachments_folder}/{file_name}",
            "referenceId": "",
            "talkMetaData": {"messageType": "comment"},
        }
        status, _ = await self._request("POST", share_url, data=data)
        if status != 200:
            _LOGGER.error(
                "Sharing %s in %s failed (HTTP %s)", file_name, room_name, status
            )
        return status

    async def async_mark_read_message(self, room_name: str, message_id: int) -> int:
        room = self.find_room(room_name)
        if room is None or not room.token:
            return 0
        status, _ = await self._request(
            "POST",
            f"{self.url}/v1/chat/{room.token}/read",
            data={"lastReadMessage": str(message_id)},
        )
        return status

    async def async_clear_chat(self, room_token: str) -> int:
        status, _ = await self._request("DELETE", f"{self.url}/v1/chat/{room_token}")
        return status

    async def async_receive_message(self, room_name: str) -> list[dict[str, Any]]:
        room = self.find_room(room_name)
        if room is None or not room.token:
            return []
        status, payload = await self._request(
            "GET",
            f"{self.url}/v1/chat/{room.token}",
            headers={"X-Chat-Last-Given": str(room.last_read_message)},
            params={
                "lookIntoFuture": "1",
                "setReadMarker": "0",
                "limit": str(room.unread_messages),
                "lastKnownMessageId": str(room.last_read_message),
            },
        )
        if status == 304:
            return []
        if status != 200 or not isinstance(payload, dict):
            _LOGGER.warning(
                "Cannot fetch messages for %s (HTTP %s)", room_name, status
            )
            return []
        messages = payload.get("ocs", {}).get("data") or []
        if messages:
            room.last_read_message = messages[-1].get("id", room.last_read_message)
        return messages
