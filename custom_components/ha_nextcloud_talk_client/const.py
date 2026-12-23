"""Constants for the Nextcloud Talk client integration."""
from __future__ import annotations

DOMAIN = "ha_nextcloud_talk_client"
DEFAULT_NAME = "Nextcloud Talk"

CONF_ROOMS = "rooms"
CONF_PULL_INTERVAL = "pull_interval"

DEFAULT_PULL_INTERVAL = 0
MIN_PULL_INTERVAL = 5
MAX_PULL_INTERVAL = 600

EVENT_NCTALK_COMMAND = "nctalk_command"

SERVICE_SEND_MESSAGE = "send_message"
ATTR_TARGET = "target"
ATTR_MESSAGE = "message"
ATTR_DATA = "data"
