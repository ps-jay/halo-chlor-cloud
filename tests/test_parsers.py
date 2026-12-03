"""Payload parsing and how parsed values reach the live data model."""

from __future__ import annotations

import struct

import pytest

from custom_components.astralpool_halo_cloud.pychlorinator_cloud import payload_parsers as parsers
from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import HaloWebSocketClient

MEASUREMENTS_CMD_ID = 0x0259


def _measurements_frame(dosing_ml: int) -> bytes:
    """A 0x0259 frame: [type][cmd id u16 LE][15-byte CellCharacteristic2][pad]."""
    body = bytearray(16)
    struct.pack_into("<H", body, 0, 5)  # cell reversal count
    struct.pack_into("<I", body, 2, 1234)  # cell running hours
    struct.pack_into("<I", body, 6, 56)  # low-salt running hours
    body[10] = 42  # previous day's cell load percent
    struct.pack_into("<H", body, 11, dosing_ml)
    struct.pack_into("<H", body, 13, 90)  # filter pump minutes today
    return bytes([0x01]) + struct.pack("<H", MEASUREMENTS_CMD_ID) + bytes(body[:15]).ljust(17, b"\0")


def test_measurements_frame_is_parsed():
    parsed = parsers.parse_data_payload(_measurements_frame(756))
    assert parsed["type"] == "statistics_a"
    assert parsed["acid_dosing_ml_today"] == 756
    assert parsed["cell_reversal_count"] == 5
    assert parsed["cell_running_hours"] == 1234
    assert parsed["low_salt_cell_running_hours"] == 56
    assert parsed["previous_days_cell_load_percent"] == 42
    assert parsed["filter_pump_minutes_today"] == 90


def test_old_seconds_key_is_gone():
    assert "acid_dosing_seconds_today" not in parsers.parse_data_payload(_measurements_frame(1))


@pytest.mark.parametrize("dosing_ml", [0, 263, 756, 65535])
def test_dosing_counter_reaches_the_live_data_model(dosing_ml):
    raw = _measurements_frame(dosing_ml)
    client = HaloWebSocketClient("1", "user", "password")
    client._update_data(parsers.parse_data_payload(raw), raw)
    assert client.data.acid_dosing_ml_today == dosing_ml


def test_short_measurements_frame_is_reported_not_raised():
    frame = bytes([0x01]) + struct.pack("<H", MEASUREMENTS_CMD_ID) + bytes(5)
    parsed = parsers.parse_data_payload(frame)
    assert parsed.get("error") or parsed.get("type") != "statistics_a"


@pytest.mark.parametrize("zone", [1, 2, 3, 4])
@pytest.mark.parametrize("mode", ["Off", "Auto", "On", "Unknown(3)", None])
@pytest.mark.parametrize("zone_on", [False, True])
def test_zone_active_source_is_always_a_declared_option(zone, mode, zone_on):
    """Home Assistant rejects an enum sensor state that is not in its options."""
    from custom_components.astralpool_halo_cloud.sensor import SENSOR_DESCRIPTIONS

    (description,) = (d for d in SENSOR_DESCRIPTIONS if d.key == f"zone{zone}_active_source")
    assert parsers._derive_active_source(mode, zone_on) in description.options


def test_zone_lit_while_mode_is_off_is_on():
    """Seen for about a second after the mode is set to Off, before the output follows."""
    assert parsers._derive_active_source("Off", True) == "on"
