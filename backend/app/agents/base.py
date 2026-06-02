"""LLM client abstraction.

The rest of the system depends only on `LLMClient`. The concrete implementation is
LangChain-backed OpenAI (`ChatOpenAI` structured output). Timeout, the
``agent_max_retries`` budget (N retries = N+1 attempts), and a targeted repair pass
live here so every agent inherits them; per-agent LangGraph subgraphs layer
validation and stub fallbacks on top.
"""

from __future__ import annotations

import abc
import asyncio
import os
import time
from dataclasses import dataclass
from typing import Any, Optional

from ..config import Settings


class LLMError(Exception):
    pass


@dataclass
class StructuredResult:
    """Outcome of a structured-output LLM call. `parsed` is the validated model
    instance (or None on parse failure)."""

    parsed: Optional[Any] = None
    parsing_error: str = ""
    raw_text: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    attempts: int = 1
    repaired: bool = False


@dataclass
class AgentTrace:
    """Telemetry for a single agent invocation (Spec 20)."""

    agent: str
    prompt_version: str = "stub"
    model: str = "stub"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    attempts: int = 1
    repaired: bool = False
    fallback: bool = False

    @classmethod
    def from_structured(
        cls, agent: str, prompt_version: str, result: "StructuredResult"
    ) -> "AgentTrace":
        return cls(
            agent=agent,
            prompt_version=prompt_version,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
            latency_ms=result.latency_ms,
            attempts=result.attempts,
            repaired=result.repaired,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "prompt_version": self.prompt_version,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "latency_ms": round(self.latency_ms, 2),
            "attempts": self.attempts,
            "repaired": self.repaired,
            "fallback": self.fallback,
        }


_REPAIR_INSTRUCTION = (
    "Your previous response was invalid or did not parse as JSON. Respond again "
    "with VALID JSON only, no prose, no markdown fences."
)


def _configure_langsmith(settings: Settings) -> None:
    """Enable LangSmith tracing when configured. No-op without an API key, so
    CI and stub runs never reach LangSmith."""
    if not (settings.langchain_tracing_v2 and settings.langchain_api_key):
        return
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGCHAIN_API_KEY", settings.langchain_api_key)
    if settings.langchain_project:
        os.environ.setdefault("LANGCHAIN_PROJECT", settings.langchain_project)


class LLMClient(abc.ABC):
    @abc.abstractmethod
    async def structured(
        self, system_prompt: str, user_prompt: str, schema: type
    ) -> StructuredResult: ...


class LangChainLLMClient(LLMClient):
    """LangChain-backed client (Spec 9, 17). Wraps ``ChatOpenAI`` in JSON mode and
    inherits the timeout, retry (N retries = N+1 attempts), and repair-pass
    semantics every agent depends on. LangSmith tracing is attached implicitly via
    environment when enabled in settings."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model = settings.openai_model
        self._timeout = settings.agent_timeout_seconds
        self._max_retries = settings.agent_max_retries
        _configure_langsmith(settings)
        # Imported lazily so the package is usable in stub mode without a key.
        from langchain_openai import ChatOpenAI

        self._chat = ChatOpenAI(
            model=self._model,
            api_key=settings.openai_api_key,
            timeout=self._timeout,
            temperature=0.7,
        )

    @staticmethod
    def _messages(system_prompt: str, user_prompt: str, repair: bool) -> list[tuple[str, str]]:
        messages = [("system", system_prompt), ("user", user_prompt)]
        if repair:
            messages.append(("user", _REPAIR_INSTRUCTION))
        return messages

    async def structured(
        self, system_prompt: str, user_prompt: str, schema: type
    ) -> StructuredResult:
        """Structured output via ``with_structured_output``. Returns the validated
        model in ``parsed`` (or a non-empty ``parsing_error``); the caller's subgraph
        decides whether to retry or fall back."""
        last_error = ""
        chat = self._chat.with_structured_output(
            schema, method="json_schema", include_raw=True
        )

        for attempt in range(1, self._max_retries + 2):
            started = time.perf_counter()
            try:
                out = await asyncio.wait_for(
                    chat.ainvoke(self._messages(system_prompt, user_prompt, attempt > 1)),
                    timeout=self._timeout,
                )
            except (asyncio.TimeoutError, Exception) as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            latency_ms = (time.perf_counter() - started) * 1000
            raw = out.get("raw")
            parsed = out.get("parsed")
            parsing_error = out.get("parsing_error")
            if parsed is None or parsing_error is not None:
                last_error = str(parsing_error) if parsing_error else "no parsed output"
                continue
            usage = getattr(raw, "usage_metadata", None) or {}
            meta = getattr(raw, "response_metadata", {}) or {}
            return StructuredResult(
                parsed=parsed,
                model=meta.get("model_name", self._model),
                prompt_tokens=usage.get("input_tokens", 0) or 0,
                completion_tokens=usage.get("output_tokens", 0) or 0,
                total_tokens=usage.get("total_tokens", 0) or 0,
                latency_ms=latency_ms,
                attempts=attempt,
                repaired=attempt > 1,
            )

        return StructuredResult(parsed=None, parsing_error=last_error, attempts=self._max_retries + 1)


def build_llm_client(settings: Settings) -> Optional[LLMClient]:
    """Returns a live LLM client, or None when running in stub mode."""
    if settings.use_stub_agents:
        return None
    return LangChainLLMClient(settings)
