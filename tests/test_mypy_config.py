"""Guard the mypy setup, which would otherwise drift without anyone noticing."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "pyproject.toml").read_text())
MYPY = CONFIG["tool"]["mypy"]
WORKFLOW = (ROOT / ".github" / "workflows" / "validate.yml").read_text()


def test_mypy_is_strict():
    assert MYPY["strict"] is True


def test_the_whole_integration_is_checked():
    assert MYPY["files"] == ["custom_components"]


def test_type_ignores_must_name_the_error_they_silence():
    assert "ignore-without-code" in MYPY["enable_error_code"]


def test_voluptuous_resolves_to_probatio():
    """Home Assistant installs probatio as voluptuous at runtime; mypy needs telling."""
    assert (ROOT / MYPY["mypy_path"] / "voluptuous" / "__init__.pyi").read_text().count("from probatio import *") == 1


def test_mypy_is_pinned_exactly():
    assert "mypy==" in (ROOT / "requirements-mypy.txt").read_text()


def test_ci_runs_mypy_against_both_home_assistant_versions():
    job = WORKFLOW.split("\n  mypy:\n")[1].split("\n  tests:\n")[0]
    assert "requirements: requirements-test.txt" in job
    assert "requirements: requirements-test-latest.txt" in job
    assert "requirements-mypy.txt" in job
    assert "run: mypy" in job
