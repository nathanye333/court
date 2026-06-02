"""FastAPI surface (Spec 22).

All client responses are built from the `models.client` serializers, never from
raw internal models, so the Contradiction Map and other hidden fields cannot leak.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .agents.base import build_llm_client
from .config import Settings, get_settings
from .models import client
from .models.api import (
    ActionRequest,
    ArgumentRequest,
    CreateMatchRequest,
    CreateMatchResponse,
    PlayerCredential,
)
from .orchestrator.orchestrator import (
    Conflict,
    Forbidden,
    NotFound,
    Orchestrator,
    OrchestratorError,
)
from .orchestrator.state_machine import IllegalTransition
from .store.repository import get_repository

app = FastAPI(title="Courtroom Game", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_orchestrator: Optional[Orchestrator] = None


def get_orchestrator(settings: Settings = Depends(get_settings)) -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        repo = get_repository(settings)
        llm = build_llm_client(settings)
        _orchestrator = Orchestrator(repo, settings, llm)
    return _orchestrator


def reset_orchestrator() -> None:
    """Test helper."""
    global _orchestrator
    _orchestrator = None


def _handle(exc: Exception) -> HTTPException:
    if isinstance(exc, NotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, Forbidden):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, (Conflict, IllegalTransition)):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, OrchestratorError):
        return HTTPException(status_code=400, detail=str(exc))
    raise exc


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/matches", response_model=CreateMatchResponse)
async def create_match(
    req: CreateMatchRequest, orch: Orchestrator = Depends(get_orchestrator)
) -> CreateMatchResponse:
    ledger = await orch.create_match(req)
    return CreateMatchResponse(
        match_id=ledger.match_id,
        state=ledger.state.value,
        players=[
            PlayerCredential(player_id=p.player_id, role=p.role.value, token=p.token)
            for p in ledger.players
        ],
    )


@app.post("/matches/{match_id}/start")
async def start_match(
    match_id: str, orch: Orchestrator = Depends(get_orchestrator)
) -> dict:
    try:
        ledger = await orch.start_match(match_id)
    except Exception as exc:  # noqa: BLE001
        raise _handle(exc)
    assert ledger.case_packet is not None
    return {
        "state": ledger.state.value,
        "case_summary": client.client_case_summary(ledger.case_packet),
        "evidence_pool": client.client_evidence_pool(ledger.ledger.evidence_pool),
    }


@app.get("/matches/{match_id}/testimony/{arc_id}/{witness_id}")
async def get_testimony(
    match_id: str,
    arc_id: str,
    witness_id: str,
    orch: Orchestrator = Depends(get_orchestrator),
) -> dict:
    try:
        statements = await orch.get_testimony_view(match_id, arc_id, witness_id)
    except Exception as exc:  # noqa: BLE001
        raise _handle(exc)
    # NOTE: contradiction_key and other hidden fields are NEVER returned here.
    return {"statements": client.client_statements(statements)}


@app.post("/matches/{match_id}/actions")
async def post_action(
    match_id: str,
    req: ActionRequest,
    orch: Orchestrator = Depends(get_orchestrator),
    x_player_token: Optional[str] = Header(default=None),
) -> dict:
    try:
        return await orch.handle_action(match_id, req, x_player_token)
    except Exception as exc:  # noqa: BLE001
        raise _handle(exc)


@app.post("/matches/{match_id}/argument")
async def post_argument(
    match_id: str,
    req: ArgumentRequest,
    orch: Orchestrator = Depends(get_orchestrator),
    x_player_token: Optional[str] = Header(default=None),
) -> dict:
    try:
        return await orch.submit_argument(match_id, req, x_player_token)
    except Exception as exc:  # noqa: BLE001
        raise _handle(exc)


@app.get("/matches/{match_id}")
async def get_match(
    match_id: str, orch: Orchestrator = Depends(get_orchestrator)
) -> dict:
    try:
        ledger = await orch.get_match(match_id)
    except Exception as exc:  # noqa: BLE001
        raise _handle(exc)
    return client.client_match_view(ledger)
