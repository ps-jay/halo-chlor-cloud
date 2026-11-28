"""Cloud session behaviour of the coordinator (persistent and on-demand)."""

from __future__ import annotations

import asyncio
import datetime

import pytest
from conftest import run_async
from homeassistant.exceptions import HomeAssistantError

ON_DEMAND = {"connection_mode": "on_demand", "poll_interval_minutes": 0}


# ---------------------------------------------------------------- on-demand
@run_async
async def test_back_to_back_commands_share_one_connect(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()

    assert coordinator.client.connects == 1
    assert coordinator.client.sent == ["high", "high"]
    assert coordinator.client.data.connected, "session should linger after the commands"


@run_async
async def test_idle_timer_releases_the_controller_quietly(
    make_coordinator, coordinator_module, notifications
):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    await asyncio.sleep(0.5)

    assert not coordinator.client.data.connected
    assert coordinator.client.disconnects == 1
    assert coordinator.connection_state == coordinator_module.ConnectionState.IDLE
    # Our own disconnect must not look like a relay kick.
    assert coordinator._consecutive_disconnects == 0
    assert coordinator._next_connect_at is None
    assert notifications == []


@run_async
async def test_next_command_after_release_reconnects(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    await asyncio.sleep(0.5)
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()

    assert coordinator.client.connects == 2


@run_async
async def test_session_is_not_released_while_a_command_is_running(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        await asyncio.sleep(0.5)  # longer than the 0.2 s idle timer
        assert coordinator.client.data.connected
    await asyncio.sleep(0.4)


@run_async
async def test_busy_is_retried_then_succeeds(make_coordinator, exceptions_module):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [
        exceptions_module.SignallingBusyError("busy"),
        exceptions_module.SignallingBusyError("busy"),
    ]
    async with coordinator.async_session():
        pass

    assert coordinator.client.connects == 3
    assert coordinator.client.data.connected


@run_async
async def test_busy_forever_raises_a_clear_error(make_coordinator, exceptions_module):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions_module.SignallingBusyError("busy")] * 3

    with pytest.raises(HomeAssistantError, match="(?i)busy"):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 3


@run_async
async def test_rate_limit_fails_fast_without_retrying(make_coordinator, exceptions_module):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions_module.SignallingRateLimitedError("slow")]

    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 1


@run_async
async def test_authentication_failure_fails_fast(make_coordinator, exceptions_module):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions_module.SignallingAuthenticationError("no")]

    with pytest.raises(HomeAssistantError, match="(?i)authentication"):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 1


@run_async
async def test_paused_blocks_sessions_until_resumed(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator.async_pause_connection(5)

    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 0
    assert not coordinator.controls_available

    await coordinator.async_resume_connection()
    assert coordinator.controls_available


@run_async
async def test_server_kick_in_on_demand_mode_does_not_reconnect(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    coordinator.client.server_kick()

    assert coordinator._next_connect_at is None
    assert coordinator._consecutive_disconnects == 0
    assert coordinator._connection_task is None
    assert coordinator.controls_available


@run_async
async def test_poll_connects_once(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator._async_poll()
    assert coordinator.client.connects == 1


@run_async
async def test_poll_swallows_busy(make_coordinator, exceptions_module):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions_module.SignallingBusyError("busy")] * 3
    await coordinator._async_poll()  # must not raise


# --------------------------------------------------------------- persistent
@run_async
async def test_persistent_mode_requires_a_live_session(make_coordinator):
    coordinator = make_coordinator({})
    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 0
    assert not coordinator.controls_available


@run_async
async def test_persistent_mode_yields_the_client_when_connected(make_coordinator):
    coordinator = make_coordinator({})
    coordinator.client.data.connected = True
    async with coordinator.async_session() as client:
        assert client is coordinator.client
    assert coordinator.controls_available


# ------------------------------------------------------- refresh interval
@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({"connection_mode": "on_demand", "poll_interval_minutes": 15}, datetime.timedelta(minutes=15)),
        ({"connection_mode": "on_demand", "poll_interval_minutes": 0}, None),
        ({"connection_mode": "persistent", "poll_interval_minutes": 15}, None),
        ({}, None),
    ],
)
@run_async
async def test_update_interval_follows_mode_and_poll_option(make_coordinator, options, expected):
    assert make_coordinator(options).update_interval == expected


# -------------------------------------------------- live mode switching
@run_async
async def test_switch_off_releases_the_controller_and_stops_the_manager(
    make_coordinator, notifications
):
    coordinator = make_coordinator({"connection_mode": "persistent", "poll_interval_minutes": 15})
    await coordinator._ensure_connection_task()
    await asyncio.sleep(0.1)
    assert coordinator.client.connects == 1 and coordinator.client.data.connected
    assert coordinator.update_interval is None

    await coordinator.async_set_connection_mode("on_demand")
    assert coordinator._entry.options["connection_mode"] == "on_demand"
    assert coordinator.update_interval == datetime.timedelta(minutes=15)

    await asyncio.sleep(0.5)
    assert not coordinator.client.data.connected
    assert coordinator.client.disconnects == 1
    assert coordinator._connection_task is None or coordinator._connection_task.done()
    assert coordinator.client.connects == 1, "manager must not reconnect after the switch"
    assert coordinator._consecutive_disconnects == 0
    assert notifications == []
    assert coordinator.controls_available

    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()
    assert coordinator.client.connects == 2
    await asyncio.sleep(0.4)


@run_async
async def test_switch_on_keeps_an_open_session(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    await coordinator.async_set_connection_mode("persistent")
    await asyncio.sleep(0.6)  # longer than the idle timer

    assert coordinator.client.data.connected
    assert coordinator.client.disconnects == 0
    assert coordinator._connection_task is not None and not coordinator._connection_task.done()
    assert coordinator.update_interval is None
    await coordinator.async_shutdown()


@run_async
async def test_switch_on_from_idle_connects_immediately(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator.async_set_connection_mode("persistent")
    await asyncio.sleep(0.15)

    assert coordinator.client.connects == 1 and coordinator.client.data.connected
    await coordinator.async_shutdown()


@run_async
async def test_mode_changes_are_idempotent_and_poll_changes_apply_live(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator.async_set_connection_mode("on_demand")  # already on-demand
    await coordinator.async_options_updated()  # what the update listener calls
    assert coordinator.client.connects == 0 and coordinator._connection_task is None

    coordinator._entry.options = {**coordinator._entry.options, "poll_interval_minutes": 5}
    await coordinator.async_options_updated()
    assert coordinator.update_interval == datetime.timedelta(minutes=5)
