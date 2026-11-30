"""The last manual pump speed written is restored when Home Assistant restarts.

The controller does not report the manual speed after a restart (its `0x0324` records did not follow
writes on a real unit), so the integration only knows it from the speed last written through it. The
Manual Pump Speed select read nothing until one was written again. Seen on a real unit: a restart left
the stored speed unknown for 25 hours.
"""

from __future__ import annotations

import datetime

import pytest
from conftest import DOMAIN, ON_DEMAND
from homeassistant.core import State
from pytest_homeassistant.common import mock_restore_cache

SELECT = "select.halo_1234567_manual_pump_speed"
DIAGNOSTIC = "sensor.halo_1234567_manual_pump_speed_diagnostic"


def _first_data_arrives(hass, **fields):
    """Entities wait for the controller's first data, which needs a session, before they are available."""
    coordinator = next(iter(hass.data[DOMAIN].values()))
    data = coordinator.client.data
    data.last_update = datetime.datetime.now(datetime.UTC)
    for name, value in fields.items():
        setattr(data, name, value)
    coordinator.async_set_updated_data(data)


@pytest.mark.parametrize("speed", ["Low", "Medium", "High"])
async def test_the_last_written_speed_is_restored(hass, setup_integration, speed):
    mock_restore_cache(hass, [State(DIAGNOSTIC, speed)])
    await setup_integration(ON_DEMAND)
    assert hass.states.get(DIAGNOSTIC).state == speed

    # The select shows a speed once the controller reports the system On, with no live speed yet.
    _first_data_arrives(hass, mode="On", pump_is_operating=False)
    await hass.async_block_till_done()

    assert hass.states.get(SELECT).state == speed


@pytest.mark.parametrize("last", ["unavailable", "unknown", "Fast"])
async def test_nothing_is_restored_from_a_state_that_is_not_a_speed(hass, setup_integration, last):
    mock_restore_cache(hass, [State(DIAGNOSTIC, last)])
    await setup_integration(ON_DEMAND)
    _first_data_arrives(hass)
    await hass.async_block_till_done()

    assert next(iter(hass.data[DOMAIN].values())).client.data.pump_speed is None
    assert hass.states.get(DIAGNOSTIC).state == "unavailable"


async def test_without_a_last_state_the_speed_is_unknown(hass, setup_integration):
    await setup_integration(ON_DEMAND)
    _first_data_arrives(hass)
    await hass.async_block_till_done()

    assert next(iter(hass.data[DOMAIN].values())).client.data.pump_speed is None
