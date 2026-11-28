"""Fixtures for tests that run against real Home Assistant.

The only thing faked is the network client, ``HaloWebSocketClient``: there is no
Chlorinator to talk to, and ``pytest-homeassistant`` blocks real sockets anyway.
Everything else (the ``hass`` instance, config entries, the entity and device
registries, config flows, services, storage) is the real Home Assistant.

``pytest-homeassistant`` enables custom integrations by default, and ``pytest.ini``
puts the repository root on ``sys.path`` so ``custom_components`` is importable.
"""

from __future__ import annotations

import datetime
from unittest.mock import MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.astralpool_halo_cloud import coordinator as coordinator_module
from custom_components.astralpool_halo_cloud.pychlorinator_cloud.websocket_client import ChlorinatorLiveData

DOMAIN = "astralpool_halo_cloud"
SERIAL = "1234567"
DEVICE_NAME = f"Halo {SERIAL}"

ON_DEMAND = {"connection_mode": "on_demand", "poll_interval_minutes": 0}


class FakeClient:
    """Stands in for HaloWebSocketClient. Records what the integration asks of it."""

    instances: list[FakeClient] = []
    # Errors every new client raises from connect(), one per attempt (copied into each instance).
    default_connect_errors: list[Exception] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.data = ChlorinatorLiveData()
        self.on_data = None
        self.on_disconnect = None
        self.last_session_duration_seconds = None
        self._quiet_reconnect = False
        self.connects = 0
        self.disconnects = 0
        self.connect_errors: list[Exception] = list(FakeClient.default_connect_errors)
        self.sent: list[tuple] = []
        self.raises: dict[str, Exception] = {}
        FakeClient.instances.append(self)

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

    async def request_data(self, *args, **kwargs):
        pass

    def server_kick(self):
        """Simulate the cloud relay ending the session."""
        self.data.connected = False
        if self.on_disconnect:
            self.on_disconnect()

    # Methods the entities and services call; each just records the call.
    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        async def record(*args, **kwargs):
            assert self.data.connected, f"{name}() called without a session"
            self.sent.append((name, args, kwargs))
            if name in self.raises:
                raise self.raises[name]

        return record


@pytest.fixture(autouse=True)
def fake_client():
    """Replace the network client at both places that import it."""
    FakeClient.instances = []
    FakeClient.default_connect_errors = []
    with (
        patch("custom_components.astralpool_halo_cloud.coordinator.HaloWebSocketClient", FakeClient),
        patch("custom_components.astralpool_halo_cloud.config_flow.HaloWebSocketClient", FakeClient),
    ):
        yield FakeClient


@pytest.fixture
def notifications():
    """The 'cloud unreachable' persistent notification, which must not fire when we disconnect ourselves."""
    with (
        patch.object(coordinator_module.persistent_notification, "async_create", MagicMock()) as create,
        patch.object(coordinator_module.persistent_notification, "async_dismiss", MagicMock()),
    ):
        yield create


@pytest.fixture
def reauth():
    """Stand in for ConfigEntry.async_start_reauth, so coordinator tests do not start real flows."""
    with patch("homeassistant.config_entries.ConfigEntry.async_start_reauth") as start:
        yield start


@pytest.fixture
def fast_timers(monkeypatch):
    """Shrink the on-demand timings so tests run in milliseconds."""
    monkeypatch.setattr(coordinator_module, "_ON_DEMAND_MIN_SESSION_SECONDS", 0)
    monkeypatch.setattr(coordinator_module, "_ON_DEMAND_CONNECT_RETRY_DELAY", 0)
    monkeypatch.setattr(coordinator_module.HaloCloudCoordinator, "idle_disconnect_seconds", property(lambda self: 0.2))


@pytest.fixture
def make_entry(hass):
    """Build a config entry for the integration and add it to ``hass``."""

    def factory(options=None, serial=SERIAL, **data):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=serial,
            title=f"Halo {serial}",
            data={
                "serial_number": serial,
                "username": "user",
                "password": "secret",
                "device_name": f"Halo {serial}",
                "area_id": None,
                **data,
            },
            options=dict(options or {}),
        )
        entry.add_to_hass(hass)
        return entry

    return factory


@pytest.fixture
async def make_coordinator(hass, make_entry, fast_timers, notifications):
    """Build a coordinator around the fake client, and shut it down afterwards.

    Shutting down cancels the idle timer, the publish debounce and any connection manager
    task, which the plugin would otherwise report as lingering.
    """
    created = []

    def factory(options=None):
        coordinator = coordinator_module.HaloCloudCoordinator(hass, make_entry(options))
        created.append(coordinator)
        return coordinator

    yield factory
    for coordinator in created:
        await coordinator.async_shutdown()


@pytest.fixture
async def setup_integration(hass, make_entry):
    """Set up a full config entry (all platforms) and unload it afterwards."""
    entries = []

    async def factory(options=ON_DEMAND, **kwargs):
        entry = make_entry(options, **kwargs)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entries.append(entry)
        return entry

    yield factory
    for entry in entries:
        if entry.state.recoverable:
            await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
