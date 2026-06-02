"""Case Architect subgraph (Spec 9.3, 17.1, 21).

call_llm -> parse_validate -> (retry on failure) -> stub_fallback. Reuses
``pipeline.validate_case_packet`` and the architect's deterministic ``_stub`` so the
architect now self-heals to parity with the witness and judge agents.
"""

from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from ..agents.base import AgentTrace, LLMClient
from ..models.case import CasePacket
from ..models.ledger import Settings as MatchSettings
from ..validation import pipeline
from .state import CaseArchitectState

StubFn = Callable[[MatchSettings], CasePacket]


def build_case_architect_graph(llm: LLMClient, stub_fn: StubFn):
    async def call_llm(state: CaseArchitectState) -> dict:
        result = await llm.structured(
            state["system_prompt"], state["user_prompt"], CasePacket
        )
        trace = AgentTrace.from_structured(
            "case_architect", state.get("prompt_version", "v1"), result
        )
        return {
            "attempt": state.get("attempt", 0) + 1,
            "packet": result.parsed,
            "trace": trace,
            "errors": [] if result.parsed is not None else [result.parsing_error or "parse failed"],
        }

    def parse_validate(state: CaseArchitectState) -> dict:
        packet = state.get("packet")
        if packet is None:
            return {"errors": state.get("errors") or ["no packet produced"]}
        result = pipeline.validate_case_packet(packet)
        return {"errors": [] if result.ok else list(result.errors)}

    def route(state: CaseArchitectState) -> str:
        if not state.get("errors"):
            return "done"
        if state.get("attempt", 0) < state.get("max_attempts", 2):
            return "retry"
        return "fallback"

    def stub_fallback(state: CaseArchitectState) -> dict:
        packet = stub_fn(state["match_settings"])
        trace = state.get("trace") or AgentTrace(agent="case_architect")
        trace.fallback = True
        return {"packet": packet, "trace": trace}

    g = StateGraph(CaseArchitectState)
    g.add_node("call_llm", call_llm)
    g.add_node("parse_validate", parse_validate)
    g.add_node("stub_fallback", stub_fallback)
    g.add_edge(START, "call_llm")
    g.add_edge("call_llm", "parse_validate")
    g.add_conditional_edges(
        "parse_validate",
        route,
        {"retry": "call_llm", "fallback": "stub_fallback", "done": END},
    )
    g.add_edge("stub_fallback", END)
    return g.compile()
