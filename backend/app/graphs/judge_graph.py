"""Judge subgraph (Spec 9.6, 14, 17.4, 21).

call_llm -> parse_validate -> (retry) -> score_deterministic fallback. The fallback
reuses the existing pure scorer with ``arguments_count=False`` so a failed judge is
scored from objection history alone.
"""

from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from ..agents.base import AgentTrace, LLMClient
from ..models.judge import JudgeOutput
from ..validation import pipeline
from .state import JudgeState

ScoreFn = Callable[..., JudgeOutput]


def build_judge_graph(llm: LLMClient, score_deterministic: ScoreFn):
    async def call_llm(state: JudgeState) -> dict:
        result = await llm.structured(
            state["system_prompt"], state["user_prompt"], JudgeOutput
        )
        trace = AgentTrace.from_structured("judge", state.get("prompt_version", "v1"), result)
        return {
            "attempt": state.get("attempt", 0) + 1,
            "output": result.parsed,
            "trace": trace,
            "errors": [] if result.parsed is not None else [result.parsing_error or "parse failed"],
        }

    def parse_validate(state: JudgeState) -> dict:
        output = state.get("output")
        if output is None:
            return {"errors": state.get("errors") or ["no judge output"]}
        result = pipeline.validate_judge_output(
            output, state["valid_evidence_ids"], state["player_ids"]
        )
        return {"errors": [] if result.ok else list(result.errors)}

    def route(state: JudgeState) -> str:
        if not state.get("errors"):
            return "done"
        if state.get("attempt", 0) < state.get("max_attempts", 2):
            return "retry"
        return "fallback"

    def score_fallback(state: JudgeState) -> dict:
        output = score_deterministic(**state["deterministic_args"], arguments_count=False)
        trace = state.get("trace") or AgentTrace(agent="judge")
        trace.fallback = True
        return {"output": output, "trace": trace}

    g = StateGraph(JudgeState)
    g.add_node("call_llm", call_llm)
    g.add_node("parse_validate", parse_validate)
    g.add_node("score_fallback", score_fallback)
    g.add_edge(START, "call_llm")
    g.add_edge("call_llm", "parse_validate")
    g.add_conditional_edges(
        "parse_validate",
        route,
        {"retry": "call_llm", "fallback": "score_fallback", "done": END},
    )
    g.add_edge("score_fallback", END)
    return g.compile()
