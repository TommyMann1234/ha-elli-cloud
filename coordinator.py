"""DataUpdateCoordinator for Elli Wallbox Cloud."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import time
from typing import Any

from elli_client import (
    ChargingRecord,
    ChargingSession,
    ElliAPIClient,
    ReauthenticationRequired,
    Station,
    TokenRefreshError,
    TokenResponse,
)

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    RECORDS_REFRESH_SECONDS,
    TOKEN_REFRESH_BUFFER_SECONDS,
)

_LOGGER = logging.getLogger(__name__)


def _parse_iso(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string safely into an aware UTC datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


class ElliCloudCoordinator(DataUpdateCoordinator[dict[str, dict[str, Any]]]):
    """Coordinate polling and token refresh for Elli Wallbox Cloud."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.entry = entry
        self._client = ElliAPIClient()
        self._access_token: str | None = entry.data.get(CONF_ACCESS_TOKEN)
        self._refresh_token: str = entry.data[CONF_REFRESH_TOKEN]
        self._expires_at: datetime | None = _parse_iso(entry.data.get(CONF_EXPIRES_AT))
        if self._access_token:
            self._client.set_tokens(
                TokenResponse(
                    access_token=self._access_token,
                    refresh_token=self._refresh_token,
                    expires_at=self._expires_at,
                )
            )
        self._records_cache: dict[str, list[ChargingRecord]] = {}
        self._records_loaded: set[str] = set()
        self._records_fetched_at: float = 0.0
        self._was_active: dict[str, bool] = {}
        self._last_total_kwh: dict[str, float] = {}

    def close(self) -> None:
        """Close underlying HTTP client."""
        self._client.close()

    def get_records_payload(self) -> list[dict[str, Any]]:
        """Return all cached historical MID charging sessions sorted newest-first."""
        items: list[dict[str, Any]] = []
        for station_id, records in self._records_cache.items():
            box = (self.data or {}).get(station_id, {})
            station = box.get("station")
            station_name = (station.name if station and station.name else "")
            for rec in records:
                items.append(
                    {
                        "id": rec.id,
                        "station_id": rec.station_id,
                        "station_name": rec.station_name or station_name,
                        "start": rec.start_date_time,
                        "stop": rec.stop_date_time,
                        "kwh": round(max(0, rec.total_energy_wh or 0) / 1000.0, 2),
                        "rfid": rec.rfid_card_serial_number,
                        "faulted": bool(rec.session_faulted),
                    }
                )
        items.sort(key=lambda x: x.get("stop") or x.get("start") or "", reverse=True)
        return items

    def _needs_token_refresh(self) -> bool:
        """Return True if access token is missing or close to expiry."""
        if not self._access_token or not self._expires_at:
            return True
        return datetime.now(timezone.utc) >= self._expires_at - timedelta(
            seconds=TOKEN_REFRESH_BUFFER_SECONDS
        )

    def _refresh_tokens_sync(self) -> dict[str, Any]:
        """Refresh OAuth tokens synchronously and return updated entry data."""
        tokens = self._client.refresh(self._refresh_token)
        self._client.set_tokens(tokens)
        self._access_token = tokens.access_token
        if tokens.refresh_token:
            self._refresh_token = tokens.refresh_token
        self._expires_at = tokens.expires_at
        return {
            **self.entry.data,
            CONF_ACCESS_TOKEN: self._access_token,
            CONF_REFRESH_TOKEN: self._refresh_token,
            CONF_EXPIRES_AT: self._expires_at.isoformat() if self._expires_at else None,
        }

    def _fetch_all_records_sync(self, station_id: str) -> list[ChargingRecord]:
        """Paginate through all historical MID charging records for a station."""
        records: list[ChargingRecord] = []
        offset = 0
        limit = 100
        for _ in range(50):  # hard safety cap: 5,000 records
            batch = self._client.get_charging_records(
                station_id=station_id,
                limit=limit,
                offset=offset,
            )
            if not batch:
                break
            records.extend(batch)
            if len(batch) < limit:
                break
            offset += limit
        return records

    def _poll_sync(self) -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
        """Perform a synchronous poll against the Elli Cloud API."""
        updated_entry_data: dict[str, Any] | None = None
        if self._needs_token_refresh():
            updated_entry_data = self._refresh_tokens_sync()

        try:
            stations: list[Station] = self._client.get_stations()
            sessions: list[ChargingSession] = self._client.get_charging_sessions(
                include_momentary_speed=True
            )
        except ValueError as err:
            if "401" in str(err):
                updated_entry_data = self._refresh_tokens_sync()
                stations = self._client.get_stations()
                sessions = self._client.get_charging_sessions(
                    include_momentary_speed=True
                )
            else:
                raise

        active_by_station: dict[str, ChargingSession] = {}
        for session in sessions:
            state = (session.lifecycle_state or "").upper()
            if state == "ACTIVE" or session.end_date_time is None:
                active_by_station[session.station_id] = session

        now_mono = time.monotonic()
        session_just_finished = any(
            self._was_active.get(st.id, False) and st.id not in active_by_station
            for st in stations
        )
        missing_records = any(st.id not in self._records_loaded for st in stations)
        need_records = (
            missing_records
            or session_just_finished
            or (now_mono - self._records_fetched_at) >= RECORDS_REFRESH_SECONDS
        )

        if need_records:
            all_ok = True
            for st in stations:
                try:
                    self._records_cache[st.id] = self._fetch_all_records_sync(st.id)
                    self._records_loaded.add(st.id)
                except Exception as rec_err:  # pylint: disable=broad-except
                    all_ok = False
                    _LOGGER.warning(
                        "Could not refresh charging records for %s: %s", st.id, rec_err
                    )
            if all_ok:
                self._records_fetched_at = now_mono

        now_local = datetime.now().astimezone()
        result: dict[str, dict[str, Any]] = {}

        for st in stations:
            active = active_by_station.get(st.id)
            self._was_active[st.id] = active is not None
            has_records = st.id in self._records_loaded
            records = self._records_cache.get(st.id, [])

            # Sort completed records newest-first by stop/start timestamp
            sorted_records = sorted(
                records,
                key=lambda r: r.stop_date_time or r.start_date_time or r.created_at or "",
                reverse=True,
            )
            last_record = sorted_records[0] if sorted_records else None

            # Avoid double-counting if the active session is already in records
            record_session_ids = {r.charging_session_id for r in records}
            active_wh = (
                (active.energy_consumption_wh or 0)
                if active and active.id not in record_session_ids
                else 0
            )
            records_total_wh = sum(max(0, r.total_energy_wh or 0) for r in records)

            # Never emit 0 before records loaded, and never dip between session end
            # and Elli publishing the finalized ChargingRecord (prevents double-counting
            # in Home Assistant's total_increasing Energy Dashboard).
            total_kwh: float | None
            if not has_records:
                total_kwh = self._last_total_kwh.get(st.id)
            else:
                computed_total = round((records_total_wh + active_wh) / 1000.0, 3)
                prev_total = self._last_total_kwh.get(st.id)
                if prev_total is not None and computed_total < prev_total:
                    total_kwh = prev_total
                    # Finalized record likely pending in Elli backend: retry next poll
                    self._records_fetched_at = 0.0
                else:
                    total_kwh = computed_total
                    self._last_total_kwh[st.id] = computed_total

            year_wh = 0
            year_count = 0
            month_wh = 0
            month_count = 0
            for rec in records:
                dt = _parse_iso(rec.start_date_time) or _parse_iso(rec.created_at)
                if dt is None:
                    continue
                dt_local = dt.astimezone(now_local.tzinfo)
                if dt_local.year == now_local.year:
                    year_wh += max(0, rec.total_energy_wh or 0)
                    year_count += 1
                    if dt_local.month == now_local.month:
                        month_wh += max(0, rec.total_energy_wh or 0)
                        month_count += 1

            if active and active.id not in record_session_ids:
                year_wh += active_wh
                month_wh += active_wh

            power_w = (
                max(0, active.momentary_charging_speed_watts or 0) if active else 0
            )
            session_kwh = (
                round(max(0, active.energy_consumption_wh or 0) / 1000.0, 3)
                if active
                else 0.0
            )
            last_session_kwh: float | None = (
                round(max(0, last_record.total_energy_wh or 0) / 1000.0, 3)
                if last_record
                else (0.0 if has_records else None)
            )

            charging_state_lower = (
                (active.charging_state or "").lower() if active else ""
            )
            is_charging = bool(
                active and (power_w > 0 or "charging" in charging_state_lower)
            )
            if is_charging:
                status = "charging"
            elif active is not None:
                status = "connected"
            else:
                status = "idle"

            serial_number = (
                st.serial_number
                or (last_record.station_serial_number if last_record else None)
            )

            result[st.id] = {
                "station": st,
                "serial_number": serial_number,
                "active_session": active,
                "last_record": last_record,
                "status": status,
                "is_connected": active is not None,
                "is_charging": is_charging,
                "power_w": power_w,
                "session_kwh": session_kwh,
                "last_session_kwh": last_session_kwh,
                "total_kwh": total_kwh,
                "year_kwh": round(year_wh / 1000.0, 2) if has_records else None,
                "year_sessions": year_count if has_records else None,
                "month_kwh": round(month_wh / 1000.0, 2) if has_records else None,
                "month_sessions": month_count if has_records else None,
                "total_sessions": len(records) if has_records else None,
            }

        return result, updated_entry_data

    async def _async_update_data(self) -> dict[str, dict[str, Any]]:
        """Fetch latest data from Elli Cloud API."""
        try:
            data, updated_entry_data = await self.hass.async_add_executor_job(
                self._poll_sync
            )
        except ReauthenticationRequired as err:
            raise ConfigEntryAuthFailed(
                "Elli Cloud Sitzung abgelaufen – bitte neu anmelden."
            ) from err
        except TokenRefreshError as err:
            raise UpdateFailed(f"Elli Token-Aktualisierung fehlgeschlagen: {err}") from err
        except Exception as err:
            raise UpdateFailed(f"Fehler beim Abrufen der Elli-Cloud-Daten: {err}") from err

        if updated_entry_data is not None:
            self.hass.config_entries.async_update_entry(
                self.entry, data=updated_entry_data
            )

        return data
