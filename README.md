# Multi-Agent Courtroom Game (MVP)

An Ace Attorney-style 2-player adversarial courtroom game. Two human players act as
opposing attorneys (Prosecution and Defense) and cross-examine AI witnesses by
**PRESS**ing statements or raising an **OBJECT**ion with a specific piece of evidence.

This repository implements the **MVP cut** of [`courtroom_game_spec_v2.md`](courtroom_game_spec_v2.md):

- Python / FastAPI orchestrator (the deterministic control plane).
- LangChain (`ChatOpenAI` structured output) Case Architect, Witness, and Judge agents
  behind a swappable `LLMClient`, each wrapped in a small **LangGraph** subgraph
  (`call_llm -> validate -> retry -> deterministic stub fallback`).
- A top-level **LangGraph** match graph models the macro match lifecycle (case
  generation, arc begin, arc scoring, advance/complete).
- Optional **LangSmith** tracing for per-agent observability.
- Server-side, deterministic PRESS / OBJECT resolution. The Contradiction Map never
  leaves the server.
- Supabase / Postgres ledger (with an in-process fallback store for local dev / tests).
- Minimal React + Vite + TypeScript web client.

## Layout

```
backend/        FastAPI app, agents, orchestrator, validation, storage, tests
frontend/       Vite + React + TypeScript client
supabase/       SQL migrations
```

## Backend setup

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
cp .env.example .env            # then fill in keys
uvicorn app.main:app --reload
```

Set `USE_STUB_AGENTS=true` to run the whole game loop without an OpenAI key
(deterministic templated content; no LangChain calls are made). Set
`USE_SUPABASE=false` to use the in-process store. Both are useful for local
development and are the defaults used by tests.

### LangSmith tracing (optional)

Per-agent and per-graph runs can be traced to [LangSmith](https://smith.langchain.com).
Tracing is opt-in and a no-op unless both flags below are set, so CI and stub runs
never reach LangSmith:

```bash
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=ls-...
LANGCHAIN_PROJECT=courtroom-game     # optional, defaults to "courtroom-game"
```

With these set and `USE_STUB_AGENTS=false`, each architect / witness / press / judge
node appears as a traced run under the configured project.

### Architecture: graphs and source of truth

- Each agent is a LangGraph subgraph that reuses the existing Pydantic models, the
  versioned prompt files in `backend/app/prompts/`, and the Section 18 validators. On
  parse/validation failure it retries, then falls back to the deterministic stub
  (case architect / witness) or the objection-history scorer (judge), per Spec 21.
- The top-level match graph (`backend/app/graphs/match_graph.py`) sequences the macro
  lifecycle and enforces legal state transitions via `state_machine.can_transition`.
  The `Orchestrator` is a thin facade: it owns auth/turn checks and the micro player
  actions (PRESS/OBJECT/argument), and delegates case generation and arc scoring to
  the graph.
- **Source of truth:** the `CaseLedger` in the repository (in-process or Supabase)
  remains authoritative. The match graph runs against the in-memory ledger per HTTP
  action and does **not** use a LangGraph checkpointer, so there is no second,
  competing persistence layer to reconcile.

### Tests

```bash
cd backend
pytest
```

### Manual smoke test

```bash
# Stub mode (no API key, no LangChain calls): a full match should run.
USE_STUB_AGENTS=true USE_SUPABASE=false uvicorn app.main:app --reload
# then: POST /matches -> POST /matches/{id}/start -> GET /matches/{id}
#       -> POST /matches/{id}/actions (press, then object) -> POST /matches/{id}/argument

# Live mode (real OpenAI via LangChain, optional LangSmith):
USE_STUB_AGENTS=false OPENAI_API_KEY=sk-... uvicorn app.main:app --reload
```

## Frontend setup

```bash
cd frontend
npm install
npm run dev
```

The client expects the backend at `http://localhost:8000` (configurable via
`VITE_API_BASE`).

## Database

Apply the SQL in [`supabase/migrations`](supabase/migrations) to your Supabase
project (via the Supabase SQL editor, CLI, or MCP) before enabling
`USE_SUPABASE=true`.

## Security note

The Contradiction Map and all hidden testimony fields (`contradiction_key`,
`adds_statement`, `press_text`) are server-side only. All client-facing API
responses are built from stripped response models and are covered by a test that
asserts the map never appears in any payload.
