-- Courtroom Game MVP schema.
-- The authoritative match document (Spec 11.1 Case Ledger), including the
-- server-side Contradiction Map, is stored in `matches.document` (jsonb).
-- This data is server-side only and must never be exposed to clients directly;
-- the backend uses the service role key and strips hidden fields before responding.

create table if not exists public.matches (
    match_id   text primary key,
    status     text not null default 'created',
    state      text not null default 'CREATED',
    document   jsonb not null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Telemetry / traces (Spec 20). One row per agent invocation or objection.
create table if not exists public.traces (
    id         bigint generated always as identity primary key,
    match_id   text not null,
    arc_id     text,
    kind       text not null,
    data       jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists traces_match_id_idx on public.traces (match_id);
create index if not exists traces_kind_idx on public.traces (kind);

-- Defense in depth: enable RLS with no public policies so only the service role
-- (used by the backend) can read/write. The Contradiction Map must never be
-- reachable by anon/auth clients.
alter table public.matches enable row level security;
alter table public.traces enable row level security;
