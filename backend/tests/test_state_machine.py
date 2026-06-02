from app.models.enums import MatchState as S
from app.orchestrator.state_machine import can_transition


def test_legal_happy_path():
    assert can_transition(S.CREATED, S.CASE_GENERATED)
    assert can_transition(S.CASE_GENERATED, S.ARC_ACTIVE)
    assert can_transition(S.ARC_ACTIVE, S.TESTIMONY_DELIVERY)
    assert can_transition(S.TESTIMONY_DELIVERY, S.CROSS_EXAMINATION)
    assert can_transition(S.CROSS_EXAMINATION, S.OBJECT_PENDING)
    assert can_transition(S.CROSS_EXAMINATION, S.ARGUMENT_REVIEW)
    assert can_transition(S.ARGUMENT_REVIEW, S.ARC_RESOLVED)
    assert can_transition(S.ARC_RESOLVED, S.MATCH_COMPLETE)
    assert can_transition(S.ARC_RESOLVED, S.ARC_ACTIVE)


def test_illegal_transitions_blocked():
    assert not can_transition(S.CREATED, S.CROSS_EXAMINATION)
    assert not can_transition(S.MATCH_COMPLETE, S.ARC_ACTIVE)
    assert not can_transition(S.TESTIMONY_DELIVERY, S.ARC_RESOLVED)


def test_confidence_depleted_reachable_from_cross():
    assert can_transition(S.CROSS_EXAMINATION, S.CONFIDENCE_DEPLETED)
    assert can_transition(S.CONFIDENCE_DEPLETED, S.ARGUMENT_REVIEW)


def test_paused_can_resume_anywhere():
    assert can_transition(S.PAUSED, S.CROSS_EXAMINATION)
    assert can_transition(S.PAUSED, S.ARC_RESOLVED)
