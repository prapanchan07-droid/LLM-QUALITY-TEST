-- Initial schema (T01).

create table apps (
    id           uuid primary key default gen_random_uuid(),
    name         text not null,
    endpoint_url text not null,
    auth_type    text not null default 'bearer',
    -- Name of the environment variable holding the test key, never the key.
    auth_env_var text check (auth_env_var ~ '^[A-Z_][A-Z0-9_]*$'),
    profile      jsonb not null default '{}'::jsonb,
    created_at   timestamptz not null default now()
);

create table app_versions (
    id         uuid primary key default gen_random_uuid(),
    app_id     uuid not null references apps (id) on delete cascade,
    label      text not null,
    notes      text,
    created_at timestamptz not null default now(),
    unique (app_id, label)
);

create table test_suites (
    id         uuid primary key default gen_random_uuid(),
    app_id     uuid not null references apps (id) on delete cascade,
    name       text not null,
    pack       text not null,
    created_at timestamptz not null default now()
);

create table test_cases (
    id         uuid primary key default gen_random_uuid(),
    suite_id   uuid not null references test_suites (id) on delete cascade,
    category   text not null,
    input      jsonb not null,
    expected   jsonb,
    tags       text[] not null default '{}',
    created_at timestamptz not null default now()
);

create table runs (
    id             uuid primary key default gen_random_uuid(),
    app_version_id uuid not null references app_versions (id) on delete cascade,
    suite_id       uuid not null references test_suites (id) on delete cascade,
    status         text not null default 'pending',
    started_at     timestamptz,
    finished_at    timestamptz,
    cost_estimate  numeric(12, 6),
    created_at     timestamptz not null default now()
);

-- No unique (run_id, test_case_id): each case runs several times (NFR-2).
create table results (
    id           uuid primary key default gen_random_uuid(),
    run_id       uuid not null references runs (id) on delete cascade,
    test_case_id uuid not null references test_cases (id) on delete cascade,
    response     jsonb,
    latency_ms   integer check (latency_ms >= 0),
    error        text,
    created_at   timestamptz not null default now()
);

create table scores (
    id         uuid primary key default gen_random_uuid(),
    result_id  uuid not null references results (id) on delete cascade,
    metric     text not null,
    value      double precision,
    passed     boolean,
    judge      text,
    rationale  text,
    created_at timestamptz not null default now()
);

create table comparisons (
    id          uuid primary key default gen_random_uuid(),
    run_a_id    uuid not null references runs (id) on delete cascade,
    run_b_id    uuid not null references runs (id) on delete cascade,
    metric      text not null,
    delta       double precision not null,
    ci_low      double precision,
    ci_high     double precision,
    significant boolean,
    created_at  timestamptz not null default now()
);

create table gate_verdicts (
    id             uuid primary key default gen_random_uuid(),
    comparison_set jsonb not null,
    verdict        text not null check (verdict in ('pass', 'block')),
    reasons        jsonb not null default '[]'::jsonb,
    created_at     timestamptz not null default now()
);

create index on app_versions (app_id);
create index on test_suites (app_id);
create index on test_cases (suite_id);
create index on runs (app_version_id);
create index on runs (suite_id);
create index on results (run_id);
create index on results (test_case_id);
create index on scores (result_id);
create index on comparisons (run_a_id);
create index on comparisons (run_b_id);

-- Supabase exposes the public schema through its REST API. Enabling RLS with no
-- policies blocks that path; the backend connects as the table owner.
alter table apps          enable row level security;
alter table app_versions  enable row level security;
alter table test_suites   enable row level security;
alter table test_cases    enable row level security;
alter table runs          enable row level security;
alter table results       enable row level security;
alter table scores        enable row level security;
alter table comparisons   enable row level security;
alter table gate_verdicts enable row level security;
