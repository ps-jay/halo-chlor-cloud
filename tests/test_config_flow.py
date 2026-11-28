"""The config flow: credentials in, config entry out.

Home Assistant's flow manager is not present (see conftest.py); these tests call
the steps directly and check what each one returns. They cover the flow's own
logic, not how Home Assistant renders or routes it.
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace

import pytest
from conftest import run_async

CREDENTIALS = {"serial_number": " 1234567 ", "username": " abc-123 ", "password": " s3cret "}


@pytest.fixture
def flow_module():
    return importlib.import_module("halo.config_flow")


def _fake_client(result=None, error=None):
    class FakeClient:
        created: list[dict] = []

        def __init__(self, **kwargs):
            FakeClient.created.append(kwargs)

        async def query_availability(self):
            if error is not None:
                raise error
            return result if result is not None else {"type": "query"}

    return FakeClient


def test_the_flow_has_only_credential_and_device_steps(flow_module):
    steps = sorted(name for name in dir(flow_module.AstralPoolHaloCloudConfigFlow) if name.startswith("async_step_"))
    assert steps == ["async_step_device_details", "async_step_user"]


@run_async
async def test_first_screen_asks_for_the_three_credentials(flow_module):
    result = await flow_module.AstralPoolHaloCloudConfigFlow().async_step_user()
    assert result["type"] == "form" and result["step_id"] == "user"
    assert {str(key) for key in result["data_schema"].schema} == {"serial_number", "username", "password"}


@run_async
async def test_valid_credentials_are_stripped_and_lead_to_device_details(flow_module, monkeypatch):
    client = _fake_client()
    monkeypatch.setattr(flow_module, "HaloWebSocketClient", client)
    result = await flow_module.AstralPoolHaloCloudConfigFlow().async_step_user(CREDENTIALS)

    assert client.created == [{"serial_number": "1234567", "username": "abc-123", "password": "s3cret"}]
    assert result["step_id"] == "device_details"
    assert result["description_placeholders"] == {"serial_number": "1234567"}


@pytest.mark.parametrize(
    ("result", "error"),
    [(None, OSError("offline")), ({"type": "something-else"}, None)],
    ids=["connection error", "unexpected response"],
)
@run_async
async def test_unreachable_or_rejected_credentials_show_an_error(flow_module, monkeypatch, result, error):
    monkeypatch.setattr(flow_module, "HaloWebSocketClient", _fake_client(result=result or {"type": "other"}, error=error))
    shown = await flow_module.AstralPoolHaloCloudConfigFlow().async_step_user(CREDENTIALS)

    assert shown["step_id"] == "user"
    assert shown["errors"] == {"base": "cannot_connect"}


@run_async
async def test_a_complete_flow_creates_the_entry_without_any_pairing_state(flow_module, monkeypatch):
    monkeypatch.setattr(flow_module, "HaloWebSocketClient", _fake_client())
    flow = flow_module.AstralPoolHaloCloudConfigFlow()
    await flow.async_step_user(CREDENTIALS)
    created = await flow.async_step_device_details({"device_name": "  Pool  ", "area_id": "garden"})

    assert created["type"] == "create_entry"
    assert created["title"] == "Pool"
    assert created["data"] == {
        "serial_number": "1234567",
        "username": "abc-123",
        "password": "s3cret",
        "device_name": "Pool",
        "area_id": "garden",
    }
    assert flow.unique_id == "1234567"


@run_async
async def test_a_blank_device_name_is_rejected(flow_module, monkeypatch):
    monkeypatch.setattr(flow_module, "HaloWebSocketClient", _fake_client())
    flow = flow_module.AstralPoolHaloCloudConfigFlow()
    await flow.async_step_user(CREDENTIALS)
    shown = await flow.async_step_device_details({"device_name": "   "})

    assert shown["step_id"] == "device_details"
    assert shown["errors"] == {"device_name": "device_name_required"}


@run_async
async def test_the_default_device_name_uses_the_serial(flow_module, monkeypatch):
    monkeypatch.setattr(flow_module, "HaloWebSocketClient", _fake_client())
    flow = flow_module.AstralPoolHaloCloudConfigFlow()
    await flow.async_step_user(CREDENTIALS)
    shown = await flow.async_step_device_details()

    default = next(key.default() for key in shown["data_schema"].schema if str(key) == "device_name")
    assert default == "Halo 1234567"


@run_async
async def test_options_flow_keeps_other_options_and_stores_whole_numbers(flow_module):
    flow = flow_module.AstralPoolHaloCloudConfigFlow.async_get_options_flow(None)
    flow.config_entry = SimpleNamespace(options={"time_drift_threshold_minutes": 7, "connection_mode": "persistent"})

    form = await flow.async_step_init()
    assert form["step_id"] == "init"

    saved = await flow.async_step_init(
        {"connection_mode": "on_demand", "idle_disconnect_seconds": 90.0, "poll_interval_minutes": 15.0, "connection_pause_minutes": 20.0}
    )
    assert saved["data"] == {
        "time_drift_threshold_minutes": 7,
        "connection_mode": "on_demand",
        "idle_disconnect_seconds": 90,
        "poll_interval_minutes": 15,
        "connection_pause_minutes": 20,
    }
    assert all(type(saved["data"][key]) is int for key in ("idle_disconnect_seconds", "poll_interval_minutes", "connection_pause_minutes"))
