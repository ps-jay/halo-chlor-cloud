"""Setting the integration up and tearing it down inside real Home Assistant."""

from __future__ import annotations

import logging
from unittest.mock import patch

from conftest import DOMAIN, ON_DEMAND, SERIAL, FakeClient
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

SWITCH = "switch.halo_1234567_stay_connected"


async def _call(hass, domain, service, entity_id):
    await hass.services.async_call(domain, service, {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()


async def test_every_platform_registers_entities(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    assert entry.state is ConfigEntryState.LOADED
    domains = {entity.domain for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert domains == {"sensor", "binary_sensor", "select", "number", "button", "switch"}


async def test_unload_removes_the_coordinator_and_the_entities(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    assert hass.states.get(SWITCH) is not None
    coordinator = hass.data[DOMAIN][entry.entry_id]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.NOT_LOADED
    assert entry.entry_id not in hass.data[DOMAIN]
    # Home Assistant keeps a restored, unavailable state for a registered entity whose entry is unloaded.
    assert hass.states.get(SWITCH).state == "unavailable"
    assert not coordinator.client.data.connected, "unloading must release the cloud session"


async def test_a_second_entry_for_another_chlorinator_sets_up_alongside(hass, setup_integration):
    first = await setup_integration(ON_DEMAND)
    second = await setup_integration(ON_DEMAND, serial="7654321")

    assert first.state is second.state is ConfigEntryState.LOADED
    assert hass.states.get(SWITCH) is not None
    assert hass.states.get("switch.halo_7654321_stay_connected") is not None


async def test_the_device_is_registered_with_its_identity(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, SERIAL), entry.entry_id)

    assert device is not None
    assert device.name == f"Halo {SERIAL}"
    assert device.manufacturer == "AstralPool"
    assert device.config_entry_id == entry.entry_id


async def test_the_configured_area_is_applied_to_the_device(hass, setup_integration):
    area = ar.async_get(hass).async_create("Pool house")
    entry = await setup_integration(ON_DEMAND, area_id=area.id)

    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, SERIAL), entry.entry_id)
    assert device.area_id == area.id


async def test_setup_survives_without_the_http_component(hass, setup_integration, caplog):
    """The bundled cards need hass.http; without it setup must still succeed and say so."""
    with caplog.at_level(logging.WARNING):
        entry = await setup_integration(ON_DEMAND)

    assert entry.state is ConfigEntryState.LOADED
    assert "Could not register Halo Cloud frontend cards" in caplog.text


async def test_the_frontend_cards_are_registered_once_per_setup(hass, setup_integration):
    with patch("custom_components.astralpool_halo_cloud.frontend.async_register_frontend") as register:
        entry = await setup_integration(ON_DEMAND)

    assert entry.state is ConfigEntryState.LOADED
    register.assert_awaited_once_with(hass)


async def test_the_cloud_connected_sensor_follows_the_session(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    coordinator = next(iter(hass.data[DOMAIN].values()))
    assert coordinator.client.connects == 1, "the startup refresh connects"

    # The real client pushes data after connecting, which updates the entities; the fake does not.
    coordinator.async_set_updated_data(coordinator.client.data)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.halo_1234567_cloud_connected").state == "on"

    coordinator.client.server_kick()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.halo_1234567_cloud_connected").state == "off"


async def test_pause_and_resume_buttons_drive_the_coordinator(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    coordinator = next(iter(hass.data[DOMAIN].values()))

    await _call(hass, "button", "press", "button.halo_1234567_pause_cloud_connection")
    assert coordinator.is_connection_paused
    assert not coordinator.client.data.connected

    await _call(hass, "button", "press", "button.halo_1234567_resume_cloud_connection")
    assert not coordinator.is_connection_paused


# ----------------------------------------------------- Stay Connected switch
async def test_the_switch_reflects_the_connection_mode(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    assert hass.states.get(SWITCH).state == "off"


async def test_the_switch_defaults_to_on_in_persistent_mode(hass, setup_integration):
    await setup_integration({})
    assert hass.states.get(SWITCH).state == "on"


async def test_turning_the_switch_on_and_off_flips_the_mode_without_a_reload(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    coordinator = hass.data[DOMAIN][entry.entry_id]

    with patch.object(hass.config_entries, "async_reload") as reload:
        await _call(hass, "switch", "turn_on", SWITCH)
        assert hass.states.get(SWITCH).state == "on"
        assert entry.options["connection_mode"] == "persistent"
        assert not coordinator.is_on_demand

        await _call(hass, "switch", "turn_off", SWITCH)
        assert hass.states.get(SWITCH).state == "off"
        assert entry.options["connection_mode"] == "on_demand"
        assert coordinator.is_on_demand

    assert not reload.called, "flipping the mode must not reload the entry"
    assert hass.data[DOMAIN][entry.entry_id] is coordinator
    assert len(FakeClient.instances) == 1, "the same client is reused; no new coordinator was built"


async def test_the_switch_is_available_even_when_the_chlorinator_never_connects(hass, setup_integration):
    FakeClient.instances = []
    with patch.object(FakeClient, "connect", side_effect=OSError("offline")):
        await setup_integration(ON_DEMAND)

    assert hass.states.get(SWITCH).state in ("on", "off")
