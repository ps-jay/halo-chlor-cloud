"""Re-authentication: what happens when the cloud stops accepting the stored credentials.

Run through Home Assistant's real flow manager. The cloud login is the fake client, which
raises the error the real cloud reports for a wrong password (``wrong_credentials``).
"""

from __future__ import annotations

import asyncio

import pytest
from conftest import DOMAIN, ON_DEMAND, SERIAL, FakeClient
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError

from custom_components.astralpool_halo_cloud.pychlorinator_cloud import exceptions

WRONG_CREDENTIALS = "Signalling failed with reason 2 (wrong_credentials)"


def _auth_error():
    return exceptions.SignallingAuthenticationError(WRONG_CREDENTIALS)


def _reauth_flows(hass):
    return [
        flow
        for flow in hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        if flow["context"]["source"] == config_entries.SOURCE_REAUTH
    ]


async def _settle(hass):
    await asyncio.sleep(0.1)
    await hass.async_block_till_done()


@pytest.fixture
async def rejected_entry(hass, setup_integration):
    """A persistent-mode entry whose stored credentials the cloud rejects."""
    FakeClient.default_connect_errors = [_auth_error()] * 5
    entry = await setup_integration({})
    await _settle(hass)
    return entry


async def test_rejected_credentials_start_one_reauth_flow_and_stop_retrying(hass, rejected_entry):
    [flow] = _reauth_flows(hass)
    assert flow["context"]["entry_id"] == rejected_entry.entry_id

    coordinator = hass.data[DOMAIN][rejected_entry.entry_id]
    assert coordinator.client.connects == 1
    await asyncio.sleep(0.3)
    assert coordinator.client.connects == 1, "it must not keep retrying credentials the cloud rejected"
    assert rejected_entry.state is ConfigEntryState.LOADED


async def test_rejected_credentials_in_on_demand_mode_start_reauth_too(hass, setup_integration):
    FakeClient.default_connect_errors = [_auth_error()] * 5
    entry = await setup_integration(ON_DEMAND)
    await _settle(hass)

    [flow] = _reauth_flows(hass)
    assert flow["context"]["entry_id"] == entry.entry_id


async def test_a_command_with_rejected_credentials_explains_and_starts_no_second_flow(hass, setup_integration):
    FakeClient.default_connect_errors = [_auth_error()] * 5
    await setup_integration(ON_DEMAND)
    await _settle(hass)
    assert len(_reauth_flows(hass)) == 1

    with pytest.raises(HomeAssistantError, match="(?i)authentication failed"):
        await hass.services.async_call(DOMAIN, "set_light_colour", {"colour": "Blue"}, blocking=True)
    assert len(_reauth_flows(hass)) == 1


async def test_entering_new_credentials_reloads_the_entry_and_reconnects(hass, rejected_entry):
    [flow] = _reauth_flows(hass)
    old_coordinator = hass.data[DOMAIN][rejected_entry.entry_id]
    FakeClient.default_connect_errors = []  # the new credentials work

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"username": " new-user ", "password": " new-pass "})
    await _settle(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert rejected_entry.data["username"] == "new-user"
    assert rejected_entry.data["password"] == "new-pass"
    assert rejected_entry.data["serial_number"] == SERIAL
    assert rejected_entry.data["device_name"] == f"Halo {SERIAL}"
    assert rejected_entry.state is ConfigEntryState.LOADED

    new_coordinator = hass.data[DOMAIN][rejected_entry.entry_id]
    assert new_coordinator is not old_coordinator, "the entry reloads with a fresh coordinator"
    assert new_coordinator.client.kwargs["username"] == "new-user"
    assert new_coordinator.client.data.connected
    assert not _reauth_flows(hass)


async def test_credentials_that_are_still_wrong_keep_asking(hass, rejected_entry):
    [flow] = _reauth_flows(hass)
    old_password = rejected_entry.data["password"]

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"username": "still-wrong", "password": "nope"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_auth"}
    assert result["description_placeholders"] == {"name": rejected_entry.title, "serial_number": SERIAL}
    assert rejected_entry.data["password"] == old_password, "nothing is saved until the cloud accepts the login"
    assert len(_reauth_flows(hass)) == 1


async def test_the_reauth_login_check_releases_the_session(hass, rejected_entry):
    [flow] = _reauth_flows(hass)
    FakeClient.default_connect_errors = []
    before = len(FakeClient.instances)

    await hass.config_entries.flow.async_configure(flow["flow_id"], {"username": "new-user", "password": "new-pass"})
    await _settle(hass)

    checker = FakeClient.instances[before]
    assert (checker.connects, checker.disconnects) == (1, 1)
