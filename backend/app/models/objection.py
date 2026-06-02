from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from .enums import ObjectionOutcome, PersonaState


class ObjectionResolution(BaseModel):
    """Objection Resolution (Spec 11.3 `resolution` object)."""

    outcome: ObjectionOutcome
    reason: str = ""
    confidence_delta: float = 0.0
    points_awarded: int = 0
    witness_state_change: Optional[PersonaState] = None
    new_statements_unlocked: list[str] = Field(default_factory=list)
    evidence_revealed: Optional[str] = None
