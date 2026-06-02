"""Scoring + Confidence engine (Spec 9.9, 7.4).

Tracks Confidence Points per player per arc and records score / confidence events
in the ledger. Mutates the ledger in place; the orchestrator persists afterward.
"""

from __future__ import annotations

from ..models.enums import Difficulty
from ..models.ledger import CaseLedger, ConfidenceLogEntry, ScoreEvent
from ..models.objection import ObjectionResolution

STARTING_CONFIDENCE = {Difficulty.easy: 7, Difficulty.medium: 5, Difficulty.hard: 3}


def starting_confidence(difficulty: Difficulty) -> int:
    return STARTING_CONFIDENCE[difficulty]


def reset_confidence_for_arc(ledger: CaseLedger) -> None:
    """Confidence does not carry over between arcs (Spec 7.4)."""
    start = ledger.settings.starting_confidence
    for p in ledger.players:
        p.confidence = float(start)


def apply_resolution(
    ledger: CaseLedger,
    player_id: str,
    arc_id: str,
    statement_index: str,
    evidence_id: str,
    resolution: ObjectionResolution,
) -> None:
    player = ledger.player(player_id)
    if player is None:
        return

    if resolution.points_awarded:
        ledger.ledger.score_events.append(
            ScoreEvent(
                player_id=player_id,
                arc_id=arc_id,
                kind="sustained_objection",
                points=float(resolution.points_awarded),
                statement_index=statement_index,
                evidence_id=evidence_id,
            )
        )

    if resolution.confidence_delta:
        player.confidence = round(player.confidence + resolution.confidence_delta, 2)
        ledger.ledger.confidence_log.append(
            ConfidenceLogEntry(
                player_id=player_id,
                arc_id=arc_id,
                delta=resolution.confidence_delta,
                reason=resolution.outcome.value,
                resulting_confidence=player.confidence,
            )
        )


def total_points(ledger: CaseLedger, player_id: str, arc_id: str | None = None) -> float:
    return sum(
        e.points
        for e in ledger.ledger.score_events
        if e.player_id == player_id and (arc_id is None or e.arc_id == arc_id)
    )


def is_depleted(ledger: CaseLedger, player_id: str) -> bool:
    player = ledger.player(player_id)
    return player is not None and player.confidence <= 0
