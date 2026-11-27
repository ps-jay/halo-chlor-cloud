"""Constants for the AstralPool Halo Cloud integration."""

from __future__ import annotations

DOMAIN = "astralpool_halo_cloud"

CONF_SERIAL_NUMBER = "serial_number"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_DEVICE_NAME = "device_name"
CONF_AREA_ID = "area_id"
CONF_TIME_DRIFT_THRESHOLD_MINUTES = "time_drift_threshold_minutes"
CONF_CONNECTION_PAUSE_MINUTES = "connection_pause_minutes"
CONF_POST_PAIR_CLOUD_SETTLE_UNTIL = "post_pair_cloud_settle_until"
CONF_CONNECTION_MODE = "connection_mode"
CONF_IDLE_DISCONNECT_SECONDS = "idle_disconnect_seconds"
CONF_POLL_INTERVAL_MINUTES = "poll_interval_minutes"

# Connection modes. "persistent" keeps one cloud session open (original
# behaviour). "on_demand" connects only to run a command or a scheduled
# refresh, then releases the controller so the vendor app is not locked out.
CONNECTION_MODE_PERSISTENT = "persistent"
CONNECTION_MODE_ON_DEMAND = "on_demand"
CONNECTION_MODES = [CONNECTION_MODE_PERSISTENT, CONNECTION_MODE_ON_DEMAND]
DEFAULT_CONNECTION_MODE = CONNECTION_MODE_PERSISTENT
DEFAULT_IDLE_DISCONNECT_SECONDS = 60
DEFAULT_POLL_INTERVAL_MINUTES = 30

# After BLE pairing, the controller/relay can report chlorinator_unavailable or
# actively close fresh cloud sessions while the BLE leg is released. The vendor
# app does not immediately open a relay session after pairing; mirror that by
# letting the coordinator wait before its first cloud connect.
POST_PAIR_CLOUD_SETTLE_SECONDS = 60

PLATFORMS = ["sensor", "binary_sensor", "select", "number", "button", "switch"]


def default_device_name(serial_number: str | None) -> str:
    """Return the default Home Assistant device name for a Halo chlorinator."""
    if serial_number:
        return f"Halo {serial_number}"
    return "Halo Chlorinator"
