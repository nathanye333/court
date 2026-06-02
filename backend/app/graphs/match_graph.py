"""Top-level match control-plane graph (Spec 12, 13).

Models the *macro* match lifecycle that runs without player input: case generation,
beginning an arc (reveal evidence + generate testimony), scoring an arc, and either
advancing to the next arc or completing the match. The micro player actions
(press/object/argument, auth, turn checks) stay in the `Orchestrator` facade.

Nodes are thin wrappers that mutate the authoritative `CaseLedger` via orchestrator
step-methods, so the existing, well-tested logic and the state-machine enforcement in
``Orchestrator._set_state`` are reused unchanged. The graph is invoked per HTTP action
with the in-memory ledger as state; the repository ledger remains the source of truth.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from langgraph.graph import END, START, StateGraph

from ..models.ledger import CaseLedger

if TYPE_CHECKING:
    from ..orchestrator.orchestrator import Orchestrator


class MatchGraphState(TypedDict, total=False):
    ledger: CaseLedger
    command: str  # "start" | "resolve_arc"
    arc_index: int


def build_match_graph(orch: "Orchestrator"):
    async def generate_case(state: MatchGraphState) -> dict:
        await orch._generate_case(state["ledger"])
        return {"arc_index": 0}

    async def begin_arc(state: MatchGraphState) -> dict:
        await orch._begin_arc(state["ledger"], state["arc_index"])
        return {}

    async def score_arc(state: MatchGraphState) -> dict:
        ledger = state["ledger"]
        arc = ledger.current_arc()
        assert arc is not None
        await orch._score_arc(ledger, arc.arc_id)
        return {}

    def advance_arc(state: MatchGraphState) -> dict:
        return {"arc_index": state["ledger"].runtime.current_arc_index + 1}

    async def complete_match(state: MatchGraphState) -> dict:
        await orch._complete_match(state["ledger"])
        return {}

    def route_command(state: MatchGraphState) -> str:
        return state["command"]

    def route_advance(state: MatchGraphState) -> str:
        ledger = state["ledger"]
        assert ledger.case_packet is not None
        if state["arc_index"] < len(ledger.case_packet.arc_plan):
            return "begin"
        return "complete"

    g = StateGraph(MatchGraphState)
    g.add_node("generate_case", generate_case)
    g.add_node("begin_arc", begin_arc)
    g.add_node("score_arc", score_arc)
    g.add_node("advance_arc", advance_arc)
    g.add_node("complete_match", complete_match)

    g.add_conditional_edges(
        START, route_command, {"start": "generate_case", "resolve_arc": "score_arc"}
    )
    g.add_edge("generate_case", "begin_arc")
    g.add_edge("begin_arc", END)
    g.add_edge("score_arc", "advance_arc")
    g.add_conditional_edges(
        "advance_arc", route_advance, {"begin": "begin_arc", "complete": "complete_match"}
    )
    g.add_edge("complete_match", END)
    return g.compile()
