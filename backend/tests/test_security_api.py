"""Integration test for the core security invariant (Spec 19, AC-5):
the Contradiction Map and other hidden fields must NEVER appear in any client
response.
"""

from __future__ import annotations

import os

import pytest

os.environ["USE_STUB_AGENTS"] = "true"
os.environ["USE_SUPABASE"] = "false"

from app.config import get_settings  # noqa: E402
from app.main import app, reset_orchestrator  # noqa: E402
from app.store.repository import reset_repository  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

# Never allowed in ANY client response.
GLOBAL_FORBIDDEN = [
    "contradiction_key",
    "contradiction_map",
    "linked_contradiction",
    "exploitable_by",
    "hidden_tensions",
    "balance_notes",
    "balance_check",
]
# Additionally forbidden inside the testimony statement listing. (The PRESS action
# response legitimately returns a `press_text` field per Spec Section 22, so it is
# only forbidden here, in the statement objects.)
TESTIMONY_FORBIDDEN = GLOBAL_FORBIDDEN + ["press_text", "adds_statement"]


@pytest.fixture
def client():
    get_settings.cache_clear()
    reset_repository()
    reset_orchestrator()
    with TestClient(app) as c:
        yield c
    reset_repository()
    reset_orchestrator()


def _assert_clean(text: str, forbidden: list[str]):
    lowered = text.lower()
    for token in forbidden:
        assert token not in lowered, f"Leaked hidden field '{token}': {text[:300]}"


def test_contradiction_map_never_leaks(client: TestClient):
    bodies: list[str] = []
    testimony_bodies: list[str] = []

    create = client.post(
        "/matches", json={"theme": "corporate mystery", "difficulty": "medium", "max_arcs": 2}
    )
    assert create.status_code == 200
    data = create.json()
    mid = data["match_id"]
    players = {p["role"]: p for p in data["players"]}

    start = client.post(f"/matches/{mid}/start")
    assert start.status_code == 200
    bodies.append(start.text)

    for _ in range(2 * 2 + 2):
        view = client.get(f"/matches/{mid}")
        assert view.status_code == 200
        bodies.append(view.text)
        v = view.json()
        if v["state"] == "MATCH_COMPLETE":
            break

        active_id = v["ledger_view"]["active_player_id"]
        active = next(p for p in data["players"] if p["player_id"] == active_id)
        token = active["token"]
        arc_id = v["ledger_view"]["current_arc_id"]
        evidence_pool = v["ledger_view"]["evidence_pool"]
        assert evidence_pool

        # Fetch testimony for both witnesses (client view).
        # Derive witness ids from the cast in the case summary.
        cast = v["ledger_view"]["case_summary"]["cast"]
        for member in cast:
            t = client.get(f"/matches/{mid}/testimony/{arc_id}/{member['character_id']}")
            if t.status_code == 200:
                bodies.append(t.text)
                testimony_bodies.append(t.text)

        # Press statement 1.
        pr = client.post(
            f"/matches/{mid}/actions",
            json={"player_id": active_id, "action_type": "press", "statement_index": "1"},
            headers={"X-Player-Token": token},
        )
        assert pr.status_code == 200
        bodies.append(pr.text)

        # Object with the first revealed evidence (guess; correctness irrelevant here).
        ob = client.post(
            f"/matches/{mid}/actions",
            json={
                "player_id": active_id,
                "action_type": "object",
                "statement_index": "2",
                "evidence_id": evidence_pool[0]["id"],
            },
            headers={"X-Player-Token": token},
        )
        bodies.append(ob.text)

        arg = client.post(
            f"/matches/{mid}/argument",
            json={
                "player_id": active_id,
                "argument_text": "Members of the jury, the evidence speaks.",
                "evidence_citations": [f"{evidence_pool[0]['id']}:2"],
            },
            headers={"X-Player-Token": token},
        )
        assert arg.status_code == 200
        bodies.append(arg.text)

    for body in bodies:
        _assert_clean(body, GLOBAL_FORBIDDEN)
    for body in testimony_bodies:
        _assert_clean(body, TESTIMONY_FORBIDDEN)


def test_wrong_token_is_forbidden(client: TestClient):
    create = client.post("/matches", json={"difficulty": "medium", "max_arcs": 1})
    data = create.json()
    mid = data["match_id"]
    client.post(f"/matches/{mid}/start")
    view = client.get(f"/matches/{mid}").json()
    active_id = view["ledger_view"]["active_player_id"]

    resp = client.post(
        f"/matches/{mid}/actions",
        json={"player_id": active_id, "action_type": "press", "statement_index": "1"},
        headers={"X-Player-Token": "not-the-real-token"},
    )
    assert resp.status_code == 403
