"""Sensor platform for Elli Wallbox Cloud."""
from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy, UnitOfPower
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
    """Set up Elli Wallbox Cloud sensors."""
    coordinator: ElliCloudCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = []

    for station_id in coordinator.data:
        entities.extend(
            [
                ElliCloudStatusSensor(coordinator, station_id),
                ElliCloudPowerSensor(coordinator, station_id),
                ElliCloudSessionEnergySensor(coordinator, station_id),
                ElliCloudLastSessionEnergySensor(coordinator, station_id),
                ElliCloudTotalEnergySensor(coordinator, station_id),
                ElliCloudYearEnergySensor(coordinator, station_id),
                ElliCloudMonthEnergySensor(coordinator, station_id),
            ]
        )

    async_add_entities(entities)


class _ElliCloudBaseSensor(CoordinatorEntity[ElliCloudCoordinator], SensorEntity):
    """Base entity for Elli Cloud station sensors."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        """Initialize base sensor."""
        super().__init__(coordinator)
        self._station_id = station_id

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


class ElliCloudStatusSensor(_ElliCloudBaseSensor):
    """Charging status sensor."""

    _attr_translation_key = "status"
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_status"

    @property
    def native_value(self) -> str | None:
        return self._box.get("status")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        station = self._box.get("station")
        active = self._box.get("active_session")
        attrs: dict[str, Any] = {
            "station_id": self._station_id,
            "total_sessions": self._box.get("total_sessions", 0),
        }
        if station:
            attrs["serial_number"] = station.serial_number
            attrs["model"] = station.model
            attrs["firmware_version"] = station.firmware_version
        if active:
            attrs["session_id"] = active.id
            attrs["start_time"] = active.start_date_time
            attrs["charging_state"] = active.charging_state
            attrs["rfid_card"] = active.rfid_card_serial_number
        return attrs


class ElliCloudPowerSensor(_ElliCloudBaseSensor):
    """Live charging power in Watts from Elli Cloud."""

    _attr_translation_key = "charge_power"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_icon = "mdi:flash"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_charge_power"

    @property
    def native_value(self) -> int:
        return int(self._box.get("power_w", 0))


class ElliCloudSessionEnergySensor(_ElliCloudBaseSensor):
    """Energy of the active charging session (kWh, MID meter)."""

    _attr_translation_key = "session_energy"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:battery-charging"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_session_energy"

    @property
    def native_value(self) -> float:
        return float(self._box.get("session_kwh", 0.0))


class ElliCloudLastSessionEnergySensor(_ElliCloudBaseSensor):
    """Energy of the last completed charging session (kWh, MID meter)."""

    _attr_translation_key = "last_session_energy"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:history"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_last_session_energy"

    @property
    def available(self) -> bool:
        return super().available and self._box.get("last_session_kwh") is not None

    @property
    def native_value(self) -> float | None:
        val = self._box.get("last_session_kwh")
        return float(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        rec = self._box.get("last_record")
        if not rec:
            return {}
        return {
            "start_time": rec.start_date_time,
            "stop_time": rec.stop_date_time,
            "rfid_card": rec.rfid_card_serial_number,
            "transaction_id": rec.transaction_id,
            "session_faulted": rec.session_faulted,
        }


class ElliCloudTotalEnergySensor(_ElliCloudBaseSensor):
    """Total accumulated energy across all MID charging records (kWh)."""

    _attr_translation_key = "total_energy"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:counter"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_total_energy"

    @property
    def available(self) -> bool:
        return super().available and self._box.get("total_kwh") is not None

    @property
    def native_value(self) -> float | None:
        val = self._box.get("total_kwh")
        return float(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "total_sessions": self._box.get("total_sessions"),
        }


class ElliCloudYearEnergySensor(_ElliCloudBaseSensor):
    """Energy charged in the current calendar year (kWh, MID meter)."""

    _attr_translation_key = "year_energy"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:calendar"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_year_energy"

    @property
    def available(self) -> bool:
        return super().available and self._box.get("year_kwh") is not None

    @property
    def native_value(self) -> float | None:
        val = self._box.get("year_kwh")
        return float(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "sessions": self._box.get("year_sessions"),
        }


class ElliCloudMonthEnergySensor(_ElliCloudBaseSensor):
    """Energy charged in the current calendar month (kWh, MID meter)."""

    _attr_translation_key = "month_energy"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_icon = "mdi:calendar-month"

    def __init__(self, coordinator: ElliCloudCoordinator, station_id: str) -> None:
        super().__init__(coordinator, station_id)
        self._attr_unique_id = f"{station_id}_month_energy"

    @property
    def available(self) -> bool:
        return super().available and self._box.get("month_kwh") is not None

    @property
    def native_value(self) -> float | None:
        val = self._box.get("month_kwh")
        return float(val) if val is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "sessions": self._box.get("month_sessions", 0),
        }
