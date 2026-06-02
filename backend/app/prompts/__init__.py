"""Versioned, server-side prompt templates (Spec Section 17).

Each template lives in a `name.vN.txt` file. `load_prompt(name)` returns the
highest-version template and its version string so telemetry can record exactly
which prompt produced each output.
"""

from __future__ import annotations

import re
from pathlib import Path

_PROMPT_DIR = Path(__file__).parent
_VERSION_RE = re.compile(r"^(?P<name>.+)\.v(?P<ver>\d+)\.txt$")


def render_prompt(template: str, **values: object) -> str:
    """Substitute ``[[key]]`` placeholders. Uses a non-brace delimiter so the
    literal JSON braces in templates are left untouched (unlike str.format)."""
    out = template
    for key, value in values.items():
        out = out.replace(f"[[{key}]]", str(value))
    return out


def load_prompt(name: str) -> tuple[str, str]:
    best: tuple[int, Path] | None = None
    for path in _PROMPT_DIR.glob(f"{name}.v*.txt"):
        m = _VERSION_RE.match(path.name)
        if not m or m.group("name") != name:
            continue
        ver = int(m.group("ver"))
        if best is None or ver > best[0]:
            best = (ver, path)
    if best is None:
        raise FileNotFoundError(f"No prompt template found for '{name}'")
    return best[1].read_text(encoding="utf-8"), f"v{best[0]}"
