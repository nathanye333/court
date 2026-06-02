"""Telemetry / traces (Spec 20, AC-9).

Thin wrapper over the repository's trace sink. Records one entry per agent
invocation (with prompt version, model, latency, token counts, validator outcome)
and per objection resolution.
"""

from __future__ import annotations

from typing import Optional

from ..agents.base import AgentTrace
from ..store.repository import MatchRepository


class Tracer:
    def __init__(self, repository: MatchRepository) -> None:
        self._repo = repository

    async def agent_call(
        self,
        match_id: str,
        arc_id: Optional[str],
        trace: AgentTrace,
        validator_outcome: Optional[str] = None,
    ) -> None:
        data = trace.as_dict()
        if validator_outcome is not None:
            data["validator_outcome"] = validator_outcome
        await self._repo.add_trace(match_id, f"agent:{trace.agent}", data, arc_id)

    async def objection(
        self,
        match_id: str,
        arc_id: Optional[str],
        *,
        player_id: str,
        statement_index: str,
        evidence_id: str,
        outcome: str,
        confidence_delta: float,
        points_awarded: int,
    ) -> None:
        await self._repo.add_trace(
            match_id,
            "objection",
            {
                "player_id": player_id,
                "statement_index": statement_index,
                "evidence_id": evidence_id,
                "outcome": outcome,
                "confidence_delta": confidence_delta,
                "points_awarded": points_awarded,
            },
            arc_id,
        )

    async def state_change(self, match_id: str, arc_id: Optional[str], state: str) -> None:
        await self._repo.add_trace(match_id, "state_change", {"state": state}, arc_id)
