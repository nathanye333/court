import pytest

from app.models.enums import Difficulty
from tests.conftest import play_full_match


async def test_three_arc_match_completes_and_is_consistent(orch, repo):
    ledger, _ = await play_full_match(orch, max_arcs=3, difficulty=Difficulty.medium)

    assert ledger.state.value == "MATCH_COMPLETE"
    assert ledger.status.value == "completed"

    # Every arc was scored.
    assert len(ledger.runtime.arc_results) == 3
    for arc in ledger.case_packet.arc_plan:
        assert arc.arc_id in ledger.runtime.arc_results

    # Ledger internal consistency: confidence never below zero, score events present.
    for p in ledger.players:
        assert p.confidence >= 0
    assert any(e.kind == "arc_score" for e in ledger.ledger.score_events)
    assert any(e.kind == "sustained_objection" for e in ledger.ledger.score_events)


async def test_telemetry_captured_for_agents_and_objections(orch, repo):
    await play_full_match(orch, max_arcs=2)
    kinds = {t["kind"] for t in repo.traces}
    assert any(k.startswith("agent:") for k in kinds)
    assert "objection" in kinds
    assert "state_change" in kinds

    obj_traces = [t for t in repo.traces if t["kind"] == "objection"]
    assert obj_traces
    sample = obj_traces[0]["data"]
    for field in ("statement_index", "evidence_id", "outcome", "confidence_delta", "points_awarded"):
        assert field in sample


async def test_confidence_depletion_forces_arc_loss(orch):
    # Hard difficulty starts with 3 confidence; repeated wrong objections deplete it.
    from app.models.api import ActionRequest, ArgumentRequest, CreateMatchRequest
    from app.models.enums import ActionType

    ledger = await orch.create_match(
        CreateMatchRequest(difficulty=Difficulty.hard, max_arcs=1)
    )
    mid = ledger.match_id
    tokens = {p.player_id: p.token for p in ledger.players}
    await orch.start_match(mid)
    ledger = await orch.get_match(mid)
    active = ledger.runtime.active_player_id

    # Statement 1 has no contradiction; objecting against it with any revealed
    # evidence is wrong. On hard difficulty each wrong/partial objection costs a
    # full point, so three of them deplete the 3-point pool.
    wrong_evidence = ledger.ledger.evidence_pool[0].id

    depleted = False
    for _ in range(3):
        res = await orch.handle_action(
            mid,
            ActionRequest(
                player_id=active,
                action_type=ActionType.object,
                statement_index="1",
                evidence_id=wrong_evidence,
            ),
            tokens[active],
        )
        if res["confidence_remaining"] <= 0:
            depleted = True
            break

    assert depleted
    ledger = await orch.get_match(mid)
    # Player should no longer be the active cross-examiner of the first witness.
    assert ledger.runtime.current_witness_index == 1 or ledger.state.value != "CROSS_EXAMINATION"
