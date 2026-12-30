"""Config flow for Elli Wallbox Cloud (PKCE browser login)."""
from __future__ import annotations

import logging
import re
from typing import Any

from elli_client import (
    AuthorizationSession,
    ElliAPIClient,
    InvalidOAuthCallback,
    InvalidOAuthState,
    TokenExchangeError,
)
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult

from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CALLBACK_URL,
    CONF_EXPIRES_AT,
    CONF_REFRESH_TOKEN,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

_CALLBACK_RE = re.compile(r"com\.elli\.ios\.emsp://[^\s'\"<>]+")


def _extract_callback_url(raw: str) -> str:
    """Extract the custom-scheme callback URL even if pasted from a browser console line."""
    text = (raw or "").strip()
    match = _CALLBACK_RE.search(text)
    return match.group(0) if match else text


class ElliCloudConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Elli Wallbox Cloud."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._auth_session: AuthorizationSession | None = None
        self._reauth_entry: config_entries.ConfigEntry | None = None

    def _ensure_auth_session(self) -> AuthorizationSession:
        """Create a PKCE authorization session once per flow attempt."""
        if self._auth_session is None:
            client = ElliAPIClient()
            try:
                self._auth_session = client.create_authorization()
            finally:
                client.close()
        return self._auth_session

    def _exchange_and_fetch_station(
        self, callback_url: str, auth_session: AuthorizationSession
    ) -> tuple[dict[str, Any], str, str]:
        """Exchange callback URL for OAuth tokens and read station metadata."""
        client = ElliAPIClient()
        try:
            tokens = client.exchange_callback(callback_url, auth_session)
            if not tokens.refresh_token:
                raise TokenExchangeError("No refresh_token returned by Elli OAuth")
            client.set_tokens(tokens)
            stations = client.get_stations()
        finally:
            client.close()

        station_title = "Elli Wallbox Cloud"
        unique_id = "elli_cloud_account"
        if stations:
            first = stations[0]
            station_title = first.name or first.model or station_title
            unique_id = first.serial_number or first.id or unique_id

        data: dict[str, Any] = {
            CONF_REFRESH_TOKEN: tokens.refresh_token,
            CONF_ACCESS_TOKEN: tokens.access_token,
            CONF_EXPIRES_AT: tokens.expires_at.isoformat() if tokens.expires_at else None,
        }
        return data, station_title, unique_id

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the interactive PKCE login step."""
        errors: dict[str, str] = {}
        auth_session = self._ensure_auth_session()

        if user_input is not None:
            callback_url = _extract_callback_url(user_input.get(CONF_CALLBACK_URL, ""))
            try:
                data, title, unique_id = await self.hass.async_add_executor_job(
                    self._exchange_and_fetch_station, callback_url, auth_session
                )
            except InvalidOAuthState:
                errors["base"] = "invalid_state"
                self._auth_session = None
                auth_session = self._ensure_auth_session()
            except InvalidOAuthCallback:
                errors["base"] = "invalid_callback"
            except TokenExchangeError:
                errors["base"] = "token_exchange_failed"
                self._auth_session = None
                auth_session = self._ensure_auth_session()
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during Elli Cloud authentication")
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=title, data=data)

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_CALLBACK_URL): str}),
            description_placeholders={"auth_url": auth_session.authorization_url},
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> FlowResult:
        """Start re-authentication when the refresh token is no longer valid."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        self._auth_session = None
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Complete re-authentication via interactive browser login."""
        errors: dict[str, str] = {}
        auth_session = self._ensure_auth_session()

        if user_input is not None:
            callback_url = _extract_callback_url(user_input.get(CONF_CALLBACK_URL, ""))
            try:
                data, _, _ = await self.hass.async_add_executor_job(
                    self._exchange_and_fetch_station, callback_url, auth_session
                )
            except InvalidOAuthState:
                errors["base"] = "invalid_state"
                self._auth_session = None
                auth_session = self._ensure_auth_session()
            except InvalidOAuthCallback:
                errors["base"] = "invalid_callback"
            except TokenExchangeError:
                errors["base"] = "token_exchange_failed"
                self._auth_session = None
                auth_session = self._ensure_auth_session()
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("Unexpected error during Elli Cloud reauth")
                errors["base"] = "cannot_connect"
            else:
                if self._reauth_entry is not None:
                    self.hass.config_entries.async_update_entry(
                        self._reauth_entry, data=data
                    )
                    await self.hass.config_entries.async_reload(
                        self._reauth_entry.entry_id
                    )
                    return self.async_abort(reason="reauth_successful")
                return self.async_abort(reason="unknown")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_CALLBACK_URL): str}),
            description_placeholders={"auth_url": auth_session.authorization_url},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Return the options flow handler."""
        return ElliCloudOptionsFlow()


class ElliCloudOptionsFlow(config_entries.OptionsFlow):
    """Handle options for Elli Wallbox Cloud."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage polling interval."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL, default=current): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL),
                    )
                }
            ),
        )
