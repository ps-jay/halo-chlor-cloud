"""Write the release version into the integration's manifest.json.

Run by the Version workflow on every pull request. ``reecetech/version-increment`` returns the
next calendar version, for example ``2026.11.3``. On a ``pull_request`` event it appends
``-pre.<sha>`` (for example ``2026.11.3-pre.8d96de``), because the action only omits the suffix
when GITHUB_REF is ``refs/heads/<release branch>`` and, for pull requests, GITHUB_REF is
``refs/pull/<number>/merge``, which can never match. The suffix is dropped here, so the manifest
always holds the plain version that will be released.

Only the version line of the manifest is edited, so nothing else in the file changes.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

MANIFEST = Path("custom_components/astralpool_halo_cloud/manifest.json")

# YYYY.M.PATCH with the month written without a leading zero, as version-increment produces
# it, optionally followed by the pull request suffix.
RELEASE_VERSION = re.compile(r"(\d{4}\.(?:[1-9]|1[0-2])\.\d+)(?:-pre\..+)?")
VERSION_LINE = re.compile(r'^(\s*"version":\s*")[^"]*(")', re.MULTILINE)


def release_version(raw: str) -> str:
    """Return the plain version from ``version-increment``'s output, without any ``-pre`` suffix."""
    match = RELEASE_VERSION.fullmatch(raw.strip())
    if not match:
        raise ValueError(f"not a calendar version (YYYY.M.PATCH): {raw!r}")
    return match.group(1)


def set_version(path: Path, version: str) -> bool:
    """Set ``"version"`` in the manifest. Return whether the file changed."""
    text = path.read_text()
    if len(VERSION_LINE.findall(text)) != 1:
        raise ValueError(f'expected exactly one "version" line in {path}')
    updated = VERSION_LINE.sub(lambda match: f"{match.group(1)}{version}{match.group(2)}", text)
    if updated == text:
        return False
    path.write_text(updated)
    return True


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print(f"usage: {argv[0]} VERSION [MANIFEST]", file=sys.stderr)
        return 2
    try:
        version = release_version(argv[1])
    except ValueError as err:
        print(f"::error::{err}")
        return 1
    changed = set_version(Path(argv[2]) if len(argv) == 3 else MANIFEST, version)
    print(f"manifest.json version {'set to' if changed else 'is already'} {version}")

    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as handle:
            handle.write(f"version={version}\nchanged={str(changed).lower()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
