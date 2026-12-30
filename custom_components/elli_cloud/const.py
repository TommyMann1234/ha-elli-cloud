"""Constants for the Elli Wallbox Cloud integration."""
from __future__ import annotations

DOMAIN = "elli_cloud"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_ACCESS_TOKEN = "access_token"
CONF_EXPIRES_AT = "expires_at"
CONF_CALLBACK_URL = "callback_url"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 600
RECORDS_REFRESH_SECONDS = 900
TOKEN_REFRESH_BUFFER_SECONDS = 300

PLATFORMS = ["sensor", "binary_sensor"]
