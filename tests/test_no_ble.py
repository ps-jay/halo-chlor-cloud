"""BLE onboarding was removed; keep it removed.

Firmware 2.7 and newer blocks third-party BLE pairing, so the integration only
supports entering the cloud credentials. Mentions of BLE as protocol history (for
example "BLE message 1105 = cmd 0x0451" in the parsers) are fine; these tests look
for the code paths, not the word.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "astralpool_halo_cloud"


def _python_sources() -> list[Path]:
    return sorted(INTEGRATION.rglob("*.py"))


def test_ble_modules_are_gone():
    assert not (INTEGRATION / "ble_advertisement.py").exists()
    assert not (INTEGRATION / "pychlorinator_cloud" / "pairing.py").exists()


def test_manifest_has_no_bluetooth_discovery_or_dependency():
    manifest = json.loads((INTEGRATION / "manifest.json").read_text())
    assert "bluetooth" not in manifest
    assert "bluetooth" not in manifest.get("dependencies", [])
    assert not any("bluetooth" in dependency for dependency in manifest.get("after_dependencies", []))


@pytest.mark.parametrize("path", _python_sources(), ids=lambda path: str(path.relative_to(INTEGRATION)))
def test_no_source_file_imports_ble_libraries(path):
    source = path.read_text()
    assert not re.search(r"^\s*(?:from|import)\s+(?:bleak|homeassistant\.components\.bluetooth)\b", source, re.MULTILINE), path
    assert "pair_via_ble" not in source


def test_config_flow_only_asks_for_credentials():
    source = (INTEGRATION / "config_flow.py").read_text()
    assert "async_step_bluetooth" not in source
    assert "async_step_user" in source
    assert "async_step_device_details" in source


@pytest.mark.parametrize("name", ["strings.json", "translations/en.json"])
def test_strings_have_no_ble_steps(name):
    config = json.loads((INTEGRATION / name).read_text())["config"]
    assert not [step for step in config["step"] if step.startswith(("ble_", "wait_for_pairing", "pairing_"))]
    assert "progress" not in config
    assert set(config["step"]) == {"user", "device_details", "reauth_confirm"}
