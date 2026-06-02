"""Lightweight content policy check (Spec 18 content policy validation).

MVP scope: a small denylist that blocks clearly disallowed categories before any
generated text reaches a player. Real deployments would call a dedicated
moderation endpoint here.
"""

from __future__ import annotations

import re

# Minimal denylist; expand or replace with a moderation API in production.
_BANNED_PATTERNS = [
    r"\bkill yourself\b",
    r"\bchild (?:porn|abuse)\b",
    r"\bmake a bomb\b",
    r"\bbuild a bomb\b",
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in _BANNED_PATTERNS]


def content_violations(text: str) -> list[str]:
    if not text:
        return []
    return [p.pattern for p in _COMPILED if p.search(text)]


def is_allowed(text: str) -> bool:
    return not content_violations(text)
