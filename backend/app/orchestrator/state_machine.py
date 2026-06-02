"""Match state machine (Spec 12).

Encodes legal transitions. The orchestrator checks `can_transition` before every
state change so illegal sequences fail closed.
"""

from __future__ import annotations

from ..models.enums import MatchState

S = MatchState

_TRANSITIONS: dict[MatchState, set[MatchState]] = {
    S.CREATED: {S.CASE_GENERATED, S.ABORTED, S.PAUSED},
    S.CASE_GENERATED: {S.ARC_ACTIVE, S.ABORTED, S.PAUSED},
    S.ARC_ACTIVE: {S.TESTIMONY_DELIVERY, S.ABORTED, S.PAUSED},
    S.TESTIMONY_DELIVERY: {S.CROSS_EXAMINATION, S.ABORTED, S.PAUSED},
    S.CROSS_EXAMINATION: {
        S.OBJECT_PENDING,
        S.PRESS_RESPONSE,
        S.ARGUMENT_REVIEW,
        S.CONFIDENCE_DEPLETED,
        S.ABORTED,
        S.PAUSED,
    },
    S.OBJECT_PENDING: {S.CROSS_EXAMINATION, S.CONFIDENCE_DEPLETED, S.ABORTED, S.PAUSED},
    S.PRESS_RESPONSE: {S.CROSS_EXAMINATION, S.ABORTED, S.PAUSED},
    S.CONFIDENCE_DEPLETED: {S.ARGUMENT_REVIEW, S.ARC_RESOLVED, S.ABORTED, S.PAUSED},
    S.ARGUMENT_REVIEW: {S.ARC_RESOLVED, S.ABORTED, S.PAUSED},
    S.ARC_RESOLVED: {S.ARC_ACTIVE, S.MATCH_COMPLETE, S.ABORTED, S.PAUSED},
    S.MATCH_COMPLETE: set(),
    S.PAUSED: set(S),  # may resume to any prior state
    S.ABORTED: set(),
}


def can_transition(current: MatchState, target: MatchState) -> bool:
    if current == S.PAUSED:
        return True
    return target in _TRANSITIONS.get(current, set())


class IllegalTransition(Exception):
    pass
