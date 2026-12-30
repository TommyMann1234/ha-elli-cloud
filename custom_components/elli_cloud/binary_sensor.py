"""Binary sensor platform for Elli Wallbox Cloud."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ElliCloudCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Elli Wallbox Cloud binary sensors."""
    coordinator: ElliCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [
        ElliCloudVehicleConnectedBinarySensor(coordinator, station_id)
        for station_id in coordinator.data
    ]
    async_add_entities(entities)


class ElliCloudVehicleConnectedBinarySensor(
    CoordinatorEntity[ElliCloudCoordinator], BinarySensorEntity
):
    """Indicates whether an active charging session is present on the station."""

    _attr_has_entity_name = True
    _attr_translation_key = "vehicle_connected"
    _attr_device_class = BinarySensorDeviceClass.PLUG

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{station_id}_vehicle_connected"

    @property
    def _box(self) -> dict[str, Any]:
        return self.coordinator.data.get(self._station_id, {})

    @property
    def device_info(self) -> DeviceInfo:
        station = self._box.get("station")
        return DeviceInfo(
            identifiers={(DOMAIN, self._station_id)},
            name=(station.name if station and station.name else "Elli Wallbox Cloud"),
            manufacturer="Elli",
            model=(station.model if station and station.model else "Elli Charger Pro"),
            sw_version=(station.firmware_version if station else None),
            serial_number=(station.serial_number if station else None),
        )

    @property
    def is_on(self) -> bool:
        return bool(self._box.get("is_connected", False))
