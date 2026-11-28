"""The version and release automation: the script that writes the version, and the workflows around it.

The workflows cannot be run here, so what matters most about them is pinned: which token pushes, in
what order steps run, that the bump cannot loop, and that nothing gets more access than it needs.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml
from jsonc import load_jsonc

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
MANIFEST = ROOT / "custom_components" / "astralpool_halo_cloud" / "manifest.json"

spec = importlib.util.spec_from_file_location("set_manifest_version", ROOT / ".github" / "scripts" / "set_manifest_version.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def _workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text())


def _steps(workflow: dict, job: str) -> list[dict]:
    return workflow["jobs"][job]["steps"]


def _index(steps: list[dict], uses: str) -> int:
    return next(i for i, step in enumerate(steps) if step.get("uses", "").startswith(uses))


# --------------------------------------------------------------- the script
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026.11.3", "2026.11.3"),
        ("2026.12.1", "2026.12.1"),
        ("2026.1.10", "2026.1.10"),
        ("2026.11.3-pre.8d96de", "2026.11.3"),
        ("2026.11.3-pre.12ab", "2026.11.3"),
        (" 2026.11.3\n", "2026.11.3"),
    ],
)
def test_the_pre_release_suffix_is_dropped(raw, expected):
    assert script.release_version(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "v2026.11.3", "2026.13.1", "2026.0.1", "2026.011.3", "2026.11", "2026.11.3-rc1", "2026.11.3-pre.", "0.3.0-beta.3"],
)
def test_anything_that_is_not_a_calendar_version_is_refused(raw):
    with pytest.raises(ValueError, match="not a calendar version"):
        script.release_version(raw)


@pytest.fixture
def manifest(tmp_path):
    """A copy of the real manifest, starting from a fixed version.

    The Version workflow rewrites the real version on every pull request, so these tests must not
    depend on what it currently says: a sample version that happens to equal it would look unchanged.
    """
    path = tmp_path / "manifest.json"
    path.write_text(re.sub(r'("version":\s*")[^"]*(")', r"\g<1>0.0.1\g<2>", MANIFEST.read_text(), count=1))
    return path


def test_only_the_version_line_changes(manifest):
    before = manifest.read_text().splitlines()
    assert script.set_version(manifest, "2026.11.3") is True
    after = manifest.read_text().splitlines()

    changed = [(old, new) for old, new in zip(before, after, strict=True) if old != new]
    assert len(changed) == 1
    assert changed[0][1].strip() == '"version": "2026.11.3"'
    assert manifest.read_text().endswith("\n")


def test_the_manifest_is_still_valid_json_with_the_same_content_and_key_order(manifest):
    original = json.loads(manifest.read_text())
    script.set_version(manifest, "2026.11.3")
    updated = json.loads(manifest.read_text())

    assert updated["version"] == "2026.11.3"
    assert list(updated) == list(original), "hassfest requires the keys to stay in order"
    assert {k: v for k, v in updated.items() if k != "version"} == {k: v for k, v in original.items() if k != "version"}


def test_setting_the_same_version_twice_changes_nothing_the_second_time(manifest):
    """This is what stops the workflow looping on its own commit."""
    assert script.set_version(manifest, "2026.11.3") is True
    assert script.set_version(manifest, "2026.11.3") is False


@pytest.mark.parametrize("text", ['{"domain": "x"}\n', '{\n  "version": "1",\n  "other": {\n    "version": "2"\n  }\n}\n'])
def test_the_manifest_must_have_exactly_one_version_line(tmp_path, text):
    path = tmp_path / "manifest.json"
    path.write_text(text)
    with pytest.raises(ValueError, match="exactly one"):
        script.set_version(path, "2026.11.3")
    assert path.read_text() == text


def test_the_command_line_reports_the_result_to_github(manifest, tmp_path, monkeypatch, capsys):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))

    assert script.main(["set", "2026.11.3-pre.8d96de", str(manifest)]) == 0
    assert output.read_text() == "version=2026.11.3\nchanged=true\n"
    assert "set to 2026.11.3" in capsys.readouterr().out

    output.write_text("")
    assert script.main(["set", "2026.11.3", str(manifest)]) == 0
    assert output.read_text() == "version=2026.11.3\nchanged=false\n"


def test_the_command_line_fails_on_a_bad_version_without_touching_the_manifest(manifest, capsys):
    before = manifest.read_text()
    assert script.main(["set", "not-a-version", str(manifest)]) == 1
    assert "::error::" in capsys.readouterr().out
    assert manifest.read_text() == before
    assert script.main(["set"]) == 2


def test_the_manifest_holds_a_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?", json.loads(MANIFEST.read_text())["version"])


# -------------------------------------------------------- the Version workflow
def test_the_version_workflow_runs_on_pull_requests_to_main():
    workflow = _workflow("version.yml")
    assert workflow["on"] == {"pull_request": {"branches": ["main"]}}


def test_the_version_workflow_skips_forks():
    condition = _workflow("version.yml")["jobs"]["version"]["if"]
    assert "head.repo.full_name == github.repository" in condition


def test_the_version_commit_is_pushed_with_the_personal_access_token():
    """A push made with the workflow token does not start other workflows, so Validate would not run."""
    checkout = _steps(_workflow("version.yml"), "version")
    checkout = checkout[_index(checkout, "actions/checkout")]
    assert checkout["with"]["token"] == "${{ secrets.RENOVATE_TOKEN }}"
    assert checkout["with"]["ref"] == "${{ github.head_ref }}"


def test_the_third_party_action_runs_before_the_token_is_stored():
    """Checkout stores the token in .git/config, where a later third-party action could read it."""
    steps = _steps(_workflow("version.yml"), "version")
    assert _index(steps, "reecetech/version-increment") < _index(steps, "actions/checkout")


def test_the_version_is_calver_from_the_api():
    steps = _steps(_workflow("version.yml"), "version")
    options = steps[_index(steps, "reecetech/version-increment")]["with"]
    assert options["scheme"] == "calver"
    assert options["use_api"] is True


def test_the_workflow_token_stays_read_only():
    assert _workflow("version.yml")["permissions"] == {"contents": "read"}


def test_the_commit_is_made_as_the_author_renovate_is_told_to_ignore():
    steps = _steps(_workflow("version.yml"), "version")
    env = next(step["env"] for step in steps if "git commit" in step.get("run", ""))
    ignored = load_jsonc(ROOT / ".github" / "renovate.jsonc")["gitIgnoredAuthors"]
    assert env["BOT_EMAIL"] in ignored


@pytest.mark.parametrize("name", ["version.yml", "release.yml", "validate.yml", "renovate.yml"])
def test_no_run_step_interpolates_attacker_controlled_context_directly(name):
    """Branch names, titles and step outputs can carry shell syntax, so they reach the shell through env.

    ``matrix`` values are constants in the workflow file itself, so those are fine.
    """
    unsafe = re.compile(r"\$\{\{\s*(github|inputs|steps|needs)\b")
    for job in _workflow(name)["jobs"].values():
        for step in job["steps"]:
            assert not unsafe.search(step.get("run", "")), f"{name}: {step.get('name')}"


def test_no_workflow_uses_pull_request_target():
    for path in WORKFLOWS.glob("*.yml"):
        assert "pull_request_target" not in path.read_text(), path.name


# -------------------------------------------------------- the Release workflow
def test_releases_happen_when_main_changes():
    assert _workflow("release.yml")["on"] == {"push": {"branches": ["main"]}}


def test_only_the_release_job_can_write():
    workflow = _workflow("release.yml")
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["release"]["permissions"] == {"contents": "write"}
    assert "permissions" not in workflow["jobs"]["check"]


def test_the_release_uses_the_manifest_version_and_generates_notes():
    release = _workflow("release.yml")["jobs"]["release"]
    options = release["steps"][0]["with"]
    assert options["tag_name"] == "${{ needs.check.outputs.version }}"
    assert options["generate_release_notes"] is True
    assert release["needs"] == "check"
    assert "outputs.release == 'true'" in release["if"]


def test_a_rerun_of_a_finished_release_is_skipped_not_failed():
    steps = _steps(_workflow("release.yml"), "check")
    check = next(step for step in steps if step.get("id") == "next")
    assert check["if"] == "steps.manifest.outputs.released != 'true'"
    comparison = next(step for step in steps if "NEXT" in step.get("env", {}))
    assert comparison["if"] == "steps.manifest.outputs.released != 'true'"


def test_the_release_check_does_not_keep_the_token_after_checkout():
    steps = _steps(_workflow("release.yml"), "check")
    assert steps[_index(steps, "actions/checkout")]["with"]["persist-credentials"] is False


# ----------------------------------------------------------- pinned versions
@pytest.mark.parametrize("name", ["version.yml", "release.yml"])
def test_third_party_actions_are_pinned_to_an_exact_version(name):
    """Renovate updates exact versions; a branch or a major tag floats or never moves."""
    uses = [step["uses"] for job in _workflow(name)["jobs"].values() for step in job["steps"] if "uses" in step]
    third_party = [item for item in uses if not item.startswith("actions/")]
    assert third_party
    assert all(re.search(r"@v?\d+\.\d+\.\d+$", item) for item in third_party), third_party
