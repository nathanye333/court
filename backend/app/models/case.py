from __future__ import annotations

from typing import Optional, Union

from pydantic import BaseModel, Field, field_validator

from .enum_coercion import coerce_enum
from .enums import CalledBy, EvidenceLifecycle, WitnessRole

_CALLED_BY_ALIASES = {
    "plaintiff": "prosecution",
    "prosecutor": "prosecution",
    "prosecutors": "prosecution",
    "state": "prosecution",
    "defendant": "defense",
    "defence": "defense",
    "respondent": "defense",
}

_WITNESS_ROLE_ALIASES = {
    "prosecution": "prosecution_witness",
    "state": "prosecution_witness",
    "state_witness": "prosecution_witness",
    "defense": "defense_witness",
    "defence": "defense_witness",
    "defendant": "defense_witness",
}


class WitnessPersona(BaseModel):
    temperament: str = "calm"
    bias: str = "none"
    truth_style: str = "uncertain"


class ContradictionDensity(BaseModel):
    min: int = 1
    max: int = 3
    difficulty_scale: bool = True


class WitnessProfile(BaseModel):
    """Witness Profile Schema (Spec 11.4)."""

    character_id: str
    name: str
    called_by: CalledBy
    persona: WitnessPersona = Field(default_factory=WitnessPersona)
    knowledge_scope: list[str] = Field(default_factory=list)
    hard_constraints: list[str] = Field(default_factory=list)
    soft_goals: list[str] = Field(default_factory=list)
    contradiction_density: ContradictionDensity = Field(default_factory=ContradictionDensity)

    @field_validator("called_by", mode="before")
    @classmethod
    def _coerce_called_by(cls, v: Optional[str]) -> CalledBy:
        return coerce_enum(v, CalledBy, aliases=_CALLED_BY_ALIASES)


class CastMember(BaseModel):
    character_id: str
    name: str
    role: WitnessRole
    profile: WitnessProfile

    @field_validator("role", mode="before")
    @classmethod
    def _coerce_role(cls, v: Optional[str]) -> WitnessRole:
        return coerce_enum(v, WitnessRole, aliases=_WITNESS_ROLE_ALIASES)


class ArcPlanEntry(BaseModel):
    arc_id: str
    focus: str = ""
    witness_ids: list[str] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    """An evidence packet (Spec 15). `linked_contradiction` is hidden, server-side only."""

    id: str
    type: str = "document"
    summary: str = ""
    lifecycle: EvidenceLifecycle = EvidenceLifecycle.seeded
    reveal_arc: Optional[str] = None
    owner_side: Optional[CalledBy] = None

    # Hidden, server-side only.
    linked_contradiction: Optional[str] = None

    @field_validator("owner_side", mode="before")
    @classmethod
    def _coerce_owner_side(cls, v: Optional[str]) -> Optional[CalledBy]:
        if v is None:
            return None
        return coerce_enum(v, CalledBy, aliases=_CALLED_BY_ALIASES)


class ContradictionMapEntry(BaseModel):
    """A single hidden contradiction pairing (Spec 11.1). Server-side only."""

    arc_id: str
    witness_id: str
    statement_index: str
    evidence_id: str
    exploitable_by: CalledBy
    description: str = ""

    @field_validator("statement_index", mode="before")
    @classmethod
    def _coerce_statement_index(cls, v: Union[int, str]) -> str:
        return str(v)

    @field_validator("exploitable_by", mode="before")
    @classmethod
    def _coerce_exploitable_by(cls, v: Optional[str]) -> CalledBy:
        return coerce_enum(v, CalledBy, aliases=_CALLED_BY_ALIASES)


class CasePacket(BaseModel):
    """Case Packet (Spec 11.1 case_packet). Contains the hidden Contradiction Map."""

    title: str
    premise: str
    tone: str = ""
    arc_plan: list[ArcPlanEntry] = Field(default_factory=list)
    cast: list[CastMember] = Field(default_factory=list)
    seed_evidence_ids: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    balance_notes: str = ""
    hidden_tensions: list[str] = Field(default_factory=list)

    # Hidden, server-side only.
    contradiction_map: list[ContradictionMapEntry] = Field(default_factory=list)

    def witness_profile(self, witness_id: str) -> Optional[WitnessProfile]:
        for member in self.cast:
            if member.character_id == witness_id:
                return member.profile
        return None

    def evidence_by_id(self, evidence_id: str) -> Optional[EvidenceItem]:
        for ev in self.evidence:
            if ev.id == evidence_id:
                return ev
        return None
