import pytest

from app.agents.base import LLMError, StructuredResult
from app.config import Settings
from app.models.api import CreateMatchRequest
from app.models.testimony import TestimonyLLM
from app.orchestrator.orchestrator import Orchestrator
from app.store.repository import InMemoryRepository


class _BadWitnessLLM:
    """Returns malformed (empty) testimony for witnesses so the subgraph must fall
    back to the deterministic stub (Spec 21)."""

    async def structured(self, system_prompt: str, user_prompt: str, schema) -> StructuredResult:
        return StructuredResult(parsed=TestimonyLLM(witness_id="w1", arc_id="arc_1", statements=[]))


async def test_malformed_witness_output_falls_back_to_valid_testimony():
    settings = Settings(use_stub_agents=True, use_supabase=False)
    repo = InMemoryRepository()

    # Build the case with the stub architect.
    stub_orch = Orchestrator(repo, settings, None)
    ledger = await stub_orch.create_match(CreateMatchRequest(max_arcs=1))
    await stub_orch.start_match(ledger.match_id)
    ledger = await stub_orch.get_match(ledger.match_id)

    # Now a witness agent whose LLM always returns malformed testimony.
    bad_orch = Orchestrator(repo, settings, _BadWitnessLLM())
    revealed_ids = {e.id for e in ledger.ledger.evidence_pool}
    testimony = await bad_orch._generate_validated_testimony(
        ledger, "arc_1", "w1", revealed_ids
    )

    # The fallback produced a valid testimony with the required contradiction keys.
    assert testimony.statements
    contradictions = [
        c for c in ledger.case_packet.contradiction_map if c.witness_id == "w1"
    ]
    for c in contradictions:
        stmt = testimony.find(c.statement_index)
        assert stmt is not None and stmt.contradiction_key == c.evidence_id

    # A fallback trace was recorded.
    assert any(
        t["kind"] == "agent:witness_testimony" and t["data"].get("fallback")
        for t in repo.traces
    )


async def test_judge_failure_falls_back_to_objection_history(orch, monkeypatch):
    async def _boom(*args, **kwargs):
        raise LLMError("judge exploded")

    monkeypatch.setattr(orch._judge, "score", _boom)

    from tests.conftest import play_full_match

    ledger, _ = await play_full_match(orch, max_arcs=1)
    assert ledger.state.value == "MATCH_COMPLETE"
    # Arc still resolved via the fallback scorer.
    assert ledger.runtime.arc_results
    assert any(
        t["kind"] == "agent:judge" and t["data"].get("fallback") for t in orch._repo.traces
    )
