"""Static checks on the integration's metadata files."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "astralpool_halo_cloud"


def _load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_manifest_keys_follow_the_hassfest_order():
    """hassfest wants domain, then name, then the rest alphabetically."""
    keys = list(_load(INTEGRATION / "manifest.json"))
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])


def test_manifest_declares_the_pool_category():
    assert _load(INTEGRATION / "manifest.json")["categories"] == ["water.pools_spas"]


def test_strings_and_english_translation_match():
    assert _load(INTEGRATION / "strings.json") == _load(INTEGRATION / "translations" / "en.json")


def test_hacs_declares_the_minimum_home_assistant_version():
    declared = _load(ROOT / "hacs.json")["homeassistant"]
    assert tuple(int(part) for part in declared.split(".")) >= (2026, 11, 0)


def test_websockets_floor_matches_what_home_assistant_ships_and_the_api_used():
    """The client calls connect(additional_headers=...), added in websockets 14.

    Home Assistant 2026.7 to 2026.11 all require websockets>=15.0.1, so that is the floor.
    """
    assert "websockets>=15.0.1" in _load(INTEGRATION / "manifest.json")["requirements"]


def _pinned(name: str, package: str) -> str:
    """The version a requirements file pins for ``package``."""
    for line in (ROOT / name).read_text().splitlines():
        if line.startswith(f"{package}=="):
            return line.split("==", 1)[1].strip()
    raise AssertionError(f"{name} does not pin {package}")


def test_minimum_test_leg_runs_against_the_declared_minimum_home_assistant():
    """pytest-homeassistant's version is its Home Assistant version, so this is what CI verifies."""
    assert _pinned("requirements-test.txt", "pytest-homeassistant") == _load(ROOT / "hacs.json")["homeassistant"]


def test_minimum_test_leg_runs_against_the_declared_websockets_floor():
    floor = next(
        requirement.split(">=", 1)[1]
        for requirement in _load(INTEGRATION / "manifest.json")["requirements"]
        if requirement.startswith("websockets>=")
    )
    assert _pinned("requirements-test.txt", "websockets") == floor
