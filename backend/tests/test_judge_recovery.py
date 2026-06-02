"""Phase 4: judge subgraph falls back to deterministic scoring (Spec 21)."""

from __future__ import annotations

from app.agents.base import StructuredResult
from app.agents.judge import JudgeAgent
from app.config import Settings
from app.models.judge import JudgeOutput


class _BadJudgeLLM:
    """Always fails to produce a parseable JudgeOutput."""

    def __init__(self) -> None:
        self.calls = 0

    async def structured(self, system_prompt, user_prompt, schema) -> StructuredResult:
        self.calls += 1
        return StructuredResult(parsed=None, parsing_error="bad json")


async def test_judge_subgraph_falls_back_to_objection_history():
    fake = _BadJudgeLLM()
    judge = JudgeAgent(fake, Settings(use_stub_agents=False, openai_api_key="sk-test"))

    output, trace = await judge.score(
        arc_id="arc_1",
        players=[{"player_id": "p1", "confidence": 5}, {"player_id": "p2", "confidence": 3}],
        starting_confidence=5,
        objection_history=[{"player_id": "p1", "outcome": "sustained", "evidence_id": "e1"}],
        arguments={"p1": {"argument_text": "ignored on fallback", "evidence_citations": ["e1:2"]}},
        valid_evidence_ids={"e1"},
    )

    assert isinstance(output, JudgeOutput)
    assert trace.fallback is True
    assert {s.player_id for s in output.scores} == {"p1", "p2"}
    assert fake.calls == 2  # retried before falling back
