"""The Nextcloud Talk client integration."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN as DOMAIN
from .coordinator import NextcloudTalkCoordinator
from .nextcloudtalkclient import NextcloudTalkError

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.NOTIFY]

NextcloudTalkConfigEntry = ConfigEntry[NextcloudTalkCoordinator]


async def async_setup_entry(
    hass: HomeAssistant, entry: NextcloudTalkConfigEntry
) -> bool:
    coordinator = NextcloudTalkCoordinator(hass, entry)
    try:
        await coordinator.async_setup()
    except NextcloudTalkError as err:
        raise ConfigEntryNotReady(str(err)) from err
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Unexpected error while setting up Nextcloud Talk")
        raise ConfigEntryNotReady(str(err)) from err
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    if coordinator.listening:
        await coordinator.async_request_refresh()
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: NextcloudTalkConfigEntry
) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_reload_entry(
    hass: HomeAssistant, entry: NextcloudTalkConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
