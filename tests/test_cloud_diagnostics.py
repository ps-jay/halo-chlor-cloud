"""The cloud session is visible as diagnostic sensors, and a routine server disconnect is not a warning."""

from __future__ import annotations

import logging

import pytest
from conftest import ON_DEMAND, FakeClient
from homeassistant.core import HomeAssistant

from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import HaloWebSocketClient

STATE = "sensor.halo_1234567_cloud_connection_state"
DURATION = "sensor.halo_1234567_cloud_last_session_duration"
CLIENT_LOGGER = "custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client"


@pytest.mark.parametrize(
    ("reason", "level"),
    [
        ("server_disconnect", logging.INFO),
        ("dataexchangeerror", logging.WARNING),
        ("receive_watchdog_timeout", logging.WARNING),
        ("keepalive_send_failed", logging.WARNING),
    ],
)
async def test_only_a_server_disconnect_is_logged_below_warning(caplog, reason, level):
    client = HaloWebSocketClient("1", "user", "password")
    with caplog.at_level(logging.DEBUG, logger=CLIENT_LOGGER):
        await client._handle_fatal_session(reason)
    records = [record for record in caplog.records if record.getMessage().startswith("Fatal session event")]
    assert [(record.levelno, record.args) for record in records] == [(level, (reason,))]


async def test_the_sensors_are_diagnostic_and_the_session_length_starts_unknown(hass: HomeAssistant, setup_integration):
    from homeassistant.helpers import entity_registry as er

    await setup_integration(ON_DEMAND)
    registry = er.async_get(hass)
    for entity_id in (STATE, DURATION):
        assert registry.async_get(entity_id).entity_category == er.EntityCategory.DIAGNOSTIC
    assert hass.states.get(STATE).state == "idle"
    assert hass.states.get(DURATION).state == "unknown"


async def test_a_server_kick_shows_the_state_and_how_long_the_session_lasted(hass: HomeAssistant, setup_integration):
    await setup_integration(ON_DEMAND)
    client = FakeClient.instances[-1]

    client.last_session_duration_seconds = 1320.0
    client.server_kick()
    await hass.async_block_till_done()

    assert hass.states.get(DURATION).state == "22.0"
    assert hass.states.get(DURATION).attributes["unit_of_measurement"] == "min"
    assert hass.states.get(STATE).state in {"idle", "disconnected"}
