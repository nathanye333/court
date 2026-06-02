import pytest

from app.agents.case_architect import CaseArchitectAgent, required_contradictions
from app.agents.witness import WitnessAgent
from app.models.enums import Difficulty
from app.models.ledger import Settings
from app.orchestrator.balance import check_arc_balance
from app.validation.pipeline import validate_case_packet


@pytest.mark.parametrize(
    "difficulty", [Difficulty.easy, Difficulty.medium, Difficulty.hard]
)
async def test_every_arc_has_contradiction_for_both_sides(difficulty):
    arch = CaseArchitectAgent(None, None)
    witness = WitnessAgent(None, None)
    packet, _ = await arch.generate(
        Settings(difficulty=difficulty, max_arcs=3)
    )

    assert validate_case_packet(packet).ok

    for arc in packet.arc_plan:
        testimonies = {}
        for wid in arc.witness_ids:
            t, _ = await witness.generate_testimony(
                packet.witness_profile(wid),
                arc.arc_id,
                required_contradictions(packet, arc.arc_id, wid),
                packet.evidence,
            )
            testimonies[wid] = t
        revealed = {e.id for e in packet.evidence if e.reveal_arc == arc.arc_id}
        report = check_arc_balance(packet, arc.arc_id, testimonies, revealed)
        assert report.ok, report.reasons
        assert report.exploitable_by_prosecution
        assert report.exploitable_by_defense
