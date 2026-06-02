from __future__ import annotations

from typing import Optional, Union

from pydantic import BaseModel, Field, field_validator

from .enums import ActionType, Difficulty, JudgeStyle


class CreateMatchRequest(BaseModel):
    theme: str = "corporate mystery"
    difficulty: Difficulty = Difficulty.medium
    max_arcs: int = Field(default=3, ge=1, le=4)
    judge_style: JudgeStyle = JudgeStyle.balanced


class PlayerCredential(BaseModel):
    player_id: str
    role: str
    token: str


class CreateMatchResponse(BaseModel):
    match_id: str
    state: str
    players: list[PlayerCredential]


class ActionRequest(BaseModel):
    player_id: str
    action_type: ActionType
    statement_index: Optional[str] = None
    evidence_id: Optional[str] = None

    @field_validator("statement_index", mode="before")
    @classmethod
    def _coerce_index(cls, v: Optional[Union[int, str]]) -> Optional[str]:
        return None if v is None else str(v)


class ArgumentRequest(BaseModel):
    player_id: str
    argument_text: str = ""
    evidence_citations: list[str] = Field(default_factory=list)
