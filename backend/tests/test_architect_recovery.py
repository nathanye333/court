"""Phase 2: case-architect subgraph retry + stub fallback (Spec 21)."""

from __future__ import annotations

from app.agents.base import StructuredResult
from app.agents.case_architect import CaseArchitectAgent
from app.config import Settings
from app.models.case import CasePacket
from app.models.enums import Difficulty
from app.models.ledger import Settings as MatchSettings


class _SequenceArchitectLLM:
    """Returns the queued StructuredResult per call (last one repeats)."""

    def __init__(self, results: list[StructuredResult]) -> None:
        self._results = results
        self.calls = 0

    async def structured(self, system_prompt, user_prompt, schema) -> StructuredResult:
        result = self._results[min(self.calls, len(self._results) - 1)]
        self.calls += 1
        return result

    async def generate_json(self, *args, **kwargs):  # pragma: no cover - guard
        raise AssertionError("structured() should be used, not generate_json()")


def _settings() -> Settings:
    return Settings(use_stub_agents=False, openai_api_key="sk-test")


def _match_settings() -> MatchSettings:
    return MatchSettings(difficulty=Difficulty.medium, max_arcs=1)


def _valid_packet(ms: MatchSettings) -> CasePacket:
    return CaseArchitectAgent(None, _settings())._stub(ms)


async def test_architect_retries_then_succeeds():
    ms = _match_settings()
    fake = _SequenceArchitectLLM(
        [
            StructuredResult(parsed=None, parsing_error="bad json"),
            StructuredResult(parsed=_valid_packet(ms)),
        ]
    )
    arch = CaseArchitectAgent(fake, _settings())

    packet, trace = await arch.generate(ms)

    assert packet.arc_plan and packet.contradiction_map
    assert trace.fallback is False
    assert fake.calls == 2  # one retry after the parse failure


async def test_architect_invalid_packet_triggers_retry():
    ms = _match_settings()
    # A parseable but game-invalid packet (no arcs/cast) must fail validation.
    invalid = CasePacket(title="t", premise="p")
    fake = _SequenceArchitectLLM(
        [StructuredResult(parsed=invalid), StructuredResult(parsed=_valid_packet(ms))]
    )
    arch = CaseArchitectAgent(fake, _settings())

    packet, trace = await arch.generate(ms)

    assert packet.arc_plan
    assert trace.fallback is False
    assert fake.calls == 2


async def test_architect_exhausted_falls_back_to_stub():
    ms = _match_settings()
    fake = _SequenceArchitectLLM([StructuredResult(parsed=None, parsing_error="bad")])
    arch = CaseArchitectAgent(fake, _settings())

    packet, trace = await arch.generate(ms)

    assert trace.fallback is True
    assert packet.arc_plan and packet.contradiction_map  # stub is always valid
    assert fake.calls == 2  # max_attempts exhausted before fallback
