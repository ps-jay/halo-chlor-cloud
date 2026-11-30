"""The live pump speed comes from 0x00CA while the system is On and the pump is running.

Seen on a real unit, checked against the pump's power draw (Low about 160 W, Medium about 410 W,
High about 1000 W):

- With the system On and no timer profile running (active slot 0), 0x00CA still said Medium and the pump
  drew Medium power for the next hour, but the speed was only read while a profile was active, so the
  select and the Pump Speed sensor went unavailable (#27).
- Right after a Medium write from cold, the LowSpeedNoChlorinating message showed for about a second
  while 0x00CA said Medium and the pump drew Medium power. It was written into the manual speed as Low,
  and the select read Low for the whole run.
- 0x00CA read High for a moment as the system was switched Off, so it is not trusted then.
"""

from __future__ import annotations

import pytest

from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import HaloWebSocketClient

# MainText values from the controller's state frame.
OFF, SANITISING, LOW_SPEED_NO_CHLORINATING = 0, 1, 15


def _client() -> HaloWebSocketClient:
    return HaloWebSocketClient("1", "user", "password")


def _state(client: HaloWebSocketClient, code: int, label: str, *, priming: bool = False, ai: bool = False) -> None:
    client._update_data(
        {"type": "state", "info_message_code": code, "info_message": label, "priming_active": priming, "ai_mode_active": ai},
        b"",
    )


def _readback(client: HaloWebSocketClient, speed: str) -> None:
    client._update_data({"type": "timer_pump_speed", "timer_pump_speed": speed, "timer_pump_speed_code": 0}, b"")


@pytest.mark.parametrize("speed", ["Low", "Medium", "High"])
def test_in_on_mode_with_no_timer_profile_it_uses_the_readback(speed):
    """The #27 case: the pump runs, the system is On, the active timer slot is 0, and the stored speed is unknown."""
    client = _client()
    client.data.timer_profile_index = 0
    _readback(client, speed)
    _state(client, SANITISING, "Sanitising")

    assert client.data.mode == "On"
    assert client.data.pump_speed is None
    assert client.data.current_operating_speed == speed


def test_the_readback_beats_a_stale_stored_speed():
    client = _client()
    client.data.pump_speed = "Low"
    _readback(client, "High")
    _state(client, SANITISING, "Sanitising")

    assert client.data.current_operating_speed == "High"


def test_the_start_up_message_does_not_overwrite_the_manual_speed():
    """The sequence on a real unit after a Medium write from cold."""
    client = _client()
    client.data.pump_speed = "Medium"  # as written through the integration
    _readback(client, "Medium")
    _state(client, LOW_SPEED_NO_CHLORINATING, "LowSpeedNoChlorinating")

    assert client.data.pump_speed == "Medium"
    assert client.data.current_operating_speed == "Medium"

    _state(client, SANITISING, "Sanitising")  # the message clears about a second later

    assert client.data.pump_speed == "Medium"
    assert client.data.current_operating_speed == "Medium"


def test_the_start_up_message_still_means_low_when_there_is_no_readback():
    client = _client()
    _state(client, LOW_SPEED_NO_CHLORINATING, "LowSpeedNoChlorinating")

    assert client.data.current_operating_speed == "Low"
    assert client.data.pump_speed is None


def test_the_readback_is_not_trusted_while_the_system_is_off():
    """It read High for a moment as the system was switched Off, and it keeps its last value while off."""
    client = _client()
    _readback(client, "High")
    _state(client, OFF, "Off")

    assert client.data.mode == "Off"
    assert client.data.current_operating_speed is None


def test_priming_is_still_reported_as_priming():
    client = _client()
    _readback(client, "Medium")
    _state(client, SANITISING, "Sanitising", priming=True)

    assert client.data.current_operating_speed == "Priming"


def test_auto_with_ai_mode_is_still_reported_as_ai():
    client = _client()
    _readback(client, "Medium")
    _state(client, 2, "Sanitising", ai=True)

    assert client.data.mode == "Auto"
    assert client.data.current_operating_speed == "AI"
