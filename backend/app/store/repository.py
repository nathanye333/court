"""Match persistence.

The authoritative `CaseLedger` document is round-tripped through JSON on every
read/write so behaviour is identical between the in-process store (dev/tests) and
Supabase (production). This keeps the ledger the single source of truth (NFR-2).
"""

from __future__ import annotations

import abc
from typing import Any, Optional

from ..config import Settings
from ..models.ledger import CaseLedger
from .supabase_client import SupabaseClient


class MatchRepository(abc.ABC):
    @abc.abstractmethod
    async def save(self, ledger: CaseLedger) -> None: ...

    @abc.abstractmethod
    async def get(self, match_id: str) -> Optional[CaseLedger]: ...

    @abc.abstractmethod
    async def add_trace(
        self, match_id: str, kind: str, data: dict[str, Any], arc_id: Optional[str] = None
    ) -> None: ...


class InMemoryRepository(MatchRepository):
    """Dev/test store. Persists serialized JSON to mimic a real round-trip."""

    def __init__(self) -> None:
        self._matches: dict[str, dict[str, Any]] = {}
        self.traces: list[dict[str, Any]] = []

    async def save(self, ledger: CaseLedger) -> None:
        ledger.touch()
        self._matches[ledger.match_id] = ledger.model_dump(mode="json")

    async def get(self, match_id: str) -> Optional[CaseLedger]:
        raw = self._matches.get(match_id)
        if raw is None:
            return None
        return CaseLedger.model_validate(raw)

    async def add_trace(
        self, match_id: str, kind: str, data: dict[str, Any], arc_id: Optional[str] = None
    ) -> None:
        self.traces.append(
            {"match_id": match_id, "kind": kind, "arc_id": arc_id, "data": data}
        )


class SupabaseRepository(MatchRepository):
    def __init__(self, settings: Settings) -> None:
        self._client = SupabaseClient(settings)

    async def save(self, ledger: CaseLedger) -> None:
        ledger.touch()
        await self._client.upsert(
            "matches",
            {
                "match_id": ledger.match_id,
                "status": ledger.status.value,
                "state": ledger.state.value,
                "document": ledger.model_dump(mode="json"),
                "updated_at": ledger.updated_at,
            },
        )

    async def get(self, match_id: str) -> Optional[CaseLedger]:
        row = await self._client.select_one(
            "matches", "match_id", match_id, columns="document"
        )
        if row is None:
            return None
        return CaseLedger.model_validate(row["document"])

    async def add_trace(
        self, match_id: str, kind: str, data: dict[str, Any], arc_id: Optional[str] = None
    ) -> None:
        await self._client.insert(
            "traces",
            {"match_id": match_id, "kind": kind, "arc_id": arc_id, "data": data},
        )


_singleton: Optional[MatchRepository] = None


def get_repository(settings: Settings) -> MatchRepository:
    global _singleton
    if _singleton is not None:
        return _singleton
    if settings.use_supabase:
        _singleton = SupabaseRepository(settings)
    else:
        _singleton = InMemoryRepository()
    return _singleton


def reset_repository() -> None:
    """Test helper to clear the cached repository singleton."""
    global _singleton
    _singleton = None
