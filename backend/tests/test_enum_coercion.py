from app.models.case import CasePacket
from app.models.enums import CalledBy, JudgeDecision, PersonaState, WitnessRole
from app.models.judge import JudgeOutput
from app.models.testimony import PressResponse, Testimony


def test_testimony_persona_state_coercion():
    testimony = Testimony.model_validate(
        {
            "witness_id": "w1",
            "arc_id": "arc_1",
            "persona_state": "defensive",
            "statements": [{"index": 1, "text": "I was there."}],
        }
    )
    assert testimony.persona_state == PersonaState.hostile


def test_press_response_witness_state_coercion():
    response = PressResponse.model_validate(
        {
            "press_text": "That is all I recall.",
            "witness_state": "evasive",
        }
    )
    assert response.witness_state == PersonaState.nervous


def test_case_packet_enum_coercion():
    packet = CasePacket.model_validate(
        {
            "title": "Case",
            "premise": "Premise",
            "cast": [
                {
                    "character_id": "w1",
                    "name": "Alex",
                    "role": "prosecution",
                    "profile": {
                        "character_id": "w1",
                        "name": "Alex",
                        "called_by": "state",
                    },
                }
            ],
            "evidence": [{"id": "e1", "owner_side": "defence"}],
            "contradiction_map": [
                {
                    "arc_id": "arc_1",
                    "witness_id": "w1",
                    "statement_index": 2,
                    "evidence_id": "e1",
                    "exploitable_by": "prosecutor",
                }
            ],
        }
    )
    assert packet.cast[0].role == WitnessRole.prosecution_witness
    assert packet.cast[0].profile.called_by == CalledBy.prosecution
    assert packet.evidence[0].owner_side == CalledBy.defense
    assert packet.contradiction_map[0].exploitable_by == CalledBy.prosecution


def test_judge_output_decision_coercion():
    output = JudgeOutput.model_validate({"decision": "player one"})
    assert output.decision == JudgeDecision.player_1
