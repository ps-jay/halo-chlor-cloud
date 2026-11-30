"""The manual pump speed select shows the speed the pump runs at, not just the stored setting.

Seen on a real unit: after switching from Auto to On the pump ran on High (about 1.1 kW at the
plug, against about 150 W on Low), while the select kept saying Low for minutes. The select read
only the stored setting (0x0324 sub 3). The controller's live speed readback (0x00CA) followed every
write and mode change, so in On mode the select uses it.
"""

from __future__ import annotations

import datetime

import pytest
from conftest import DOMAIN, ON_DEMAND

from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import HaloWebSocketClient

SELECT = "select.halo_1234567_manual_pump_speed"


def _coordinator(hass):
    return next(iter(hass.data[DOMAIN].values()))


def _report(hass, **fields):
    """Set live data the way the client does when frames arrive, then push it to the entities."""
    coordinator = _coordinator(hass)
    data = coordinator.client.data
    data.last_update = datetime.datetime.now(datetime.UTC)
    for name, value in fields.items():
        setattr(data, name, value)
    coordinator.async_set_updated_data(data)


@pytest.mark.parametrize("live", ["Low", "Medium", "High"])
async def test_in_on_mode_it_shows_the_speed_the_pump_is_running(hass, setup_integration, live):
    await setup_integration(ON_DEMAND)
    # The stored setting says Low (as it did on the unit) whatever the pump is doing.
    _report(
        hass,
        mode="On",
        pump_is_operating=True,
        pump_speed="Low",
        timer_profile_index=3,
        timer_pump_speed=live,
        current_operating_speed=live,
    )
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == live


async def test_it_follows_the_live_speed_when_it_changes(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, mode="On", pump_is_operating=True, pump_speed="Low", current_operating_speed="Low")
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Low"

    _report(hass, current_operating_speed="High")  # the stored setting has not changed
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "High"


async def test_it_offers_off_and_the_three_speeds(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, mode="On", pump_is_operating=True, pump_speed="Low", current_operating_speed="Low")
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).attributes["options"] == ["Off", "Low", "Medium", "High"]


async def test_with_the_system_off_it_shows_off(hass, setup_integration):
    """The touchscreen shows no pump speed while the system is off, so the stored setting is not shown."""
    await setup_integration(ON_DEMAND)
    _report(hass, mode="Off", pump_is_operating=False, pump_speed="High", current_operating_speed="Low")
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == "Off"


async def test_in_auto_it_is_unknown_but_still_available(hass, setup_integration):
    """In Auto the pump runs at whatever AI mode or the timer picks, which none of the options describe."""
    await setup_integration(ON_DEMAND)
    _report(hass, mode="Auto", pump_is_operating=True, pump_speed="High", current_operating_speed="Low")
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == "unknown"


async def test_choosing_off_turns_the_system_off(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    _report(hass, mode="On", pump_is_operating=True, pump_speed="Low", current_operating_speed="Low")
    client = hass.data[DOMAIN][entry.entry_id].client

    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "Off"}, blocking=True)

    assert [name for name, _, _ in client.sent] == ["set_mode_off"]


@pytest.mark.parametrize("mode", ["Off", "Auto"])
async def test_choosing_a_speed_from_off_or_auto_sets_it(hass, setup_integration, mode):
    entry = await setup_integration(ON_DEMAND)
    _report(hass, mode=mode, pump_is_operating=False, pump_speed="Low")
    client = hass.data[DOMAIN][entry.entry_id].client

    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "Medium"}, blocking=True)

    assert [name for name, _, _ in client.sent] == ["set_pump_speed_medium"]


@pytest.mark.parametrize("running", [False, True])
async def test_it_falls_back_to_the_stored_setting_when_the_live_speed_is_not_a_manual_speed(hass, setup_integration, running):
    """While priming, or with the pump stopped, the live readback says nothing about the manual speed."""
    await setup_integration(ON_DEMAND)
    _report(
        hass,
        mode="On",
        pump_is_operating=running,
        priming_active=running,
        pump_speed="Medium",
        current_operating_speed="Priming" if running else None,
    )
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == "Medium"


async def test_it_is_available_in_on_mode_before_the_stored_setting_is_known(hass, setup_integration):
    """It used to stay unavailable until the stored setting arrived, which only happened some time after switching to On."""
    await setup_integration(ON_DEMAND)
    _report(hass, mode="Auto", pump_speed=None, current_operating_speed=None)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unknown"

    _report(hass, mode="On", pump_is_operating=True, pump_speed=None, current_operating_speed="High")
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "High"


async def test_it_stays_available_when_nothing_is_known(hass, setup_integration):
    """Seen on a real unit after a restart: the stored setting had not been reported, and the timer profile ended
    (slot 3 to 0) while the mode was On and the pump was running. Nothing gave a speed, and the select was
    unavailable for an hour, until the next timer profile started."""
    await setup_integration(ON_DEMAND)
    # The stored setting is unknown, so the speed comes from the timer profile.
    _report(
        hass,
        mode="On",
        pump_is_operating=True,
        pump_speed=None,
        timer_profile_index=3,
        timer_pump_speed="Medium",
        current_operating_speed="Medium",
    )
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Medium"

    _report(hass, timer_profile_index=0, timer_pump_speed=None, current_operating_speed=None)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unknown"


async def test_choosing_a_speed_works_while_the_speed_is_unknown(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    _report(hass, mode="On", pump_is_operating=True, pump_speed=None, current_operating_speed=None)
    await hass.async_block_till_done()
    client = hass.data[DOMAIN][entry.entry_id].client

    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "High"}, blocking=True)

    assert [name for name, _, _ in client.sent] == ["set_pump_speed_high"]


async def test_it_is_unavailable_when_no_command_can_be_sent(hass, setup_integration):
    """What decides availability is whether a command can go out, not whether the speed is known."""
    await setup_integration({})
    _report(hass, mode="On", pump_is_operating=True, pump_speed="Low", current_operating_speed="Low")
    coordinator = _coordinator(hass)
    coordinator.client.data.connected = True
    coordinator.async_set_updated_data(coordinator.client.data)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Low"

    coordinator.client.data.connected = False
    coordinator.async_set_updated_data(coordinator.client.data)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unavailable"


@pytest.mark.parametrize("speed", ["Low", "Medium", "High"])
async def test_choosing_a_speed_asks_the_controller(hass, setup_integration, speed):
    entry = await setup_integration(ON_DEMAND)
    _report(hass, mode="On", pump_is_operating=True, pump_speed="Low", current_operating_speed="Low")
    client = hass.data[DOMAIN][entry.entry_id].client

    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": speed}, blocking=True)

    assert [name for name, _, _ in client.sent] == [f"set_pump_speed_{speed.lower()}"]


def test_the_live_readback_reaches_the_speed_the_select_shows():
    """0x00CA, parsed, with the controller in On and running, becomes the operating speed."""
    client = HaloWebSocketClient("1", "user", "password")
    client.data.mode = "On"
    client.data.pump_is_operating = True
    client.data.pump_speed = "Low"
    client.data.timer_profile_index = 3

    client._update_data({"type": "timer_pump_speed", "timer_pump_speed": "High", "timer_pump_speed_code": 2}, b"")

    assert client.data.current_operating_speed == "High"
    assert client.data.pump_speed == "Low", "the stored setting is left alone"
