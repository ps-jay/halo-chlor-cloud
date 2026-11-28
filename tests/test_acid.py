"""Acid reservoir tracking, against Home Assistant's real storage.

On firmware 2.7+ the 0x0259 daily dosing counter is already in millilitres:
raw 756 shows as "Dosing Pump: 756 ml today" on the panel.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.helpers.storage import Store

from custom_components.astralpool_halo_cloud.acid import DEFAULT_BOTTLE_LITRES, AcidReservoirTracker

BOTTLE_ML = 20_000.0
STORAGE_KEY = "astralpool_halo_cloud_acid_entry"


async def _tracker(hass):
    tracker = AcidReservoirTracker(hass, "entry")
    await tracker.async_load()
    await tracker.async_log_refill()
    assert tracker.remaining_ml == BOTTLE_ML
    return tracker


def test_used_today_is_the_raw_counter():
    assert AcidReservoirTracker.used_today_ml(756) == 756.0
    assert AcidReservoirTracker.used_today_ml(263) == 263.0
    assert AcidReservoirTracker.used_today_ml(None) is None


def test_no_firmware_or_pump_rate_helpers_remain():
    """Firmware older than 2.7 is unsupported, so these must stay gone."""
    for name in ("_normalise_firmware_version", "_raw_value_is_ml", "_ml_per_second", "_dosing_counter_to_ml"):
        assert not hasattr(AcidReservoirTracker, name), name


async def test_first_reading_is_only_a_baseline(hass):
    tracker = await _tracker(hass)
    assert await tracker.async_ingest(700) is False
    assert tracker.remaining_ml == BOTTLE_ML


async def test_increase_is_subtracted_in_millilitres(hass):
    tracker = await _tracker(hass)
    await tracker.async_ingest(700)
    assert await tracker.async_ingest(756) is True
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56)


async def test_daily_rollover_counts_the_new_day_not_a_negative_delta(hass):
    tracker = await _tracker(hass)
    await tracker.async_ingest(700)
    await tracker.async_ingest(756)
    await tracker.async_ingest(263)  # counter reset overnight, 263 mL dosed since
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56 - 263)


async def test_dosing_between_the_last_reading_and_midnight_is_not_seen(hass):
    """Known limit of delta tracking, worse with sparse refreshes."""
    tracker = await _tracker(hass)
    await tracker.async_ingest(700)
    await tracker.async_ingest(756)
    # 40 mL more were dosed before midnight but never read; then the counter reset.
    await tracker.async_ingest(10)
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56 - 10)


async def test_remaining_never_goes_negative(hass):
    tracker = await _tracker(hass)
    tracker.remaining_ml = 30.0
    await tracker.async_ingest(0)
    await tracker.async_ingest(500)
    assert tracker.remaining_ml == 0.0


async def test_state_survives_a_restart(hass):
    tracker = await _tracker(hass)
    await tracker.async_ingest(100)
    await tracker.async_ingest(160)

    restarted = AcidReservoirTracker(hass, "entry")
    await restarted.async_load()
    assert restarted.remaining_ml == pytest.approx(BOTTLE_ML - 60)
    assert restarted._last_dosing_today == 160


async def test_legacy_stored_key_still_loads(hass, hass_storage):
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"bottle_size_l": 20.0, "remaining_ml": 15_000.0, "last_refill": None, "last_seconds_today": 400},
    }
    tracker = AcidReservoirTracker(hass, "entry")
    await tracker.async_load()
    assert tracker._last_dosing_today == 400
    assert tracker.remaining_ml == 15_000.0

    await tracker.async_ingest(450)
    assert tracker.remaining_ml == pytest.approx(14_950.0)
    saved = hass_storage[STORAGE_KEY]["data"]
    assert "last_dosing_today" in saved
    assert "last_seconds_today" not in saved


async def test_corrupt_store_falls_back_to_a_full_bottle(hass):
    with patch.object(Store, "async_load", side_effect=OSError("unreadable")):
        tracker = AcidReservoirTracker(hass, "entry")
        await tracker.async_load()
    assert tracker.remaining_ml == DEFAULT_BOTTLE_LITRES * 1000.0
