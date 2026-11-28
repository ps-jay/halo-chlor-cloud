"""Test harness that loads the integration without Home Assistant installed.

Home Assistant is large and slow to install, so these are unit tests of the
integration's own logic (the cloud coordinator, the acid tracker and the
payload parsers) with the handful of Home Assistant names they import
replaced by minimal stand-ins. They do not exercise real Home Assistant
behaviour such as config flows, entity registration or services. Anything that
needs the real thing belongs in an integration test using
``pytest-homeassistant-custom-component``.

The integration package's own ``__init__.py`` imports a lot of Home Assistant,
so it is never executed here. The directory is instead registered under the
synthetic package name ``halo`` and individual submodules are imported from it.
"""

from __future__ import annotations

import asyncio
import datetime
import functools
import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

INTEGRATION_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "astralpool_halo_cloud"

NOTIFICATIONS: list[dict] = []


# --------------------------------------------------------------------------
# Home Assistant stand-ins
# --------------------------------------------------------------------------
def _module(name: str, **attrs: object) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module
    return module


class HomeAssistantError(Exception):
    """Stand-in for homeassistant.exceptions.HomeAssistantError."""


class DataUpdateCoordinator:
    """Just enough of DataUpdateCoordinator for the Halo coordinator."""

    def __init__(self, hass, logger, *, name, update_interval=None, config_entry=None):
        self.hass = hass
        self.update_interval = update_interval
        self.data = None
        self.pushes = 0

    def async_set_updated_data(self, data):
        self.data = data
        self.pushes += 1

    def async_update_listeners(self):
        pass

    def __class_getitem__(cls, item):
        return cls


class Store:
    """In-memory replacement for homeassistant.helpers.storage.Store."""

    saved: dict | None = None

    def __init__(self, *args, **kwargs):
        pass

    async def async_load(self):
        return Store.saved

    async def async_save(self, data):
        Store.saved = dict(data)


class ConfigFlow:
    """Records what a config flow returns instead of driving Home Assistant's flow manager."""

    unique_id: str | None = None

    def __init_subclass__(cls, *, domain=None, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.domain = domain

    def async_show_form(self, *, step_id, data_schema=None, errors=None, description_placeholders=None):
        return {
            "type": "form",
            "step_id": step_id,
            "data_schema": data_schema,
            "errors": errors or {},
            "description_placeholders": description_placeholders or {},
        }

    def async_create_entry(self, *, title, data):
        return {"type": "create_entry", "title": title, "data": data}

    async def async_set_unique_id(self, unique_id, *, raise_on_progress=True):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        pass


class OptionsFlow:
    config_entry = None

    def async_show_form(self, *, step_id, data_schema=None, errors=None):
        return {"type": "form", "step_id": step_id, "data_schema": data_schema, "errors": errors or {}}

    def async_create_entry(self, *, data, title=""):
        return {"type": "create_entry", "title": title, "data": data}


def _install_home_assistant_stubs() -> None:
    _module("homeassistant")
    _module("homeassistant.components")
    _module(
        "homeassistant.components.persistent_notification",
        async_create=lambda *args, **kwargs: NOTIFICATIONS.append(kwargs),
        async_dismiss=lambda *args, **kwargs: None,
    )
    _module(
        "homeassistant.config_entries",
        ConfigEntry=object,
        ConfigFlow=ConfigFlow,
        OptionsFlow=OptionsFlow,
    )
    _module("homeassistant.data_entry_flow", FlowResult=dict)
    _module("homeassistant.helpers.selector", selector=lambda config: config)
    _module("homeassistant.const", EVENT_HOMEASSISTANT_STARTED="homeassistant_started")
    _module(
        "homeassistant.core",
        CALLBACK_TYPE=object,
        CoreState=object,
        HomeAssistant=object,
        callback=lambda func: func,
    )
    _module("homeassistant.exceptions", HomeAssistantError=HomeAssistantError)
    _module("homeassistant.helpers")
    _module(
        "homeassistant.helpers.event",
        async_track_time_interval=lambda *args, **kwargs: lambda: None,
    )
    _module(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=DataUpdateCoordinator,
    )
    _module("homeassistant.helpers.storage", Store=Store)
    dt_util = _module(
        "homeassistant.util.dt",
        utcnow=lambda: datetime.datetime.now(datetime.UTC),
        parse_datetime=datetime.datetime.fromisoformat,
    )
    _module("homeassistant.util", dt=dt_util)


_install_home_assistant_stubs()
_package = types.ModuleType("halo")
_package.__path__ = [str(INTEGRATION_DIR)]
sys.modules["halo"] = _package


# --------------------------------------------------------------------------
# Fakes used by the tests
# --------------------------------------------------------------------------
class FakeData:
    connected = False
    last_update = None


class FakeClient:
    """Stands in for HaloWebSocketClient."""

    def __init__(self):
        self.data = FakeData()
        self.on_disconnect = None
        self.on_data = None
        self.connects = 0
        self.disconnects = 0
        self.last_session_duration_seconds = None
        self._quiet_reconnect = False
        self.connect_errors: list[Exception] = []
        self.sent: list[str] = []

    async def connect(self):
        self.connects += 1
        if self.connect_errors:
            raise self.connect_errors.pop(0)
        self.data.connected = True
        self.data.last_update = datetime.datetime.now(datetime.UTC)

    async def disconnect(self):
        self.disconnects += 1
        self.data.connected = False
        # The real receive loop fires on_disconnect when it is cancelled.
        if self.on_disconnect:
            self.on_disconnect()

    async def set_pump_speed_high(self):
        assert self.data.connected, "command sent without a session"
        self.sent.append("high")

    def server_kick(self):
        """Simulate the cloud relay ending the session."""
        self.data.connected = False
        if self.on_disconnect:
            self.on_disconnect()


class FakeConfigEntries:
    def async_update_entry(self, entry, *, options):
        entry.options = options


class FakeHass:
    def __init__(self):
        self.config_entries = FakeConfigEntries()

    @property
    def loop(self):
        return asyncio.get_running_loop()

    def async_create_task(self, coro):
        return asyncio.get_running_loop().create_task(coro)


# --------------------------------------------------------------------------
# Fixtures and helpers
# --------------------------------------------------------------------------
def run_async(func):
    """Run an ``async def`` test on a fresh event loop."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


@pytest.fixture
def coordinator_module():
    return importlib.import_module("halo.coordinator")


@pytest.fixture
def exceptions_module():
    return importlib.import_module("halo.pychlorinator_cloud.exceptions")


@pytest.fixture(autouse=True)
def _reset_shared_state():
    NOTIFICATIONS.clear()
    Store.saved = None
    yield


@pytest.fixture
def fast_timers(monkeypatch, coordinator_module):
    """Shrink the on-demand timings so tests run in milliseconds."""
    monkeypatch.setattr(coordinator_module, "_ON_DEMAND_MIN_SESSION_SECONDS", 0)
    monkeypatch.setattr(coordinator_module, "_ON_DEMAND_CONNECT_RETRY_DELAY", 0)
    monkeypatch.setattr(
        coordinator_module.HaloCloudCoordinator,
        "idle_disconnect_seconds",
        property(lambda self: 0.2),
    )


@pytest.fixture
def make_coordinator(coordinator_module, fast_timers):
    """Build a coordinator wired to a FakeClient."""

    def factory(options=None):
        entry = SimpleNamespace(
            data={"serial_number": "1", "username": "u", "password": "p"},
            options=dict(options or {}),
            entry_id="entry",
            unique_id="1",
        )
        coordinator = coordinator_module.HaloCloudCoordinator(FakeHass(), entry)
        coordinator.client = FakeClient()
        coordinator.client.on_disconnect = coordinator._handle_client_disconnect
        coordinator.data = coordinator.client.data
        return coordinator

    return factory


@pytest.fixture
def notifications():
    return NOTIFICATIONS
