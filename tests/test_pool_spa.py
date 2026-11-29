"""Switching between pool and spa: the frames sent, the state read back, and the select that uses them."""

from __future__ import annotations

import datetime
import struct

import pytest
from conftest import DOMAIN, ON_DEMAND
from homeassistant.exceptions import HomeAssistantError

from custom_components.astralpool_halo_cloud.pychlorinator_cloud import payload_parsers as parsers
from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import (
    ACTION_CMD_ID,
    STATE_CMD_ID,
    HaloWebSocketClient,
)

SELECT = "select.halo_1234567_pool_spa"
SPA_FLAG = 0x0001  # bit 0 of the first state byte; see FLAG_SPA_SELECTED in payload_parsers


def _state_frame(flags: int) -> bytes:
    """A 0x0068 frame: [type][cmd id u16 LE][flags u16 LE][rest of the state packet]."""
    return bytes([0x01]) + struct.pack("<H", STATE_CMD_ID) + struct.pack("<H", flags) + bytes(14)


# ----------------------------------------------------------- the client
@pytest.mark.parametrize(("method", "action"), [("select_pool", 7), ("select_spa", 8)])
async def test_the_client_sends_the_app_action_and_rereads_the_state(method, action):
    client = HaloWebSocketClient("1", "user", "password")
    sent: list[bytes] = []
    refreshed: list[int] = []

    async def send_command(command, source=""):
        sent.append(command)

    async def refresh(*cmd_ids):
        refreshed.extend(cmd_ids)

    client.send_command = send_command
    client._refresh_after_action = refresh

    await getattr(client, method)()

    # [0x03 write][0x01F4 action command, u16 LE][action][16 bytes of data]
    assert sent == [bytes([0x03]) + struct.pack("<H", ACTION_CMD_ID) + bytes([action]) + bytes(16)]
    assert refreshed == [STATE_CMD_ID], "the result is read back from the controller, not assumed"


@pytest.mark.parametrize(("flags", "expected"), [(SPA_FLAG, True), (0, False), (0xFFFF & ~SPA_FLAG, False)])
def test_the_spa_flag_reaches_the_live_data(flags, expected):
    raw = _state_frame(flags)
    client = HaloWebSocketClient("1", "user", "password")
    client._update_data(parsers.parse_data_payload(raw), raw)
    assert client.data.spa_selection is expected


# State packets captured from a real unit on firmware 2.7 (the 0x0068 frame as received).
# The Pool frames are from Pool, the Spa frames from Spa, as confirmed on the unit's touch screen.
REAL_FRAMES = [
    ("0168000204d50e0103b002034a0000000000a000", False),  # Pool, pump at full speed
    ("0168000204c60e0103b102034a0000000000a000", False),  # Pool
    ("016800020000000104b002044a0000000000a000", False),  # Pool, pump just starting
    ("0168000302dd070103b102034a0000000000a000", True),  # Spa
    ("0168000302ce070103ae02034b0000000000a000", True),  # Spa
]


@pytest.mark.parametrize(("frame", "spa"), REAL_FRAMES)
def test_real_state_packets_say_pool_or_spa(frame, spa):
    raw = bytes.fromhex(frame)
    client = HaloWebSocketClient("1", "user", "password")
    client._update_data(parsers.parse_data_payload(raw), raw)
    assert client.data.spa_selection is spa


def test_the_old_spa_bit_is_ignored():
    """0x0004 was decoded as spa mode, and never moved on the unit it was tested on."""
    raw = _state_frame(0x0004)
    assert parsers.parse_data_payload(raw)["spa_mode"] is False


def test_bit_zero_is_no_longer_reported_as_chemistry_values():
    assert "chemistry_values_current" not in parsers.parse_data_payload(_state_frame(SPA_FLAG))


# ----------------------------------------------------------- the select
def _coordinator(hass):
    return next(iter(hass.data[DOMAIN].values()))


def _report_state(hass, *, spa: bool, mode: str = "On"):
    """Make the fake controller report its state, as the real one does after connecting."""
    coordinator = _coordinator(hass)
    coordinator.client.data.mode = mode
    coordinator.client.data.cmd_last_seen[STATE_CMD_ID] = datetime.datetime.now(datetime.UTC)
    coordinator.client.data.spa_selection = spa
    coordinator.async_set_updated_data(coordinator.client.data)


async def _select(hass, option):
    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": option}, blocking=True)
    await hass.async_block_till_done()


async def test_it_does_not_claim_pool_before_the_controller_has_reported_its_state(hass, setup_integration):
    """The spa flag defaults to False, so a naive select would show Pool with no information.

    Another payload can arrive before the state packet, which makes the entity itself available
    (it only needs some live data), so the select has to wait for the state packet on its own.
    """
    await setup_integration(ON_DEMAND)
    coordinator = _coordinator(hass)
    assert hass.states.get(SELECT).state == "unavailable", "nothing has been received yet"

    coordinator.client.data.last_update = datetime.datetime.now(datetime.UTC)  # some other payload arrived
    coordinator.async_set_updated_data(coordinator.client.data)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "unavailable", "but not the state packet, so it still cannot say Pool"

    _report_state(hass, spa=False)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Pool"


@pytest.mark.parametrize(("spa", "shown"), [(False, "Pool"), (True, "Spa")])
async def test_it_shows_what_the_controller_reports(hass, setup_integration, spa, shown):
    await setup_integration(ON_DEMAND)
    _report_state(hass, spa=spa)
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == shown
    assert hass.states.get(SELECT).attributes["options"] == ["Pool", "Spa"]


@pytest.mark.parametrize(("option", "method"), [("Spa", "select_spa"), ("Pool", "select_pool")])
async def test_choosing_an_option_asks_the_controller(hass, setup_integration, option, method):
    entry = await setup_integration(ON_DEMAND)
    _report_state(hass, spa=option == "Pool")
    client = hass.data[DOMAIN][entry.entry_id].client

    await _select(hass, option)

    assert [name for name, _, _ in client.sent] == [method]


async def test_it_does_not_guess_the_new_state(hass, setup_integration):
    """Only the controller's own report changes what the select shows, so a failed switch cannot look like it worked."""
    await setup_integration(ON_DEMAND)
    _report_state(hass, spa=False)
    await _select(hass, "Spa")

    assert hass.states.get(SELECT).state == "Pool", "nothing has reported the spa yet"

    _report_state(hass, spa=True)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Spa"


async def test_a_client_error_is_reported_and_leaves_the_state_alone(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    _report_state(hass, spa=False)
    hass.data[DOMAIN][entry.entry_id].client.raises["select_spa"] = OSError("socket closed")

    with pytest.raises((HomeAssistantError, OSError)):
        await _select(hass, "Spa")

    assert hass.states.get(SELECT).state == "Pool"


async def test_choosing_opens_a_session_in_on_demand_mode(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    _report_state(hass, spa=False)
    client = hass.data[DOMAIN][entry.entry_id].client
    client.server_kick()  # the startup session is gone
    connects = client.connects

    await _select(hass, "Spa")

    assert client.connects == connects + 1


@pytest.mark.parametrize("mode", ["Auto", "Off"])
async def test_it_refuses_to_change_unless_the_system_mode_is_on(hass, setup_integration, mode):
    """In the app pool/spa is only the user's to change while the pump mode is On; in Auto the controller chooses."""
    entry = await setup_integration(ON_DEMAND)
    _report_state(hass, spa=False, mode=mode)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == "Pool", "the current value is still shown"

    with pytest.raises(HomeAssistantError, match="system mode is On"):
        await _select(hass, "Spa")

    assert not hass.data[DOMAIN][entry.entry_id].client.sent, "nothing was sent to the controller"
