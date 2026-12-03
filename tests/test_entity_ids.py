"""The entity IDs and counts the README promises, checked against what Home Assistant really registers.

Home Assistant builds an entity ID from the device name plus the entity's display name, not
from the entity key, so these are checked against the real entity registry.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
from conftest import DOMAIN, ON_DEMAND, SERIAL
from homeassistant.helpers import entity_registry as er

README = (Path(__file__).resolve().parents[1] / "README.md").read_text()
PLATFORMS = ("sensor", "binary_sensor", "select", "number", "button", "switch", "light")

# unique_id key -> entity_id, including keys whose display name differs from the key.
EXPECTED = {
    "ph_measurement": "sensor.halo_1234567_ph",
    "mode_select": "select.halo_1234567_system_mode",
    "pool_spa_select": "select.halo_1234567_pool_spa",
    "connected": "binary_sensor.halo_1234567_cloud_connected",
    "cloud_connection_state": "sensor.halo_1234567_cloud_connection_state",
    "cloud_last_session_duration": "sensor.halo_1234567_cloud_last_session_duration",
    "pause_cloud_connection": "button.halo_1234567_pause_cloud_connection",
    "stay_connected_switch": "switch.halo_1234567_stay_connected",
    "light_colour_select": "select.halo_1234567_light_colour",
    "pool_light": "light.halo_1234567_pool_light",
    "connection_pause_minutes": "number.halo_1234567_cloud_pause_duration",
    "dismiss_info_message": "button.halo_1234567_hide_error",
}


@pytest.fixture
async def registry_entries(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND)
    return er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)


async def test_entity_ids_come_from_the_device_and_entity_names(registry_entries):
    by_unique_id = {entity.unique_id: entity.entity_id for entity in registry_entries}
    actual = {key: by_unique_id.get(f"{SERIAL}_{key}") for key in EXPECTED}
    assert actual == EXPECTED


async def test_every_unique_id_is_the_serial_and_a_key(registry_entries):
    assert registry_entries
    assert all(entity.unique_id.startswith(f"{SERIAL}_") for entity in registry_entries)
    assert all(entity.platform == DOMAIN for entity in registry_entries)


async def test_every_entity_id_has_the_default_device_prefix(registry_entries):
    assert all(entity.entity_id.split(".", 1)[1].startswith("halo_1234567_") for entity in registry_entries)


async def test_renaming_the_device_changes_the_prefix(hass, setup_integration):
    entry = await setup_integration(ON_DEMAND, device_name="Pool")
    ids = {entity.entity_id for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert "sensor.pool_ph" in ids
    assert "switch.pool_stay_connected" in ids
    assert not any("halo_1234567" in entity_id for entity_id in ids)


async def test_every_entity_id_in_the_readme_exists(registry_entries):
    """Upgrades the static README check: these are the IDs Home Assistant really generated."""
    registered = {entity.entity_id for entity in registry_entries}
    documented = {
        f"{platform}.halo_{SERIAL}_{rest}"
        for platform, rest in re.findall(r"\b(" + "|".join(PLATFORMS) + r")\.halo_<SERIAL>_([a-z0-9_]+)", README)
    }
    assert documented, "expected the README to document some entity IDs"
    missing = sorted(documented - registered)
    assert not missing, f"README documents entity IDs Home Assistant does not generate: {missing}"


async def test_the_readme_entity_counts_match_the_registry(registry_entries):
    counts = Counter(entity.domain for entity in registry_entries)
    match = re.search(
        r"exposes (\d+) Home Assistant entities \((\d+) sensors, (\d+) binary sensors, (\d+) selects, (\d+) numbers, (\d+) buttons, (\d+) switch, (\d+) light\)",
        README,
    )
    assert match, "the README should state the entity counts"
    total, sensors, binary_sensors, selects, numbers, buttons, switches, lights = map(int, match.groups())
    assert (sensors, binary_sensors, selects, numbers, buttons, switches, lights) == tuple(
        counts[platform] for platform in ("sensor", "binary_sensor", "select", "number", "button", "switch", "light")
    )
    assert total == len(registry_entries) == sum(counts.values())
