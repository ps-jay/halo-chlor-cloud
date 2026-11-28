"""Acid reservoir tracking.

On firmware 2.7+ the 0x0259 daily dosing counter is already in millilitres:
raw 756 shows as "Dosing Pump: 756 ml today" on the panel.
"""

from __future__ import annotations

import importlib

import pytest
from conftest import Store, run_async

BOTTLE_ML = 20_000.0


@pytest.fixture
def acid_module():
    return importlib.import_module("halo.acid")


async def _tracker(acid_module):
    tracker = acid_module.AcidReservoirTracker(None, "entry")
    await tracker.async_load()
    await tracker.async_log_refill()
    assert tracker.remaining_ml == BOTTLE_ML
    return tracker


def test_used_today_is_the_raw_counter(acid_module):
    tracker_cls = acid_module.AcidReservoirTracker
    assert tracker_cls.used_today_ml(756) == 756.0
    assert tracker_cls.used_today_ml(263) == 263.0
    assert tracker_cls.used_today_ml(None) is None


def test_no_firmware_or_pump_rate_helpers_remain(acid_module):
    """Firmware older than 2.7 is unsupported, so these must stay gone."""
    for name in (
        "_normalise_firmware_version",
        "_raw_value_is_ml",
        "_ml_per_second",
        "_dosing_counter_to_ml",
    ):
        assert not hasattr(acid_module.AcidReservoirTracker, name), name


@run_async
async def test_first_reading_is_only_a_baseline(acid_module):
    tracker = await _tracker(acid_module)
    assert await tracker.async_ingest(700) is False
    assert tracker.remaining_ml == BOTTLE_ML


@run_async
async def test_increase_is_subtracted_in_millilitres(acid_module):
    tracker = await _tracker(acid_module)
    await tracker.async_ingest(700)
    assert await tracker.async_ingest(756) is True
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56)


@run_async
async def test_daily_rollover_counts_the_new_day_not_a_negative_delta(acid_module):
    tracker = await _tracker(acid_module)
    await tracker.async_ingest(700)
    await tracker.async_ingest(756)
    await tracker.async_ingest(263)  # counter reset overnight, 263 mL dosed since
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56 - 263)


@run_async
async def test_dosing_between_the_last_reading_and_midnight_is_not_seen(acid_module):
    """Known limit of delta tracking, worse with sparse refreshes."""
    tracker = await _tracker(acid_module)
    await tracker.async_ingest(700)
    await tracker.async_ingest(756)
    # 40 mL more were dosed before midnight but never read; then the counter reset.
    await tracker.async_ingest(10)
    assert tracker.remaining_ml == pytest.approx(BOTTLE_ML - 56 - 10)


@run_async
async def test_remaining_never_goes_negative(acid_module):
    tracker = await _tracker(acid_module)
    tracker.remaining_ml = 30.0
    await tracker.async_ingest(0)
    await tracker.async_ingest(500)
    assert tracker.remaining_ml == 0.0


@run_async
async def test_legacy_stored_key_still_loads(acid_module):
    Store.saved = {
        "bottle_size_l": 20.0,
        "remaining_ml": 15_000.0,
        "last_refill": None,
        "last_seconds_today": 400,
    }
    tracker = acid_module.AcidReservoirTracker(None, "entry")
    await tracker.async_load()
    assert tracker._last_dosing_today == 400
    assert tracker.remaining_ml == 15_000.0

    await tracker.async_ingest(450)
    assert tracker.remaining_ml == pytest.approx(14_950.0)
    assert "last_dosing_today" in Store.saved
    assert "last_seconds_today" not in Store.saved


@run_async
async def test_corrupt_store_falls_back_to_a_full_bottle(acid_module, monkeypatch):
    async def explode(self):
        raise OSError("unreadable")

    monkeypatch.setattr(Store, "async_load", explode)
    tracker = acid_module.AcidReservoirTracker(None, "entry")
    await tracker.async_load()
    assert tracker.remaining_ml == acid_module.DEFAULT_BOTTLE_LITRES * 1000.0
