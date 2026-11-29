"""Keep the README honest: working links and entity IDs that exist."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "astralpool_halo_cloud"
README = (ROOT / "README.md").read_text()
PLATFORMS = ("sensor", "binary_sensor", "select", "number", "button", "switch", "light")


def _github_anchor(heading: str) -> str:
    """GitHub's heading-to-anchor rule, close enough for these headings."""
    text = heading.strip().lower().replace("`", "")
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _readme_without_code_blocks() -> str:
    return re.sub(r"```.*?```", "", README, flags=re.DOTALL)


def _entity_names() -> dict[str, set[str]]:
    """Display names (as slugs) per platform, from literal ``name=`` arguments."""
    names: dict[str, set[str]] = {platform: set() for platform in PLATFORMS}
    for platform in PLATFORMS:
        tree = ast.parse((INTEGRATION / f"{platform}.py").read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            keywords = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            name = keywords.get("name")
            if "key" in keywords and isinstance(name, ast.Constant) and isinstance(name.value, str):
                names[platform].add(_slug(name.value))
    return names


def test_internal_anchor_links_resolve():
    headings = {
        _github_anchor(match.group(1)) for match in re.finditer(r"^#{1,6}\s+(.+?)\s*$", _readme_without_code_blocks(), re.MULTILINE)
    }
    broken = sorted(anchor for anchor in set(re.findall(r"\]\(#([^)]+)\)", README)) if anchor not in headings)
    assert not broken, f"README links to headings that do not exist: {broken}"


def test_documented_entity_ids_exist():
    """Entity IDs are device name + display name, so check against the names."""
    names = _entity_names()
    documented = set(re.findall(r"\b(" + "|".join(PLATFORMS) + r")\.halo_<SERIAL>_([a-z0-9_]+)", README))
    assert documented, "expected the README to document some entity IDs"
    missing = sorted(f"{platform}.halo_<SERIAL>_{slug}" for platform, slug in documented if slug not in names[platform])
    assert not missing, f"README documents entity IDs with no matching entity name: {missing}"


@pytest.mark.parametrize(
    "stale",
    [
        "robmarkoski/pychlorinator-cloud/main/brand",
        "pbver 2.3",
        # BLE onboarding was removed.
        "Pair Mode",
        "HCHLOR",
        "Manual credential entry",
        "If you are on blocked firmware",
        "BLE adapter and Pair Mode",
        # The setup check logs in; it used to only ask whether the serial was online.
        "checks them against the cloud",
        "checked against the cloud",
    ],
)
def test_readme_has_no_known_stale_claims(stale):
    assert stale not in README
