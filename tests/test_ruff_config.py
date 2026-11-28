"""Guard the ruff setup, which would otherwise drift without anyone noticing."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = tomllib.loads((ROOT / "pyproject.toml").read_text())
RUFF = CONFIG["tool"]["ruff"]


def test_line_length_is_140():
    assert RUFF["line-length"] == 140


def test_rules_are_selected_explicitly():
    """Ruff's default rule set changes between releases, and Renovate bumps ruff."""
    selected = RUFF["lint"]["select"]
    assert selected, "select must be set explicitly"
    assert "E501" not in selected, "the formatter owns line wrapping"


def test_ruff_is_the_only_formatter():
    assert "black" not in CONFIG["tool"], "ruff format is the formatter"
    lint_requirements = (ROOT / "requirements-lint.txt").read_text()
    assert "black" not in lint_requirements
    assert "ruff==" in lint_requirements


def test_excluded_files_exist():
    """A renamed or deleted file would otherwise silently stop being excluded, or stay listed."""
    missing = [path for path in RUFF["extend-exclude"] if not (ROOT / path).is_file()]
    assert not missing, f"pyproject.toml excludes files that do not exist: {missing}"


def test_ci_runs_both_ruff_checks():
    workflow = (ROOT / ".github" / "workflows" / "validate.yml").read_text()
    assert "ruff check" in workflow
    assert "ruff format --check" in workflow


def test_blame_ignore_file_lists_only_full_hashes():
    lines = [line for line in (ROOT / ".git-blame-ignore-revs").read_text().splitlines() if line and not line.startswith("#")]
    assert lines
    assert all(len(line) == 40 and set(line) <= set("0123456789abcdef") for line in lines)
