"""Config flow for the AstralPool Halo Cloud integration.

Setup asks for the controller's cloud credentials (serial number, username and
generated password), checks them against the cloud, then lets the user choose
the Home Assistant device name and an optional area.

The credentials are read from the official Halo Chlor Go app, because firmware
2.7 and newer blocks third-party Bluetooth pairing. The README explains how.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import callback
from homeassistant.helpers.selector import selector

from .const import (
    CONF_AREA_ID,
    CONF_CONNECTION_MODE,
    CONF_CONNECTION_PAUSE_MINUTES,
    CONF_DEVICE_NAME,
    CONF_IDLE_DISCONNECT_SECONDS,
    CONF_PASSWORD,
    CONF_POLL_INTERVAL_MINUTES,
    CONF_SERIAL_NUMBER,
    CONF_USERNAME,
    CONNECTION_MODES,
    DEFAULT_CONNECTION_MODE,
    DEFAULT_IDLE_DISCONNECT_SECONDS,
    DEFAULT_POLL_INTERVAL_MINUTES,
    DOMAIN,
    default_device_name,
)
from .pychlorinator_cloud.exceptions import (
    SignallingAuthenticationError,
    SignallingBusyError,
    SignallingDosProtectionError,
    SignallingRateLimitedError,
    SignallingUnavailableError,
)
from .pychlorinator_cloud.websocket_client import HaloWebSocketClient

_LOGGER = logging.getLogger(__name__)


async def _async_check_login(serial_number: str, username: str, password: str) -> str | None:
    """Log in to the cloud with these credentials, then disconnect. Return an error key, or None on success.

    Only a real login proves the username and password: asking whether the serial number is online
    does not send them, so it accepts any credentials. The cloud allows one session per chlorinator,
    so the session is released straight away.
    """
    client = HaloWebSocketClient(serial_number=serial_number, username=username, password=password)
    try:
        await client.connect()
    except SignallingAuthenticationError:
        return "invalid_auth"
    except SignallingBusyError:
        return "busy"
    except SignallingRateLimitedError, SignallingDosProtectionError:
        return "rate_limited"
    except SignallingUnavailableError:
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Could not log in to check the credentials")
        return "cannot_connect"
    try:
        await client.disconnect()
    except Exception:
        _LOGGER.debug("Ignoring a failure to close the login check session", exc_info=True)
    return None


class AstralPoolHaloCloudConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for AstralPool Halo Cloud."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the config flow."""
        self._serial_number: str | None = None
        self._username: str | None = None
        self._password: str | None = None
        self._device_name: str | None = None
        self._area_id: str | None = None

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> AstralPoolHaloCloudOptionsFlow:
        """Return the options flow handler."""
        return AstralPoolHaloCloudOptionsFlow()

    async def async_step_user(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        """Ask for the controller's cloud credentials and check them by logging in."""
        errors: dict[str, str] = {}

        if user_input is not None:
            serial = user_input[CONF_SERIAL_NUMBER].strip()
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD].strip()

            # Before connecting: an entry that already holds the cloud session would make the check report "busy".
            await self.async_set_unique_id(serial, raise_on_progress=False)
            self._abort_if_unique_id_configured()

            if error := await _async_check_login(serial, username, password):
                errors["base"] = error
            else:
                self._serial_number = serial
                self._username = username
                self._password = password
                return await self.async_step_device_details()

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_SERIAL_NUMBER): str,
                        vol.Required(CONF_USERNAME): str,
                        vol.Required(CONF_PASSWORD): str,
                    }
                ),
                user_input,
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The cloud rejected the stored credentials: ask for new ones."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        """Ask for a new username and password for the same chlorinator."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD].strip()
            if error := await _async_check_login(entry.data[CONF_SERIAL_NUMBER], username, password):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_USERNAME: username, CONF_PASSWORD: password})

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str}),
                user_input or {CONF_USERNAME: entry.data.get(CONF_USERNAME, "")},
            ),
            errors=errors,
            description_placeholders={"name": entry.title, "serial_number": entry.data[CONF_SERIAL_NUMBER]},
        )

    async def async_step_device_details(self, user_input: dict[str, str] | None = None) -> ConfigFlowResult:
        """Capture the Home Assistant device name and optional area."""
        errors: dict[str, str] = {}
        assert self._serial_number is not None

        default_name = self._device_name or default_device_name(self._serial_number)

        if user_input is not None:
            device_name = user_input[CONF_DEVICE_NAME].strip()
            area_id = user_input.get(CONF_AREA_ID) or None

            if not device_name:
                errors[CONF_DEVICE_NAME] = "device_name_required"
            else:
                self._device_name = device_name
                self._area_id = area_id
                return await self._async_create_config_entry()

        return self.async_show_form(
            step_id="device_details",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_NAME, default=default_name): str,
                    vol.Optional(CONF_AREA_ID): selector({"area": {}}),
                }
            ),
            errors=errors,
            description_placeholders={"serial_number": self._serial_number},
        )

    async def _async_create_config_entry(self) -> ConfigFlowResult:
        """Create the final config entry once all details are known."""
        assert self._serial_number is not None
        assert self._username is not None
        assert self._password is not None
        assert self._device_name is not None

        await self.async_set_unique_id(self._serial_number, raise_on_progress=False)
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title=self._device_name,
            data={
                CONF_SERIAL_NUMBER: self._serial_number,
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_DEVICE_NAME: self._device_name,
                CONF_AREA_ID: self._area_id,
            },
        )


def _number(minimum: int, maximum: int, step: int, unit: str) -> Any:
    return selector(
        {
            "number": {
                "min": minimum,
                "max": maximum,
                "step": step,
                "unit_of_measurement": unit,
                "mode": "box",
            }
        }
    )


class AstralPoolHaloCloudOptionsFlow(config_entries.OptionsFlow):
    """Connection options for AstralPool Halo Cloud."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit how the integration holds the cloud session."""
        options = self.config_entry.options

        if user_input is not None:
            return self.async_create_entry(
                data={
                    **options,
                    CONF_CONNECTION_MODE: user_input[CONF_CONNECTION_MODE],
                    CONF_IDLE_DISCONNECT_SECONDS: int(user_input[CONF_IDLE_DISCONNECT_SECONDS]),
                    CONF_POLL_INTERVAL_MINUTES: int(user_input[CONF_POLL_INTERVAL_MINUTES]),
                    CONF_CONNECTION_PAUSE_MINUTES: int(user_input[CONF_CONNECTION_PAUSE_MINUTES]),
                }
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_CONNECTION_MODE,
                        default=options.get(CONF_CONNECTION_MODE, DEFAULT_CONNECTION_MODE),
                    ): selector(
                        {
                            "select": {
                                "options": CONNECTION_MODES,
                                "translation_key": "connection_mode",
                            }
                        }
                    ),
                    vol.Required(
                        CONF_IDLE_DISCONNECT_SECONDS,
                        default=options.get(CONF_IDLE_DISCONNECT_SECONDS, DEFAULT_IDLE_DISCONNECT_SECONDS),
                    ): _number(30, 900, 10, "s"),
                    vol.Required(
                        CONF_POLL_INTERVAL_MINUTES,
                        default=options.get(CONF_POLL_INTERVAL_MINUTES, DEFAULT_POLL_INTERVAL_MINUTES),
                    ): _number(0, 1440, 5, "min"),
                    vol.Required(
                        CONF_CONNECTION_PAUSE_MINUTES,
                        default=options.get(CONF_CONNECTION_PAUSE_MINUTES, 15),
                    ): _number(0, 240, 5, "min"),
                }
            ),
        )
