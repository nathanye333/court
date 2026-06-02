"""Witness subgraphs (Spec 9.4, 17.2, 17.3, 21).

Testimony: call_llm -> (server-authoritative keys + balance) -> validate -> retry
-> deterministic stub fallback. Press: call_llm -> validate -> retry -> stub press.
The architect/witness-configured ``adds_statement`` override is reapplied after the
LLM so it is honoured regardless of what the model returns.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from langgraph.graph import END, START, StateGraph

from ..agents.base import AgentTrace, LLMClient
from ..models.testimony import (
    PressResponse,
    PressResponseLLM,
    Testimony,
    TestimonyLLM,
    llm_to_press_response,
    llm_to_testimony,
)
from ..validation import pipeline
from .state import WitnessPressState, WitnessTestimonyState

if TYPE_CHECKING:
    from ..agents.witness import WitnessAgent


def build_witness_testimony_graph(llm: LLMClient, agent: "WitnessAgent"):
    async def call_llm(state: WitnessTestimonyState) -> dict:
        result = await llm.structured(
            state["system_prompt"], state["user_prompt"], TestimonyLLM
        )
        trace = AgentTrace.from_structured(
            "witness_testimony", state.get("prompt_version", "v1"), result
        )
        testimony = (
            llm_to_testimony(result.parsed)
            if isinstance(result.parsed, TestimonyLLM)
            else None
        )
        if testimony is not None:
            # The server owns identity, indices, contradiction keys, and balance.
            testimony.witness_id = state["profile"].character_id
            testimony.arc_id = state["arc_id"]
            agent._normalize_statement_indices(testimony)
            agent._apply_required_keys(testimony, state["contradictions"])
            testimony.balance_check = agent._compute_balance(state["contradictions"])
        return {
            "attempt": state.get("attempt", 0) + 1,
            "testimony": testimony,
            "trace": trace,
            "errors": [] if testimony is not None else [result.parsing_error or "parse failed"],
        }

    def parse_validate(state: WitnessTestimonyState) -> dict:
        testimony = state.get("testimony")
        if testimony is None:
            return {"errors": state.get("errors") or ["no testimony produced"]}
        result = pipeline.validate_testimony(
            testimony, state["revealed_ids"], state["profile"].knowledge_scope
        )
        return {"errors": [] if result.ok else list(result.errors)}

    def route(state: WitnessTestimonyState) -> str:
        if not state.get("errors"):
            return "done"
        if state.get("attempt", 0) < state.get("max_attempts", 2):
            return "retry"
        return "fallback"

    def stub_fallback(state: WitnessTestimonyState) -> dict:
        testimony = agent._stub_testimony(
            state["profile"], state["arc_id"], state["contradictions"]
        )
        trace = state.get("trace") or AgentTrace(agent="witness_testimony")
        trace.fallback = True
        return {"testimony": testimony, "trace": trace}

    g = StateGraph(WitnessTestimonyState)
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


def build_witness_press_graph(llm: LLMClient, agent: "WitnessAgent"):
    async def call_llm(state: WitnessPressState) -> dict:
        result = await llm.structured(
            state["system_prompt"], state["user_prompt"], PressResponseLLM
        )
        trace = AgentTrace.from_structured(
            "witness_press", state.get("prompt_version", "v1"), result
        )
        response = (
            llm_to_press_response(result.parsed)
            if isinstance(result.parsed, PressResponseLLM)
            else None
        )
        # Honour the architect/witness-configured added statement if present.
        if response is not None and state["statement"].adds_statement is not None:
            response.new_statement = state["statement"].adds_statement
        return {
            "attempt": state.get("attempt", 0) + 1,
            "response": response,
            "trace": trace,
            "errors": [] if response is not None and response.press_text else ["invalid press response"],
        }

    def parse_validate(state: WitnessPressState) -> dict:
        response = state.get("response")
        if response is None or not response.press_text:
            return {"errors": state.get("errors") or ["no press text"]}
        return {"errors": []}

    def route(state: WitnessPressState) -> str:
        if not state.get("errors"):
            return "done"
        if state.get("attempt", 0) < state.get("max_attempts", 2):
            return "retry"
        return "fallback"

    def stub_fallback(state: WitnessPressState) -> dict:
        response = agent._stub_press(state["statement"], state["persona_state"])
        trace = state.get("trace") or AgentTrace(agent="witness_press")
        trace.fallback = True
        return {"response": response, "trace": trace}

    g = StateGraph(WitnessPressState)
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
