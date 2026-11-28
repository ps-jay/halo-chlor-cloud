"""The five services, called through Home Assistant's real service registry."""

from __future__ import annotations

import pytest
import voluptuous as vol
from conftest import DOMAIN, ON_DEMAND, SERIAL
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

SERVICES = ("write_equipment_timer", "write_lighting_timer", "write_heat_demand", "set_light_colour", "synchronise_light_colour")

EQUIPMENT_TIMER = {
    "season": "Winter",
    "slot_index": 2,
    "enabled": True,
    "start_hour": 6,
    "start_min": 30,
    "stop_hour": 8,
    "stop_min": 0,
    "equipment": ["FilterPump", "Heater"],
}


def _client(hass, entry):
    return hass.data[DOMAIN][entry.entry_id].client


async def _call(hass, service, data=None):
    await hass.services.async_call(DOMAIN, service, data or {}, blocking=True)


def _recorded(client, name):
    return [(args, kwargs) for recorded, args, kwargs in client.sent if recorded == name]


async def test_all_five_services_are_registered(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    assert all(hass.services.has_service(DOMAIN, service) for service in SERVICES)


async def test_write_equipment_timer_passes_the_values_and_fills_the_defaults(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    await _call(hass, "write_equipment_timer", EQUIPMENT_TIMER)

    [(args, kwargs)] = _recorded(_client(hass, entry), "write_equipment_timer")
    assert kwargs == {
        "season": "Winter",
        "slot_index": 2,
        "enabled": True,
        "start_hour": 6,
        "start_min": 30,
        "start_mode": "Normal",
        "stop_hour": 8,
        "stop_min": 0,
        "stop_mode": "Normal",
        "equipment": ["FilterPump", "Heater"],
        "pump_speed": "Medium",
    }


async def test_write_lighting_timer_passes_the_zones(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    data = {key: value for key, value in EQUIPMENT_TIMER.items() if key not in ("equipment", "slot_index")}
    await _call(hass, "write_lighting_timer", {**data, "slot_index": 1, "zones": [0, 3]})

    [(args, kwargs)] = _recorded(_client(hass, entry), "write_lighting_timer")
    assert kwargs["slot_index"] == 1 and kwargs["zones"] == [0, 3]


async def test_write_heat_demand_only_sends_what_was_given(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    await _call(hass, "write_heat_demand", {"enabled": True, "start_hour": 9})

    [(args, kwargs)] = _recorded(_client(hass, entry), "write_heat_demand")
    assert kwargs == {"enabled": True, "start_hour": 9}


async def test_set_and_synchronise_light_colour(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    await _call(hass, "set_light_colour", {"colour": "Blue"})
    await _call(hass, "synchronise_light_colour", {"zone": 2})

    client = _client(hass, entry)
    assert _recorded(client, "set_light_colour") == [((), {"colour": "Blue", "zone": 0})]
    assert _recorded(client, "synchronise_light_colour") == [((), {"zone": 2})]


async def test_a_service_opens_a_session_in_on_demand_mode(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    client = _client(hass, entry)
    client.server_kick()  # the startup session is gone
    connects = client.connects

    await _call(hass, "set_light_colour", {"colour": "Blue"})
    assert client.connects == connects + 1


async def test_a_service_fails_in_persistent_mode_when_not_connected(hass, setup_integration):
    entry = await setup_integration({})
    _client(hass, entry).server_kick()

    with pytest.raises(HomeAssistantError, match="not connected"):
        await _call(hass, "set_light_colour", {"colour": "Blue"})


# --------------------------------------------------------------- validation
@pytest.mark.parametrize(
    ("service", "data"),
    [
        ("write_equipment_timer", {**EQUIPMENT_TIMER, "slot_index": 8}),
        ("write_equipment_timer", {**EQUIPMENT_TIMER, "season": "Autumn"}),
        ("write_equipment_timer", {**EQUIPMENT_TIMER, "equipment": ["Toaster"]}),
        ("write_equipment_timer", {**EQUIPMENT_TIMER, "start_hour": 24}),
        ("set_light_colour", {"colour": "Blue", "zone": 4}),
        ("synchronise_light_colour", {"zone": -1}),
    ],
)
async def test_invalid_values_are_rejected_before_the_client_is_used(hass, setup_integration, service, data):
    entry = await setup_integration(ON_DEMAND)
    with pytest.raises(vol.Invalid):
        await _call(hass, service, data)
    assert not _client(hass, entry).sent


@pytest.mark.parametrize(
    ("raised", "message"),
    [(ValueError("no such colour"), "Invalid light colour"), (OSError("socket closed"), "Could not set light colour")],
)
async def test_client_errors_become_home_assistant_errors(hass, setup_integration, raised, message):
    entry = await setup_integration(ON_DEMAND)
    _client(hass, entry).raises["set_light_colour"] = raised

    with pytest.raises(HomeAssistantError, match=message):
        await _call(hass, "set_light_colour", {"colour": "Nope"})


# ------------------------------------------------------------ targeting
async def _two_entries(hass, setup_integration):
    first = await setup_integration(ON_DEMAND)
    second = await setup_integration(ON_DEMAND, serial="7654321")
    devices = dr.async_get(hass)
    return (
        first,
        second,
        devices.async_get_device_by_identifier((DOMAIN, SERIAL), first.entry_id),
        devices.async_get_device_by_identifier((DOMAIN, "7654321"), second.entry_id),
    )


async def test_with_one_chlorinator_no_target_is_needed(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    await _call(hass, "synchronise_light_colour")
    assert _recorded(_client(hass, entry), "synchronise_light_colour")


async def test_with_two_chlorinators_a_target_is_required(hass, setup_integration):
    first, second, *_ = await _two_entries(hass, setup_integration)

    with pytest.raises(HomeAssistantError, match="Target an AstralPool Halo Cloud device"):
        await _call(hass, "synchronise_light_colour")
    assert not _client(hass, first).sent and not _client(hass, second).sent


async def test_device_id_selects_the_right_chlorinator(hass, setup_integration):
    first, second, first_device, second_device = await _two_entries(hass, setup_integration)

    await _call(hass, "synchronise_light_colour", {"device_id": second_device.id})
    assert _recorded(_client(hass, second), "synchronise_light_colour")
    assert not _recorded(_client(hass, first), "synchronise_light_colour")


async def test_targeting_two_chlorinators_at_once_is_refused(hass, setup_integration):
    first, second, first_device, second_device = await _two_entries(hass, setup_integration)

    with pytest.raises(HomeAssistantError, match="exactly one"):
        await _call(hass, "synchronise_light_colour", {"device_id": [first_device.id, second_device.id]})


async def test_an_unknown_device_is_refused(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    with pytest.raises(HomeAssistantError, match="exactly one"):
        await _call(hass, "synchronise_light_colour", {"device_id": "not-a-device"})


# ----------------------------------------------- obsolete entity clean-up
OBSOLETE = (
    "_filter_period_minutes",
    "_sanitise_period_minutes",
    "_operating_days",
    "_today_cell_runtime_minutes",
    "_unknown_counter_a",
    "_abort_maintenance_task",
    "_sanitise_until_tomorrow",
    "_filter_for_period",
    "_sanitise_for_period",
    "_acid_dosing_select",
    "_acid_bottle_size",
    "_acid_log_refill",
    "_acid_remaining",
    "_acid_remaining_percent",
    "_acid_used_today",
    "_acid_avg_daily",
    "_acid_days_remaining",
    "_acid_last_refill",
    "_heater_mode_select",
    "_heater_setpoint_control",
    "_ph_setpoint_control",
    "_orp_setpoint_control",
)


async def test_obsolete_entities_are_removed_on_setup_and_current_ones_kept(hass, make_entry):
    entry = make_entry(ON_DEMAND)
    registry = er.async_get(hass)
    stale = [registry.async_get_or_create("sensor", DOMAIN, f"{SERIAL}{suffix}", config_entry=entry) for suffix in OBSOLETE]
    unrelated = registry.async_get_or_create("sensor", "other_platform", f"{SERIAL}_operating_days", config_entry=entry)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert all(registry.async_get(entity.entity_id) is None for entity in stale), "obsolete rows should be purged"
    assert registry.async_get(unrelated.entity_id) is not None, "only this integration's entities are touched"
    assert registry.async_get("sensor.halo_1234567_ph") is not None, "current entities stay"
    assert await hass.config_entries.async_unload(entry.entry_id)
