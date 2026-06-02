"""Typed state for the per-agent LangGraph subgraphs.

States use plain ``TypedDict`` with the default last-value-wins channel reducer, so
each node returns only the keys it changes. Inputs set once at invocation time
(prompts, context) persist across nodes without being re-emitted.
"""

from __future__ import annotations

from typing import Any, Optional, TypedDict

from ..agents.base import AgentTrace
from ..models.case import CasePacket, ContradictionMapEntry, EvidenceItem, WitnessProfile
from ..models.enums import PersonaState
from ..models.judge import JudgeOutput
from ..models.ledger import Settings as MatchSettings
from ..models.testimony import PressResponse, Statement, Testimony


class CaseArchitectState(TypedDict, total=False):
    system_prompt: str
    user_prompt: str
    prompt_version: str
    match_settings: MatchSettings
    attempt: int
    max_attempts: int
    packet: Optional[CasePacket]
    trace: Optional[AgentTrace]
    errors: list[str]


class WitnessTestimonyState(TypedDict, total=False):
    system_prompt: str
    user_prompt: str
    prompt_version: str
    profile: WitnessProfile
    arc_id: str
    contradictions: list[ContradictionMapEntry]
    revealed_evidence: list[EvidenceItem]
    revealed_ids: set[str]
    attempt: int
    max_attempts: int
    testimony: Optional[Testimony]
    trace: Optional[AgentTrace]
    errors: list[str]


class WitnessPressState(TypedDict, total=False):
    system_prompt: str
    user_prompt: str
    prompt_version: str
    profile: WitnessProfile
    statement: Statement
    persona_state: PersonaState
    attempt: int
    max_attempts: int
    response: Optional[PressResponse]
    trace: Optional[AgentTrace]
    errors: list[str]


class JudgeState(TypedDict, total=False):
    system_prompt: str
    user_prompt: str
    prompt_version: str
    valid_evidence_ids: set[str]
    player_ids: set[str]
    attempt: int
    max_attempts: int
    output: Optional[JudgeOutput]
    trace: Optional[AgentTrace]
    errors: list[str]
    deterministic_args: dict[str, Any]
