"""Phase 5: a full match in non-stub mode (LLM client present, graphs active).

The fake client never produces valid output, so every subgraph exercises its retry
path and falls back to the deterministic stub/scorer. This proves the non-stub
orchestration + match graph + per-agent subgraphs complete a match end to end with no
real API calls.
"""

from __future__ import annotations

from app.agents.base import StructuredResult
from app.config import Settings
from app.orchestrator.orchestrator import Orchestrator
from app.store.repository import InMemoryRepository

from tests.conftest import play_full_match


class _AlwaysFailLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def structured(self, system_prompt, user_prompt, schema) -> StructuredResult:
        self.calls += 1
        return StructuredResult(parsed=None, parsing_error="forced failure")


async def test_full_match_nonstub_falls_back_and_completes():
    settings = Settings(use_stub_agents=False, use_supabase=False, openai_api_key="sk-test")
    repo = InMemoryRepository()
    fake = _AlwaysFailLLM()
    orch = Orchestrator(repo, settings, fake)

    ledger, _ = await play_full_match(orch, max_arcs=2)

    assert ledger.state.value == "MATCH_COMPLETE"
    assert ledger.runtime.arc_results
    # The non-stub path was actually taken (structured() was invoked) and the
    # subgraphs fell back rather than raising.
    assert fake.calls > 0
    assert any(t["data"].get("fallback") for t in repo.traces)
