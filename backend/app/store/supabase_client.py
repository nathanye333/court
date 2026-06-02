"""Minimal Supabase PostgREST client over httpx.

We deliberately avoid the heavyweight `supabase-py` SDK (which pulls native
build dependencies). For a single `matches` table plus a `traces` table, direct
PostgREST calls with the service role key are sufficient and portable.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from ..config import Settings


class SupabaseClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise RuntimeError("Supabase URL and service role key are required.")
        self._base = settings.supabase_url.rstrip("/") + "/rest/v1"
        self._key = settings.supabase_service_role_key

    def _headers(self, prefer: Optional[str] = None) -> dict[str, str]:
        headers = {
            "apikey": self._key,
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        return headers

    async def upsert(self, table: str, row: dict[str, Any]) -> None:
        url = f"{self._base}/{table}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url,
                params={"on_conflict": "match_id"},
                headers=self._headers("resolution=merge-duplicates,return=minimal"),
                json=row,
            )
            resp.raise_for_status()

    async def insert(self, table: str, row: dict[str, Any]) -> None:
        url = f"{self._base}/{table}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url, headers=self._headers("return=minimal"), json=row
            )
            resp.raise_for_status()

    async def select_one(
        self, table: str, match_column: str, value: str, columns: str = "*"
    ) -> Optional[dict[str, Any]]:
        url = f"{self._base}/{table}"
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                url,
                params={"select": columns, match_column: f"eq.{value}", "limit": "1"},
                headers=self._headers(),
            )
            resp.raise_for_status()
            rows = resp.json()
            return rows[0] if rows else None
