from app.agents.case_architect import CaseArchitectAgent, required_contradictions
from app.agents.judge import score_deterministic
from app.agents.witness import WitnessAgent
from app.models.case import CasePacket
from app.models.enums import Difficulty
from app.models.judge import JudgeOutput
from app.models.ledger import Settings
from app.models.testimony import Testimony


async def test_case_architect_contract():
    arch = CaseArchitectAgent(None, None)
    packet, trace = await arch.generate(Settings(difficulty=Difficulty.medium, max_arcs=2))
    assert isinstance(packet, CasePacket)
    assert len(packet.arc_plan) == 2
    assert packet.contradiction_map
    assert trace.agent == "case_architect"
    # Each contradiction references existing evidence.
    ev_ids = {e.id for e in packet.evidence}
    assert all(c.evidence_id in ev_ids for c in packet.contradiction_map)


def test_normalize_statement_indices():
    from app.models.testimony import Statement

    testimony = Testimony(
        witness_id="w1",
        arc_id="arc_1",
        statements=[
            Statement(index="1", text="first"),
            Statement(index="1", text="second"),
            Statement(index="1", text="third"),
        ],
    )
    WitnessAgent._normalize_statement_indices(testimony)
    assert [s.index for s in testimony.statements] == ["1", "2", "3"]


async def test_witness_testimony_contract():
    arch = CaseArchitectAgent(None, None)
    packet, _ = await arch.generate(Settings(difficulty=Difficulty.hard, max_arcs=1))
    witness = WitnessAgent(None, None)
    contradictions = required_contradictions(packet, "arc_1", "w1")
    testimony, trace = await witness.generate_testimony(
        packet.witness_profile("w1"), "arc_1", contradictions, packet.evidence
    )
    assert isinstance(testimony, Testimony)
    assert 5 <= len(testimony.statements) <= 10
    # Keys land on exactly the architect-assigned indices.
    for c in contradictions:
        stmt = testimony.find(c.statement_index)
        assert stmt is not None and stmt.contradiction_key == c.evidence_id


async def test_witness_press_contract():
    arch = CaseArchitectAgent(None, None)
    packet, _ = await arch.generate(Settings(difficulty=Difficulty.easy, max_arcs=1))
    witness = WitnessAgent(None, None)
    testimony, _ = await witness.generate_testimony(
        packet.witness_profile("w1"),
        "arc_1",
        required_contradictions(packet, "arc_1", "w1"),
        packet.evidence,
    )
    from app.models.enums import PersonaState

    response, _ = await witness.press(
        packet.witness_profile("w1"), testimony.statements[-1], PersonaState.calm
    )
    assert response.press_text


def test_judge_output_contract():
    out = score_deterministic(
        arc_id="arc_1",
        players=[{"player_id": "p1", "confidence": 5}, {"player_id": "p2", "confidence": 3}],
        starting_confidence=5,
        objection_history=[{"player_id": "p1", "outcome": "sustained", "evidence_id": "e1"}],
        arguments={"p1": {"argument_text": "x", "evidence_citations": ["e1:2"]}},
        valid_evidence_ids={"e1"},
    )
    assert isinstance(out, JudgeOutput)
    assert {s.player_id for s in out.scores} == {"p1", "p2"}
    assert out.decision.value in {"player_1", "player_2", "draw", "no_decision"}
