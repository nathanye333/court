"""Deterministic objection resolution (Spec 7.3, 29).

This is a PURE function with no AI call: an objection is sustained iff the presented
evidence id equals the targeted statement's hidden `contradiction_key`. Correct
evidence against the wrong statement yields a reduced (partial) penalty.
"""

from __future__ import annotations

from ..models.enums import Difficulty, ObjectionOutcome, PersonaState
from ..models.objection import ObjectionResolution
from ..models.testimony import Testimony

# Points awarded for a sustained objection, by difficulty (harder = more reward).
SUSTAINED_POINTS = {Difficulty.easy: 15, Difficulty.medium: 20, Difficulty.hard: 30}
# Full penalty is one Confidence Point (Spec 7.4). Partial penalty is half at medium.
FULL_PENALTY = 1.0
PARTIAL_PENALTY = {Difficulty.easy: 0.5, Difficulty.medium: 0.5, Difficulty.hard: 1.0}


def resolve_objection(
    testimony: Testimony,
    statement_index: str,
    evidence_id: str,
    difficulty: Difficulty,
) -> ObjectionResolution:
    statement = testimony.find(statement_index)

    # The targeted statement actually carries this evidence as its contradiction.
    if statement is not None and statement.contradiction_key == evidence_id:
        return ObjectionResolution(
            outcome=ObjectionOutcome.sustained,
            reason="The evidence directly contradicts this statement. OBJECTION sustained!",
            confidence_delta=0.0,
            points_awarded=SUSTAINED_POINTS[difficulty],
            witness_state_change=PersonaState.shaken,
        )

    # Right evidence, wrong statement: the evidence contradicts a DIFFERENT statement.
    contradicts_other = any(
        s.contradiction_key == evidence_id and s.index != str(statement_index)
        for s in _flatten(testimony)
    )
    if contradicts_other:
        return ObjectionResolution(
            outcome=ObjectionOutcome.partial,
            reason="That evidence is relevant, but not to this particular statement.",
            confidence_delta=-PARTIAL_PENALTY[difficulty],
            points_awarded=0,
        )

    # Wrong evidence / no contradiction.
    return ObjectionResolution(
        outcome=ObjectionOutcome.overruled,
        reason="That evidence does not appear to be relevant to this claim. OVERRULED.",
        confidence_delta=-FULL_PENALTY,
        points_awarded=0,
    )


def _flatten(testimony: Testimony):
    for s in testimony.statements:
        yield s
        if s.adds_statement is not None:
            yield s.adds_statement
