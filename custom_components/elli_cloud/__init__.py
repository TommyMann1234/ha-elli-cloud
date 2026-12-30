"""The Elli Wallbox Cloud integration."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN, PLATFORMS
from .coordinator import ElliCloudCoordinator

_WS_REGISTERED = f"{DOMAIN}_ws_registered"


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/records"})
@callback
def _ws_get_records(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return all cached historical MID charging sessions across configured entries."""
    records: list[dict[str, Any]] = []
    for coordinator in hass.data.get(DOMAIN, {}).values():
        if isinstance(coordinator, ElliCloudCoordinator):
            records.extend(coordinator.get_records_payload())
    records.sort(key=lambda x: x.get("stop") or x.get("start") or "", reverse=True)
    connection.send_result(msg["id"], {"records": records, "total": len(records)})


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Elli Wallbox Cloud from a config entry."""
    if not hass.data.get(_WS_REGISTERED):
        websocket_api.async_register_command(hass, _ws_get_records)
        hass.data[_WS_REGISTERED] = True

    coordinator = ElliCloudCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload an Elli Wallbox Cloud config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: ElliCloudCoordinator | None = hass.data.get(DOMAIN, {}).pop(
            entry.entry_id, None
        )
        if coordinator is not None:
            await hass.async_add_executor_job(coordinator.close)
    return unload_ok


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
