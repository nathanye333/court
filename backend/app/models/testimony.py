from __future__ import annotations

from typing import Optional, Union

from pydantic import BaseModel, Field, field_validator

from .enum_coercion import coerce_enum
from .enums import PersonaState

_PERSONA_STATE_ALIASES = {
    "defensive": "hostile",
    "aggressive": "hostile",
    "angry": "hostile",
    "evasive": "nervous",
    "anxious": "nervous",
    "tense": "nervous",
    "rattled": "shaken",
    "afraid": "shaken",
    "neutral": "calm",
    "composed": "calm",
}


class Statement(BaseModel):
    """A single numbered testimony statement.

    Hidden, server-side-only fields: `contradiction_key`, `adds_statement`, `press_text`.
    These must never be serialized to a client (see `models.client`).
    """

    index: str
    text: str
    pressable: bool = True

    # Hidden, server-side only.
    contradiction_key: Optional[str] = None
    adds_statement: Optional["Statement"] = None
    press_text: Optional[str] = None

    # Set when this statement was unlocked/added during play and is now visible.
    unlocked: bool = True

    @field_validator("index", mode="before")
    @classmethod
    def _coerce_index(cls, v: Union[int, str]) -> str:
        return str(v)


class BalanceCheck(BaseModel):
    exploitable_by_prosecution: bool = False
    exploitable_by_defense: bool = False


class Testimony(BaseModel):
    """Witness testimony output (Spec 11.2). Internal representation with hidden fields."""

    witness_id: str
    arc_id: str
    statements: list[Statement] = Field(default_factory=list)
    persona_state: PersonaState = PersonaState.calm
    balance_check: BalanceCheck = Field(default_factory=BalanceCheck)

    @field_validator("persona_state", mode="before")
    @classmethod
    def _coerce_persona_state(cls, v: Optional[str]) -> PersonaState:
        return coerce_enum(
            v,
            PersonaState,
            aliases=_PERSONA_STATE_ALIASES,
            default=PersonaState.calm,
        )

    def find(self, index: str) -> Optional[Statement]:
        target = str(index)
        for s in self.statements:
            if s.index == target:
                return s
        return None


class PressResponse(BaseModel):
    """Witness response to a PRESS action (Spec 17.3)."""

    press_text: str
    new_statement: Optional[Statement] = None
    witness_state: PersonaState = PersonaState.calm
    heightened_suspicion: bool = False

    @field_validator("witness_state", mode="before")
    @classmethod
    def _coerce_witness_state(cls, v: Optional[str]) -> PersonaState:
        return coerce_enum(
            v,
            PersonaState,
            aliases=_PERSONA_STATE_ALIASES,
            default=PersonaState.calm,
        )


Statement.model_rebuild()


# --- LangChain structured-output schemas (Spec 17.2, 17.3) ---
# Server-only fields (`unlocked`, `balance_check`) are excluded so the model cannot
# hide statements from the client by setting unlocked=false.


class StatementLLM(BaseModel):
    """Witness statement shape bound by LangChain ``with_structured_output``."""

    index: str
    text: str
    pressable: bool = True
    contradiction_key: Optional[str] = None
    press_text: Optional[str] = None
    adds_statement: Optional["StatementLLM"] = None

    @field_validator("index", mode="before")
    @classmethod
    def _coerce_index(cls, v: Union[int, str]) -> str:
        return str(v)


class TestimonyLLM(BaseModel):
    """Witness testimony shape bound by LangChain ``with_structured_output``."""

    witness_id: str
    arc_id: str
    statements: list[StatementLLM] = Field(default_factory=list)
    persona_state: PersonaState = PersonaState.calm

    @field_validator("persona_state", mode="before")
    @classmethod
    def _coerce_persona_state(cls, v: Optional[str]) -> PersonaState:
        return coerce_enum(
            v,
            PersonaState,
            aliases=_PERSONA_STATE_ALIASES,
            default=PersonaState.calm,
        )


class PressStatementLLM(BaseModel):
    """Optional follow-up statement from a PRESS response."""

    index: str
    text: str
    pressable: bool = False
    contradiction_key: Optional[str] = None
    press_text: Optional[str] = None

    @field_validator("index", mode="before")
    @classmethod
    def _coerce_index(cls, v: Union[int, str]) -> str:
        return str(v)


class PressResponseLLM(BaseModel):
    """PRESS response shape bound by LangChain ``with_structured_output``."""

    press_text: str
    new_statement: Optional[PressStatementLLM] = None
    witness_state: PersonaState = PersonaState.calm
    heightened_suspicion: bool = False

    @field_validator("witness_state", mode="before")
    @classmethod
    def _coerce_witness_state(cls, v: Optional[str]) -> PersonaState:
        return coerce_enum(
            v,
            PersonaState,
            aliases=_PERSONA_STATE_ALIASES,
            default=PersonaState.calm,
        )


StatementLLM.model_rebuild()


def llm_to_statement(source: StatementLLM, *, unlocked: bool = True) -> Statement:
    return Statement(
        index=source.index,
        text=source.text,
        pressable=source.pressable,
        contradiction_key=source.contradiction_key,
        press_text=source.press_text,
        adds_statement=(
            llm_to_statement(source.adds_statement, unlocked=False)
            if source.adds_statement is not None
            else None
        ),
        unlocked=unlocked,
    )


def llm_to_testimony(source: TestimonyLLM) -> Testimony:
    return Testimony(
        witness_id=source.witness_id,
        arc_id=source.arc_id,
        statements=[llm_to_statement(s) for s in source.statements],
        persona_state=source.persona_state,
    )


def llm_to_press_response(source: PressResponseLLM) -> PressResponse:
    new_statement = None
    if source.new_statement is not None:
        new_statement = llm_to_statement(
            StatementLLM(
                index=source.new_statement.index,
                text=source.new_statement.text,
                pressable=source.new_statement.pressable,
                contradiction_key=source.new_statement.contradiction_key,
                press_text=source.new_statement.press_text,
            ),
            unlocked=False,
        )
    return PressResponse(
        press_text=source.press_text,
        new_statement=new_statement,
        witness_state=source.witness_state,
        heightened_suspicion=source.heightened_suspicion,
    )
