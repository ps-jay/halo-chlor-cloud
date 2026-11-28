"""Config flow for the AstralPool Halo Cloud integration.

Setup asks for the controller's cloud credentials (serial number, username and
generated password), checks them against the cloud, then lets the user choose
the Home Assistant device name and an optional area.

The credentials are read from the official Halo Chlor Go app, because firmware
2.7 and newer blocks third-party Bluetooth pairing. The README explains how.
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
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
from .pychlorinator_cloud.websocket_client import HaloWebSocketClient

_LOGGER = logging.getLogger(__name__)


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

    async def async_step_user(self, user_input: dict[str, str] | None = None) -> FlowResult:
        """Ask for the controller's cloud credentials and check them."""
        errors: dict[str, str] = {}

        if user_input is not None:
            serial = user_input[CONF_SERIAL_NUMBER].strip()
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD].strip()

            # Try to verify the credentials
            client = HaloWebSocketClient(
                serial_number=serial,
                username=username,
                password=password,
            )

            try:
                result = await client.query_availability()
                if result.get("success") or result.get("type") == "query":
                    self._serial_number = serial
                    self._username = username
                    self._password = password
                    return await self.async_step_device_details()
                errors["base"] = "cannot_connect"
            except Exception:
                _LOGGER.exception("Failed to validate credentials")
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERIAL_NUMBER): str,
                    vol.Required(CONF_USERNAME): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    async def async_step_device_details(self, user_input: dict[str, str] | None = None) -> FlowResult:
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

    async def _async_create_config_entry(self) -> FlowResult:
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

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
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
