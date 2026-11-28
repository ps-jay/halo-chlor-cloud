"""A small JSON-with-comments loader for .github/renovate.jsonc."""

from __future__ import annotations

import json
import re
from pathlib import Path

# Matches a JSON string (kept) or a // or /* */ comment (dropped).
_JSONC_TOKEN = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)


def load_jsonc(path: Path) -> dict:
    text = _JSONC_TOKEN.sub(lambda match: match.group(1) or "", path.read_text())
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
