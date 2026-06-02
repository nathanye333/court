from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator

from .enum_coercion import coerce_enum
from .enums import JudgeDecision

_JUDGE_DECISION_ALIASES = {
    "player_one": "player_1",
    "player_1_wins": "player_1",
    "p1": "player_1",
    "player_two": "player_2",
    "player_2_wins": "player_2",
    "p2": "player_2",
    "tie": "draw",
    "tied": "draw",
    "none": "no_decision",
    "no_decision": "no_decision",
}


class PlayerScore(BaseModel):
    player_id: str
    successful_objections: float = 0.0
    evidence_citation_quality: float = 0.0
    closing_argument_strength: float = 0.0
    contradiction_exploitation: float = 0.0
    confidence_remaining_bonus: float = 0.0
    penalties_incurred: float = 0.0
    total: float = 0.0


class ObjectionSummary(BaseModel):
    player_id: str
    sustained: int = 0
    overruled: int = 0
    partial: int = 0


class JudgeOutput(BaseModel):
    """Judge Output Schema (Spec 11.5)."""

    decision: JudgeDecision = JudgeDecision.no_decision
    scores: list[PlayerScore] = Field(default_factory=list)
    rationale: str = ""
    objection_summary: list[ObjectionSummary] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    confidence: float = 0.0

    @field_validator("decision", mode="before")
    @classmethod
    def _coerce_decision(cls, v: Optional[str]) -> JudgeDecision:
        return coerce_enum(
            v,
            JudgeDecision,
            aliases=_JUDGE_DECISION_ALIASES,
            default=JudgeDecision.no_decision,
        )
