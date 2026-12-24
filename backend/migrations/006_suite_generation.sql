-- T06: how a suite was generated (NFR-1) and cases held back as suspect.
alter table test_suites
    add column if not exists metadata jsonb,
    add column if not exists generation_status text
        check (generation_status in ('running', 'done', 'failed')),
    add column if not exists generation_error text;

alter table test_cases
    add column if not exists excluded boolean not null default false,
    add column if not exists suspect_reason text;
