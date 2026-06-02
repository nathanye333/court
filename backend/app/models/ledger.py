from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from .case import CasePacket, EvidenceItem
from .enums import (
    Difficulty,
    JudgeStyle,
    MatchState,
    MatchStatus,
    PersonaState,
    PlayerRole,
)
from .judge import JudgeOutput
from .testimony import Testimony


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Settings(BaseModel):
    theme: str = "corporate mystery"
    difficulty: Difficulty = Difficulty.medium
    max_arcs: int = 3
    judge_style: JudgeStyle = JudgeStyle.balanced
    starting_confidence: int = 5


class Player(BaseModel):
    player_id: str
    role: PlayerRole
    confidence: float = 5.0
    # Opaque token a client must present to act as this player.
    token: str = ""


class ScoreEvent(BaseModel):
    player_id: str
    arc_id: str
    kind: str  # e.g. "sustained_objection", "arc_score"
    points: float = 0.0
    statement_index: Optional[str] = None
    evidence_id: Optional[str] = None
    timestamp: str = Field(default_factory=_now)


class ConfidenceLogEntry(BaseModel):
    player_id: str
    arc_id: str
    delta: float
    reason: str = ""
    resulting_confidence: float = 0.0
    timestamp: str = Field(default_factory=_now)


class ArgumentSubmission(BaseModel):
    player_id: str
    argument_text: str = ""
    evidence_citations: list[str] = Field(default_factory=list)
    submitted_at: str = Field(default_factory=_now)


class TranscriptEvent(BaseModel):
    kind: str
    arc_id: Optional[str] = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = Field(default_factory=_now)


class LedgerData(BaseModel):
    facts_known: list[dict[str, Any]] = Field(default_factory=list)
    claims_made: list[dict[str, Any]] = Field(default_factory=list)
    contradictions_revealed: list[dict[str, Any]] = Field(default_factory=list)
    evidence_pool: list[EvidenceItem] = Field(default_factory=list)
    score_events: list[ScoreEvent] = Field(default_factory=list)
    confidence_log: list[ConfidenceLogEntry] = Field(default_factory=list)


class RuntimeState(BaseModel):
    """Non-spec bookkeeping the orchestrator needs across turns."""

    current_arc_index: int = 0
    current_witness_index: int = 0
    active_player_id: Optional[str] = None
    # Keyed by "{arc_id}:{witness_id}" -> full testimony (with hidden fields).
    testimonies: dict[str, Testimony] = Field(default_factory=dict)
    witness_states: dict[str, PersonaState] = Field(default_factory=dict)
    # arc_id -> player_id -> submission
    arguments: dict[str, dict[str, ArgumentSubmission]] = Field(default_factory=dict)
    # arc_id -> judge output
    arc_results: dict[str, JudgeOutput] = Field(default_factory=dict)
    arc_open: bool = False


class CaseLedger(BaseModel):
    """The authoritative match document (Spec 11.1). Persisted as a single row."""

    match_id: str
    status: MatchStatus = MatchStatus.created
    state: MatchState = MatchState.CREATED
    settings: Settings = Field(default_factory=Settings)
    players: list[Player] = Field(default_factory=list)
    case_packet: Optional[CasePacket] = None
    ledger: LedgerData = Field(default_factory=LedgerData)
    runtime: RuntimeState = Field(default_factory=RuntimeState)
    transcript: list[TranscriptEvent] = Field(default_factory=list)
    telemetry_refs: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    # --- convenience accessors ---

    def player(self, player_id: str) -> Optional[Player]:
        for p in self.players:
            if p.player_id == player_id:
                return p
        return None

    def player_by_role(self, role: PlayerRole) -> Optional[Player]:
        for p in self.players:
            if p.role == role:
                return p
        return None

    def current_arc(self):
        if not self.case_packet:
            return None
        plan = self.case_packet.arc_plan
        idx = self.runtime.current_arc_index
        if 0 <= idx < len(plan):
            return plan[idx]
        return None

    def testimony_key(self, arc_id: str, witness_id: str) -> str:
        return f"{arc_id}:{witness_id}"

    def add_transcript(self, kind: str, arc_id: Optional[str] = None, **payload: Any) -> None:
        self.transcript.append(TranscriptEvent(kind=kind, arc_id=arc_id, payload=payload))

    def touch(self) -> None:
        self.updated_at = _now()
