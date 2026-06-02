from __future__ import annotations

import pytest

from app.config import Settings
from app.models.api import ActionRequest, ArgumentRequest, CreateMatchRequest
from app.models.enums import ActionType, Difficulty
from app.orchestrator.orchestrator import Orchestrator
from app.store.repository import InMemoryRepository


@pytest.fixture
def settings() -> Settings:
    return Settings(use_stub_agents=True, use_supabase=False)


@pytest.fixture
def repo() -> InMemoryRepository:
    return InMemoryRepository()


@pytest.fixture
def orch(settings: Settings, repo: InMemoryRepository) -> Orchestrator:
    return Orchestrator(repo, settings, None)


async def play_full_match(
    orch: Orchestrator,
    *,
    theme: str = "corporate mystery",
    difficulty: Difficulty = Difficulty.medium,
    max_arcs: int = 3,
    correct: bool = True,
):
    """Drive a complete match using the (server-side) contradiction map to pick
    correct objections. Returns the final ledger."""
    ledger = await orch.create_match(
        CreateMatchRequest(theme=theme, difficulty=difficulty, max_arcs=max_arcs)
    )
    mid = ledger.match_id
    tokens = {p.player_id: p.token for p in ledger.players}
    await orch.start_match(mid)

    for _ in range(max_arcs * 2 + 2):
        ledger = await orch.get_match(mid)
        if ledger.state.value == "MATCH_COMPLETE":
            break
        active = ledger.runtime.active_player_id
        arc = ledger.current_arc()
        arc_id = arc.arc_id
        witness_id = arc.witness_ids[ledger.runtime.current_witness_index]

        await orch.handle_action(
            mid,
            ActionRequest(player_id=active, action_type=ActionType.press, statement_index="1"),
            tokens[active],
        )

        cmap = [
            c
            for c in ledger.case_packet.contradiction_map
            if c.arc_id == arc_id and c.witness_id == witness_id
        ]
        c = cmap[0]
        if correct:
            stmt_idx, ev_id = c.statement_index, c.evidence_id
        else:
            stmt_idx, ev_id = c.statement_index, "e_does_not_exist"

        try:
            await orch.handle_action(
                mid,
                ActionRequest(
                    player_id=active,
                    action_type=ActionType.object,
                    statement_index=stmt_idx,
                    evidence_id=ev_id,
                ),
                tokens[active],
            )
        except Exception:
            pass

        await orch.submit_argument(
            mid,
            ArgumentRequest(
                player_id=active,
                argument_text="The evidence contradicts the testimony, your honor.",
                evidence_citations=[f"{c.evidence_id}:{c.statement_index}"],
            ),
            tokens[active],
        )

    return await orch.get_match(mid), tokens
