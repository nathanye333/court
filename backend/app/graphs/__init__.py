"""LangGraph subgraphs and the match control-plane graph.

Each per-agent subgraph follows the same shape: ``call_llm`` (structured output)
-> ``parse_validate`` (reuse the Section 18 validators) -> retry on failure ->
deterministic stub fallback (Spec 21). The graphs add retry/fallback parity across
all agents while reusing the existing Pydantic models, prompts, and validators.
"""
