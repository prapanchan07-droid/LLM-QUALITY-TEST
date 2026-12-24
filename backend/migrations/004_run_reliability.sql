-- T07b: record how evaluation went, and how many results a run should have.
alter table runs
    add column if not exists evaluation_status text
        check (evaluation_status in ('running', 'done', 'failed')),
    add column if not exists evaluation_error text,
    add column if not exists expected_results integer;
