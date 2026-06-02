"""Phase 3: witness testimony + press subgraph retry/fallback and the
``adds_statement`` override (Spec 17.2, 17.3, 21)."""

from __future__ import annotations

from app.agents.base import StructuredResult
from app.agents.case_architect import CaseArchitectAgent, required_contradictions
from app.agents.witness import WitnessAgent
from app.config import Settings
from app.models.enums import Difficulty, PersonaState
from app.models.ledger import Settings as MatchSettings
from app.models.testimony import (
    PressResponseLLM,
    StatementLLM,
    Testimony,
    TestimonyLLM,
    llm_to_testimony,
)


class _SeqWitnessLLM:
    def __init__(self, results: list[StructuredResult]) -> None:
        self._results = results
        self.calls = 0

    async def structured(self, system_prompt, user_prompt, schema) -> StructuredResult:
        result = self._results[min(self.calls, len(self._results) - 1)]
        self.calls += 1
        return result


def _settings() -> Settings:
    return Settings(use_stub_agents=False, openai_api_key="sk-test")


def _to_testimony_llm(testimony: Testimony) -> TestimonyLLM:
    def stmt(s):
        return StatementLLM(
            index=s.index,
            text=s.text,
            pressable=s.pressable,
            contradiction_key=s.contradiction_key,
            press_text=s.press_text,
            adds_statement=stmt(s.adds_statement) if s.adds_statement else None,
        )

    return TestimonyLLM(
        witness_id=testimony.witness_id,
        arc_id=testimony.arc_id,
        statements=[stmt(s) for s in testimony.statements],
        persona_state=testimony.persona_state,
    )


def _fixture():
    ms = MatchSettings(difficulty=Difficulty.easy, max_arcs=1)
    packet = CaseArchitectAgent(None, _settings())._stub(ms)
    profile = packet.witness_profile("w1")
    contradictions = required_contradictions(packet, "arc_1", "w1")
    return profile, contradictions, packet.evidence


def test_testimony_from_llm_unlocks_statements():
    llm = TestimonyLLM(
        witness_id="w1",
        arc_id="arc_1",
        statements=[StatementLLM(index="1", text="I was there.")],
    )
    testimony = llm_to_testimony(llm)
    assert all(s.unlocked for s in testimony.statements)


async def test_testimony_retry_then_valid():
    profile, contradictions, evidence = _fixture()
    valid = WitnessAgent(None, _settings())._stub_testimony(profile, "arc_1", contradictions)
    fake = _SeqWitnessLLM(
        [
            StructuredResult(parsed=TestimonyLLM(witness_id="w1", arc_id="arc_1", statements=[])),
            StructuredResult(parsed=_to_testimony_llm(valid)),
        ]
    )
    witness = WitnessAgent(fake, _settings())

    testimony, trace = await witness.generate_testimony(
        profile, "arc_1", contradictions, evidence
    )

    assert testimony.statements
    assert trace.fallback is False
    assert fake.calls == 2
    for c in contradictions:
        stmt = testimony.find(c.statement_index)
        assert stmt is not None and stmt.contradiction_key == c.evidence_id


async def test_testimony_exhausted_falls_back_to_stub():
    profile, contradictions, evidence = _fixture()
    fake = _SeqWitnessLLM(
        [StructuredResult(parsed=TestimonyLLM(witness_id="w1", arc_id="arc_1", statements=[]))]
    )
    witness = WitnessAgent(fake, _settings())

    testimony, trace = await witness.generate_testimony(
        profile, "arc_1", contradictions, evidence
    )

    assert trace.fallback is True
    assert testimony.statements
    assert fake.calls == 2


async def test_press_falls_back_to_stub_and_honors_adds_statement():
    profile, contradictions, _ = _fixture()
    stub = WitnessAgent(None, _settings())._stub_testimony(profile, "arc_1", contradictions)
    statement = stub.statements[-1]  # the stub configures adds_statement on the last
    assert statement.adds_statement is not None

    fake = _SeqWitnessLLM([StructuredResult(parsed=None, parsing_error="bad")])
    witness = WitnessAgent(fake, _settings())

    response, trace = await witness.press(profile, statement, PersonaState.calm)

    assert trace.fallback is True
    assert response.press_text
    assert response.new_statement == statement.adds_statement


async def test_press_llm_path_applies_adds_statement_override():
    profile, contradictions, _ = _fixture()
    stub = WitnessAgent(None, _settings())._stub_testimony(profile, "arc_1", contradictions)
    statement = stub.statements[-1]

    # The model returns no new statement; the configured override must still win.
    fake = _SeqWitnessLLM(
        [
            StructuredResult(
                parsed=PressResponseLLM(
                    press_text="I stand by what I said.",
                    new_statement=None,
                    witness_state=PersonaState.nervous,
                )
            )
        ]
    )
    witness = WitnessAgent(fake, _settings())

    response, trace = await witness.press(profile, statement, PersonaState.calm)

    assert trace.fallback is False
    assert response.new_statement == statement.adds_statement
