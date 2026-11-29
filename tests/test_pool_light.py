"""The pool light as an on/off light, and the light colour select.

An SLX/FLX reports a colour with the number it is set with (checked on a real unit for all 12
colours and effects), so its current colour is named straight from that number. Any other model
may number colours differently, so its current colour is named only for colours that were set
from here and then seen reported; these tests pin both down.
"""

from __future__ import annotations

import datetime
import struct

import pytest
from conftest import DOMAIN, ON_DEMAND
from homeassistant.exceptions import HomeAssistantError

from custom_components.astralpool_halo_cloud.pychlorinator_cloud import payload_parsers as parsers
from custom_components.astralpool_halo_cloud.pychlorinator_cloud.light_colours import PER_MODEL_LIGHT_COLOURS, canonical_light_colour
from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import (
    LIGHT_CMD_ID,
    LIGHT_STATE_CMD_ID,
    HaloWebSocketClient,
)

LIGHT = "light.halo_1234567_pool_light"
SELECT = "select.halo_1234567_light_colour"
SLX = 0  # lighting model: AstralPool SLX/FLX
HAYWARD = 2  # lighting model: Hayward ColorLogic, whose colour numbers are unchecked


def _light_state_frame(*, mode: int = 0, colour: int = 0, on: bool = False) -> bytes:
    """A 0x012C frame: [type][cmd id u16 LE][4 zone modes][4 zone colours][zone-on flags]."""
    return bytes([0x01]) + struct.pack("<H", LIGHT_STATE_CMD_ID) + bytes([mode, 0, 0, 0, colour, 0, 0, 0, 1 if on else 0])


def _capabilities_frame(model: int = SLX, multicolour: bool = True) -> bytes:
    """A 0x012D frame: [type][cmd id u16 LE][enabled][onboard][model][zones][multicolour flags]."""
    return bytes([0x01]) + struct.pack("<H", 0x012D) + bytes([1, 0, model, 1, 1 if multicolour else 0])


def _feed(client: HaloWebSocketClient, raw: bytes) -> None:
    client._update_data(parsers.parse_data_payload(raw), raw)


def _client(model: int | None = SLX) -> tuple[HaloWebSocketClient, list[bytes]]:
    """A real client whose network is replaced: the frames it would send are collected."""
    client = HaloWebSocketClient("1", "user", "password")
    sent: list[bytes] = []

    async def send_command(command, source=""):
        sent.append(command)

    async def refresh(*cmd_ids, **kwargs):
        pass

    client.send_command = send_command
    client._refresh_characteristics = refresh
    if model is not None:
        _feed(client, _capabilities_frame(model))
    return client, sent


# ----------------------------------------------------------- the client: an SLX/FLX reports the number it is set with
@pytest.mark.parametrize(("name", "code"), list(PER_MODEL_LIGHT_COLOURS[SLX].items()))
async def test_an_slx_names_the_colour_from_the_number_it_reports(name, code):
    """All 12 colours and effects were set one at a time on a real SLX/FLX and read back as 0 to 11."""
    client, sent = _client()
    assert client.data.light_zone1_colour is None

    _feed(client, _light_state_frame(colour=code, on=True))  # nothing needs to have been set from here
    assert client.data.light_zone1_colour == name


async def test_an_slx_has_no_colour_for_a_number_it_does_not_have():
    client, _ = _client()
    _feed(client, _light_state_frame(colour=12))
    assert client.data.light_zone1_colour is None
    assert client.data.light_zone_colours_raw == [12, 0, 0, 0]


async def test_the_colour_is_named_when_the_model_arrives_after_the_state():
    client, _ = _client(model=None)
    _feed(client, _light_state_frame(colour=2))
    assert client.data.light_zone1_colour is None, "the model decides what the number means"
    _feed(client, _capabilities_frame(SLX))
    assert client.data.light_zone1_colour == "Red"


async def test_setting_a_colour_on_an_slx_sends_the_write_and_learns_nothing():
    client, sent = _client()
    _feed(client, _light_state_frame(colour=7, on=True))
    await client.set_light_colour("Red")
    assert sent[-1] == bytes([0x03]) + struct.pack("<H", LIGHT_CMD_ID) + bytes([5, 0, 2]).ljust(17, b"\x00")
    assert client._pending_light_colour is None
    assert client._learned_light_colours == {}


# ----------------------------------------------------------- the client: any other model is learned
async def test_a_colour_set_from_here_is_named_once_the_controller_reports_it():
    client, sent = _client(HAYWARD)
    _feed(client, _light_state_frame(colour=30, on=True))
    assert client.data.light_zone1_colour is None, "nothing has been set from here yet"

    await client.set_light_colour("Warm Red")
    assert sent[-1] == bytes([0x03]) + struct.pack("<H", LIGHT_CMD_ID) + bytes([5, 0, 7]).ljust(17, b"\x00")

    _feed(client, _light_state_frame(colour=21, on=True))  # the controller's own number for Warm Red
    assert client.data.light_zone1_colour == "Warm Red"
    assert client.data.light_zone_colours_raw == [21, 0, 0, 0]

    _feed(client, _light_state_frame(colour=30, on=True))  # moved to something never set from here
    assert client.data.light_zone1_colour is None
    _feed(client, _light_state_frame(colour=21, on=True))  # and back to what Warm Red was learned as
    assert client.data.light_zone1_colour == "Warm Red"


async def test_a_report_from_before_the_controller_acted_is_not_learned():
    client, _ = _client(HAYWARD)
    _feed(client, _light_state_frame(colour=30, on=True))
    await client.set_light_colour("Warm Red")

    _feed(client, _light_state_frame(colour=30, on=True))  # still the old colour: too early to say
    assert client.data.light_zone1_colour is None
    assert client._learned_light_colours == {}

    _feed(client, _light_state_frame(colour=21, on=True))  # now it has changed
    assert client.data.light_zone1_colour == "Warm Red"


async def test_the_name_is_remembered_in_the_models_own_spelling():
    client, _ = _client(HAYWARD)
    _feed(client, _light_state_frame(colour=30))
    await client.set_light_colour("gEmStOnE")
    _feed(client, _light_state_frame(colour=40))
    assert client.data.light_zone1_colour == "Gemstone"


async def test_a_failed_write_learns_nothing():
    client, _ = _client(HAYWARD)
    _feed(client, _light_state_frame(colour=30))

    async def broken(command, source=""):
        raise OSError("socket closed")

    client.send_command = broken
    with pytest.raises(OSError, match="socket closed"):
        await client.set_light_colour("Warm Red")

    _feed(client, _light_state_frame(colour=21))
    assert client.data.light_zone1_colour is None


async def test_a_report_too_long_after_the_write_is_not_learned(monkeypatch):
    client, _ = _client(HAYWARD)
    _feed(client, _light_state_frame(colour=30))
    await client.set_light_colour("Warm Red")

    monkeypatch.setattr("time.monotonic", lambda: 10**9)
    _feed(client, _light_state_frame(colour=21))
    assert client.data.light_zone1_colour is None


async def test_setting_the_light_mode_reads_the_lights_state_back():
    client = HaloWebSocketClient("1", "user", "password")
    refreshed: list[tuple[int, ...]] = []

    async def send_command(command, source=""):
        pass

    async def refresh(*cmd_ids, **kwargs):
        refreshed.append(cmd_ids)

    client.send_command = send_command
    client._refresh_characteristics = refresh
    await client.set_light_mode("On")
    assert refreshed == [(LIGHT_STATE_CMD_ID,)]


def test_colour_names_resolve_to_the_models_spelling():
    assert canonical_light_colour(SLX, "disco") == "Disco"
    assert canonical_light_colour(SLX, "Voodoo Lounge") is None, "that is a Hayward colour"
    assert canonical_light_colour(None, "Blue") is None


# ----------------------------------------------------------- the entities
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


def _sent(hass):
    return _coordinator(hass).client.sent


async def test_the_light_is_unavailable_until_the_lights_state_is_known(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == "unavailable"


@pytest.mark.parametrize(("lit", "state"), [(True, "on"), (False, "off")])
async def test_the_light_shows_whether_the_light_is_lit(hass, setup_integration, lit, state):
    await setup_integration(ON_DEMAND)
    _report(hass, light_zone1_on=lit, light_mode="Auto")
    await hass.async_block_till_done()

    shown = hass.states.get(LIGHT)
    assert shown.state == state
    assert shown.attributes["light_mode"] == "Auto", "Auto is visible, but never chosen from here"
    assert shown.attributes["supported_color_modes"] == ["onoff"]


@pytest.mark.parametrize(("service", "mode"), [("turn_on", "On"), ("turn_off", "Off")])
async def test_turning_the_light_on_or_off_only_sets_on_or_off(hass, setup_integration, service, mode):
    await setup_integration(ON_DEMAND)
    _report(hass, light_zone1_on=service == "turn_off", light_mode="Auto")
    await hass.async_block_till_done()

    await hass.services.async_call("light", service, {"entity_id": LIGHT}, blocking=True)

    assert _sent(hass) == [("set_light_mode", (mode,), {})]


async def test_a_toggle_goes_from_on_to_off_and_back_without_auto(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, light_zone1_on=False, light_mode="Off")
    await hass.async_block_till_done()
    await hass.services.async_call("light", "toggle", {"entity_id": LIGHT}, blocking=True)

    _report(hass, light_zone1_on=True, light_mode="On")
    await hass.async_block_till_done()
    await hass.services.async_call("light", "toggle", {"entity_id": LIGHT}, blocking=True)

    assert [call[1] for call in _sent(hass)] == [("On",), ("Off",)]


async def test_the_colour_select_has_the_colours_of_the_light_model(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, lighting_model=None)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unavailable", "the model decides the colours, so wait for it"

    _report(hass, lighting_model=SLX, zone1_is_multicolour=True)
    await hass.async_block_till_done()
    shown = hass.states.get(SELECT)
    assert shown.state == "unknown"
    assert shown.attributes["options"][:3] == ["Blue", "Magenta", "Red"]
    assert "Disco" in shown.attributes["options"]

    _report(hass, lighting_model=2)  # Hayward ColorLogic
    await hass.async_block_till_done()
    assert "Voodoo Lounge" in hass.states.get(SELECT).attributes["options"]


async def test_a_single_colour_light_has_no_colour_select(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, lighting_model=255, zone1_is_multicolour=False)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unavailable"


async def test_the_colour_select_shows_the_learned_colour_and_the_controllers_own_code(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, lighting_model=SLX, light_zone_colours_raw=[21, 0, 0, 0], light_zone1_colour="Red")
    await hass.async_block_till_done()
    shown = hass.states.get(SELECT)
    assert shown.state == "Red"
    assert shown.attributes["controller_colour_code"] == 21

    _report(hass, light_zone_colours_raw=[9, 0, 0, 0], light_zone1_colour=None)
    await hass.async_block_till_done()
    shown = hass.states.get(SELECT)
    assert shown.state == "unknown"
    assert shown.attributes["controller_colour_code"] == 9


async def test_choosing_a_colour_sets_it_on_the_first_zone(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, lighting_model=SLX, zone1_is_multicolour=True)
    await hass.async_block_till_done()

    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "Aqua"}, blocking=True)

    assert _sent(hass) == [("set_light_colour", ("Aqua",), {})]


async def test_a_colour_the_model_does_not_have_is_refused(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _report(hass, lighting_model=SLX, zone1_is_multicolour=True)
    await hass.async_block_till_done()

    with pytest.raises((HomeAssistantError, ValueError)):
        await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "Voodoo Lounge"}, blocking=True)
    assert _sent(hass) == []
