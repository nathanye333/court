"""Client-facing serialization.

Every function here builds plain dicts that EXCLUDE server-side-only data:
the Contradiction Map, statement `contradiction_key` / `adds_statement` /
`press_text`, evidence `linked_contradiction`, and player tokens.

This is the single chokepoint that enforces Spec Section 19 / AC-5.
"""

from __future__ import annotations

from typing import Any

from .case import CasePacket, EvidenceItem
from .enums import EvidenceLifecycle
from .ledger import CaseLedger
from .testimony import Statement

# Evidence in these lifecycle states is hidden from players entirely.
_HIDDEN_EVIDENCE_STATES = {EvidenceLifecycle.hidden}


def client_statement(statement: Statement) -> dict[str, Any]:
    return {
        "index": statement.index,
        "text": statement.text,
        "pressable": statement.pressable,
    }


def client_statements(statements: list[Statement]) -> list[dict[str, Any]]:
    return [client_statement(s) for s in statements if s.unlocked]


def client_evidence(evidence: EvidenceItem) -> dict[str, Any]:
    return {
        "id": evidence.id,
        "type": evidence.type,
        "summary": evidence.summary,
        "lifecycle": evidence.lifecycle.value,
        "owner_side": evidence.owner_side.value if evidence.owner_side else None,
    }


def client_evidence_pool(evidence: list[EvidenceItem]) -> list[dict[str, Any]]:
    return [
        client_evidence(e)
        for e in evidence
        if e.lifecycle not in _HIDDEN_EVIDENCE_STATES
    ]


def client_case_summary(packet: CasePacket) -> dict[str, Any]:
    return {
        "title": packet.title,
        "premise": packet.premise,
        "tone": packet.tone,
        "cast": [
            {"character_id": m.character_id, "name": m.name, "role": m.role.value}
            for m in packet.cast
        ],
        "arc_plan": [
            {"arc_id": a.arc_id, "focus": a.focus} for a in packet.arc_plan
        ],
    }


def client_match_view(ledger: CaseLedger, recent_events_limit: int = 12) -> dict[str, Any]:
    confidence = {p.player_id: p.confidence for p in ledger.players}

    recent = [
        {"kind": e.kind, "arc_id": e.arc_id, "payload": e.payload, "timestamp": e.timestamp}
        for e in ledger.transcript[-recent_events_limit:]
    ]

    arc = ledger.current_arc()
    current_witness_id = None
    if arc and ledger.runtime.arc_open and arc.witness_ids:
        idx = min(ledger.runtime.current_witness_index, len(arc.witness_ids) - 1)
        current_witness_id = arc.witness_ids[idx]

    ledger_view: dict[str, Any] = {
        "match_id": ledger.match_id,
        "status": ledger.status.value,
        "current_arc_id": arc.arc_id if arc else None,
        "current_witness_id": current_witness_id,
        "active_player_id": ledger.runtime.active_player_id,
        "players": [
            {"player_id": p.player_id, "role": p.role.value, "confidence": p.confidence}
            for p in ledger.players
        ],
        "evidence_pool": (
            client_evidence_pool(ledger.ledger.evidence_pool) if ledger.case_packet else []
        ),
        "score_events": [
            {
                "player_id": s.player_id,
                "arc_id": s.arc_id,
                "kind": s.kind,
                "points": s.points,
            }
            for s in ledger.ledger.score_events
        ],
    }
    if ledger.case_packet:
        ledger_view["case_summary"] = client_case_summary(ledger.case_packet)

    arc_results = {
        arc_id: result.model_dump() for arc_id, result in ledger.runtime.arc_results.items()
    }

    return {
        "state": ledger.state.value,
        "status": ledger.status.value,
        "ledger_view": ledger_view,
        "recent_events": recent,
        "confidence": confidence,
        "arc_results": arc_results,
    }
