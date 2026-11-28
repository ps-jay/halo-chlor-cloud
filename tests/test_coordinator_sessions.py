"""Cloud session behaviour of the coordinator (persistent and on-demand).

These build the real coordinator on the real ``hass``, around the fake network client.
"""

from __future__ import annotations

import asyncio
import datetime

import pytest
from conftest import ON_DEMAND
from homeassistant.exceptions import HomeAssistantError

from custom_components.astralpool_halo_cloud import coordinator as coordinator_module
from custom_components.astralpool_halo_cloud.pychlorinator_cloud import exceptions


# ---------------------------------------------------------------- on-demand
async def test_back_to_back_commands_share_one_connect(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()

    assert coordinator.client.connects == 1
    assert [name for name, *_ in coordinator.client.sent] == ["set_pump_speed_high", "set_pump_speed_high"]
    assert coordinator.client.data.connected, "session should linger after the commands"


async def test_idle_timer_releases_the_controller_quietly(make_coordinator, notifications):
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
    assert not notifications.called


async def test_next_command_after_release_reconnects(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    await asyncio.sleep(0.5)
    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()

    assert coordinator.client.connects == 2


async def test_session_is_not_released_while_a_command_is_running(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        await asyncio.sleep(0.5)  # longer than the 0.2 s idle timer
        assert coordinator.client.data.connected
    await asyncio.sleep(0.4)


async def test_busy_is_retried_then_succeeds(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingBusyError("busy"), exceptions.SignallingBusyError("busy")]
    async with coordinator.async_session():
        pass

    assert coordinator.client.connects == 3
    assert coordinator.client.data.connected


async def test_busy_forever_raises_a_clear_error(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingBusyError("busy")] * 3

    with pytest.raises(HomeAssistantError, match="(?i)busy"):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 3


async def test_rate_limit_fails_fast_without_retrying(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingRateLimitedError("slow")]

    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 1


async def test_authentication_failure_fails_fast_and_asks_for_reauth(make_coordinator, reauth):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingAuthenticationError("no")]

    with pytest.raises(HomeAssistantError, match="(?i)authentication"):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 1
    reauth.assert_called_once_with(coordinator.hass)


async def test_repeated_authentication_failures_ask_for_reauth_only_once(make_coordinator, reauth):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingAuthenticationError("no")] * 3

    for _ in range(3):
        with pytest.raises(HomeAssistantError):
            async with coordinator.async_session():
                pass
    assert reauth.call_count == 1


async def test_other_login_failures_do_not_ask_for_reauth(make_coordinator, reauth):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingBusyError("busy")] * 3

    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert not reauth.called, "a busy chlorinator is not a credentials problem"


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


async def test_server_kick_in_on_demand_mode_does_not_reconnect(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    async with coordinator.async_session():
        pass
    coordinator.client.server_kick()

    assert coordinator._next_connect_at is None
    assert coordinator._consecutive_disconnects == 0
    assert coordinator._connection_task is None
    assert coordinator.controls_available


async def test_poll_connects_once(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator._async_poll()
    assert coordinator.client.connects == 1


async def test_poll_swallows_busy(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    coordinator.client.connect_errors = [exceptions.SignallingBusyError("busy")] * 3
    await coordinator._async_poll()  # must not raise


# --------------------------------------------------------------- persistent
async def test_persistent_authentication_failure_stops_the_manager_and_asks_for_reauth(make_coordinator, reauth):
    coordinator = make_coordinator({})
    coordinator.client.connect_errors = [exceptions.SignallingAuthenticationError("no")] * 5
    await coordinator._ensure_connection_task()
    await asyncio.sleep(0.2)

    assert coordinator.client.connects == 1, "retrying rejected credentials cannot succeed"
    assert coordinator._connection_task.done()
    reauth.assert_called_once_with(coordinator.hass)

    # Restarting the manager (a refresh, say) tries once more but does not ask again.
    await coordinator._ensure_connection_task()
    await asyncio.sleep(0.2)
    assert coordinator.client.connects == 2
    assert reauth.call_count == 1


async def test_persistent_busy_keeps_retrying_and_does_not_ask_for_reauth(make_coordinator, reauth):
    coordinator = make_coordinator({})
    coordinator.client.connect_errors = [exceptions.SignallingBusyError("busy")]
    await coordinator._ensure_connection_task()
    await asyncio.sleep(0.2)

    assert coordinator.client.connects == 1
    assert not coordinator._connection_task.done(), "the manager waits and retries"
    assert not reauth.called


async def test_persistent_mode_requires_a_live_session(make_coordinator):
    coordinator = make_coordinator({})
    with pytest.raises(HomeAssistantError):
        async with coordinator.async_session():
            pass
    assert coordinator.client.connects == 0
    assert not coordinator.controls_available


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
async def test_update_interval_follows_mode_and_poll_option(make_coordinator, options, expected):
    assert make_coordinator(options).update_interval == expected


# -------------------------------------------------- live mode switching
async def test_switch_off_releases_the_controller_and_stops_the_manager(make_coordinator, notifications):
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
    assert not notifications.called
    assert coordinator.controls_available

    async with coordinator.async_session() as client:
        await client.set_pump_speed_high()
    assert coordinator.client.connects == 2
    await asyncio.sleep(0.4)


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


async def test_switch_on_from_idle_connects_immediately(make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator.async_set_connection_mode("persistent")
    await asyncio.sleep(0.15)

    assert coordinator.client.connects == 1 and coordinator.client.data.connected


async def test_mode_changes_are_idempotent_and_poll_changes_apply_live(hass, make_coordinator):
    coordinator = make_coordinator(ON_DEMAND)
    await coordinator.async_set_connection_mode("on_demand")  # already on-demand
    await coordinator.async_options_updated()  # what the update listener calls
    assert coordinator.client.connects == 0 and coordinator._connection_task is None

    hass.config_entries.async_update_entry(coordinator._entry, options={**coordinator._entry.options, "poll_interval_minutes": 5})
    await coordinator.async_options_updated()
    assert coordinator.update_interval == datetime.timedelta(minutes=5)


# ----------------------------------------------------- Home Assistant tasks
async def test_the_connection_manager_does_not_hold_up_home_assistant(hass, make_coordinator):
    """The manager is an endless loop, so it must be a background task.

    Home Assistant waits for ordinary tasks before it moves on (during startup stages, shutdown,
    and in async_block_till_done). An endless one created with async_create_task would stall that
    forever.
    """
    coordinator = make_coordinator({})  # persistent mode runs the connection manager
    await coordinator._ensure_connection_task()
    await asyncio.sleep(0.05)
    assert coordinator._connection_task is not None and not coordinator._connection_task.done()

    await asyncio.wait_for(hass.async_block_till_done(), timeout=5)
