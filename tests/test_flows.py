"""The config flow and options flow, driven through Home Assistant's real flow manager.

Tests that create an entry use ``mock_setup_entry`` so they exercise only the flow;
the options flow test sets the integration up properly.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from conftest import DEVICE_NAME, DOMAIN, ON_DEMAND, SERIAL, FakeClient
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

CREDENTIALS = {"serial_number": f" {SERIAL} ", "username": " abc-123 ", "password": " s3cret "}


@pytest.fixture
def mock_setup_entry():
    """Create entries without setting them up, so only the flow is under test."""
    with patch("custom_components.astralpool_halo_cloud.async_setup_entry", return_value=True) as setup:
        yield setup


async def _start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_first_screen_asks_for_the_three_credentials(hass):
    result = await _start(hass)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert {str(key) for key in result["data_schema"].schema} == {"serial_number", "username", "password"}


async def test_a_complete_flow_creates_the_entry_with_stripped_values(hass, mock_setup_entry):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDENTIALS)

    assert FakeClient.instances[-1].kwargs == {"serial_number": SERIAL, "username": "abc-123", "password": "s3cret"}
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "device_details"
    assert result["description_placeholders"] == {"serial_number": SERIAL}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device_name": "  Pool  "})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pool"
    assert result["data"] == {
        "serial_number": SERIAL,
        "username": "abc-123",
        "password": "s3cret",
        "device_name": "Pool",
        "area_id": None,
    }
    assert result["result"].unique_id == SERIAL


async def test_the_default_device_name_uses_the_serial(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDENTIALS)

    default = next(key.default() for key in result["data_schema"].schema if str(key) == "device_name")
    assert default == DEVICE_NAME


async def test_a_blank_device_name_is_rejected(hass):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDENTIALS)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device_name": "   "})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "device_details"
    assert result["errors"] == {"device_name": "device_name_required"}


@pytest.mark.parametrize(
    ("availability", "error"),
    [({"type": "query"}, OSError("offline")), ({"type": "something-else"}, None)],
    ids=["connection error", "unexpected response"],
)
async def test_unreachable_or_rejected_credentials_show_an_error(hass, availability, error):
    FakeClient.availability = availability
    FakeClient.availability_error = error
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDENTIALS)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_the_same_serial_cannot_be_added_twice(hass, mock_setup_entry):
    MockConfigEntry(domain=DOMAIN, unique_id=SERIAL, data={}).add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CREDENTIALS)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"device_name": "Pool"})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_apply_live_without_reloading_the_entry(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    coordinator = hass.data[DOMAIN][entry.entry_id]

    with patch.object(hass.config_entries, "async_reload") as reload:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "init"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "connection_mode": "persistent",
                "idle_disconnect_seconds": 90,
                "poll_interval_minutes": 15,
                "connection_pause_minutes": 20,
            },
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["connection_mode"] == "persistent"
    assert entry.options["idle_disconnect_seconds"] == 90
    assert all(type(entry.options[key]) is int for key in ("idle_disconnect_seconds", "poll_interval_minutes", "connection_pause_minutes"))
    assert not reload.called, "changing options must not reload the entry"
    assert hass.data[DOMAIN][entry.entry_id] is coordinator, "the coordinator must be the same object"
    assert coordinator.connection_mode == "persistent"
