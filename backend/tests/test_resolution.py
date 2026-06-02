from app.models.enums import Difficulty, ObjectionOutcome
from app.models.testimony import Statement, Testimony
from app.orchestrator.resolution import resolve_objection


def _testimony() -> Testimony:
    return Testimony(
        witness_id="w1",
        arc_id="arc_1",
        statements=[
            Statement(index="1", text="A", contradiction_key=None),
            Statement(index="2", text="B", contradiction_key="e2"),
            Statement(index="3", text="C", contradiction_key=None),
        ],
    )


def test_correct_pairing_is_sustained():
    res = resolve_objection(_testimony(), "2", "e2", Difficulty.medium)
    assert res.outcome == ObjectionOutcome.sustained
    assert res.points_awarded > 0
    assert res.confidence_delta == 0.0


def test_wrong_evidence_is_overruled():
    res = resolve_objection(_testimony(), "2", "e_nonexistent", Difficulty.medium)
    assert res.outcome == ObjectionOutcome.overruled
    assert res.confidence_delta == -1.0


def test_right_evidence_wrong_statement_is_partial():
    res = resolve_objection(_testimony(), "1", "e2", Difficulty.medium)
    assert res.outcome == ObjectionOutcome.partial
    assert res.confidence_delta == -0.5


def test_hard_partial_costs_full_point():
    res = resolve_objection(_testimony(), "1", "e2", Difficulty.hard)
    assert res.outcome == ObjectionOutcome.partial
    assert res.confidence_delta == -1.0
