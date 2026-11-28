"""Guard the Renovate setup, which fails silently when it is misconfigured."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

# Matches a JSON string (kept) or a // or /* */ comment (dropped).
_JSONC_TOKEN = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)


def _load_jsonc(path: Path) -> dict:
    text = _JSONC_TOKEN.sub(lambda match: match.group(1) or "", path.read_text())
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def test_renovate_config_parses_and_extends_the_recommended_preset():
    config = _load_jsonc(ROOT / ".github" / "renovate.jsonc")
    assert "config:recommended" in config["extends"]
    assert isinstance(config["platformAutomerge"], bool)


def test_major_updates_are_never_automerged():
    config = _load_jsonc(ROOT / ".github" / "renovate.jsonc")
    for rule in config["packageRules"]:
        if "major" in rule.get("matchUpdateTypes", []):
            assert not rule.get("automerge"), "major updates need a human"


@pytest.mark.parametrize("name", ["requirements-test.txt", "requirements-lint.txt"])
def test_requirements_are_pinned_exactly(name):
    """Renovate never changes a range such as pytest>=8, so it must be pinned."""
    lines = [
        line.strip()
        for line in (ROOT / name).read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    assert lines, f"expected requirements in {name}"
    unpinned = [line for line in lines if not re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][^\s]*", line)]
    assert not unpinned, f"{name} entries Renovate cannot update: {unpinned}"


def test_renovate_workflow_uses_a_dedicated_token_not_github_token():
    """GITHUB_TOKEN cannot trigger workflows or edit files under .github/workflows."""
    workflow = (ROOT / ".github" / "workflows" / "renovate.yml").read_text()
    assert "secrets.RENOVATE_TOKEN" in workflow
    assert "secrets.GITHUB_TOKEN" not in workflow
