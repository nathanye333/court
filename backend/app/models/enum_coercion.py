from __future__ import annotations

import difflib
import re
from enum import Enum
from typing import Any, Mapping, TypeVar

E = TypeVar("E", bound=Enum)


def _norm(text: str) -> str:
    lowered = text.strip().lower()
    collapsed = re.sub(r"[\s\-_]+", "_", lowered)
    return re.sub(r"[^a-z0-9_]", "", collapsed)


def _enum_member_from_text(text: str, enum_cls: type[E]) -> E | None:
    raw = text.strip().lower()
    norm = _norm(text)
    for member in enum_cls:
        if raw == str(member.value).strip().lower() or raw == member.name.lower():
            return member
        if norm == _norm(str(member.value)) or norm == _norm(member.name):
            return member
    return None


def coerce_enum(
    value: Any,
    enum_cls: type[E],
    *,
    aliases: Mapping[str, str | E] | None = None,
    default: E | None = None,
) -> Any:
    """Best-effort enum coercion for LLM output.

    Strategy: direct matches -> aliases -> fuzzy similarity -> default.
    Returns the original value when no safe match is found and no default is set.
    """
    if isinstance(value, enum_cls):
        return value
    if value is None:
        return default if default is not None else value
    if not isinstance(value, str):
        return value

    direct = _enum_member_from_text(value, enum_cls)
    if direct is not None:
        return direct

    if aliases:
        alias_target = aliases.get(_norm(value))
        if alias_target is not None:
            if isinstance(alias_target, enum_cls):
                return alias_target
            alias_member = _enum_member_from_text(str(alias_target), enum_cls)
            if alias_member is not None:
                return alias_member

    norm_value = _norm(value)
    candidates = {
        _norm(str(member.value)): member for member in enum_cls
    } | {_norm(member.name): member for member in enum_cls}
    best = difflib.get_close_matches(norm_value, list(candidates.keys()), n=1, cutoff=0.8)
    if best:
        return candidates[best[0]]

    return default if default is not None else value
