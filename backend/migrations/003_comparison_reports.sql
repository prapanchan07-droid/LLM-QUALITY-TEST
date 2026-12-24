-- One row per comparison, holding the full result (T07). `comparisons` keeps one
-- row per metric and had nothing to group them by. run_a is the baseline,
-- run_b the candidate, as in `comparisons`.

create table comparison_reports (
    id         uuid primary key default gen_random_uuid(),
    run_a_id   uuid not null references runs (id) on delete cascade,
    run_b_id   uuid not null references runs (id) on delete cascade,
    verdict    text not null
        check (verdict in ('regression', 'improvement', 'no_change', 'inconclusive')),
    report     jsonb not null,
    created_at timestamptz not null default now()
);

alter table comparisons
    add column report_id uuid references comparison_reports (id) on delete cascade;

create index on comparison_reports (run_a_id);
create index on comparison_reports (run_b_id);
create index on comparisons (report_id);

alter table comparison_reports enable row level security;
