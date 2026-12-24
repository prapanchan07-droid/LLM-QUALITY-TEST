-- T04b: one result per attempt, so that storing it again changes nothing,
-- and how many requests each attempt needed (FR-30).
create unique index if not exists results_attempt_key
    on results (run_id, test_case_id, repeat_index);

alter table results
    add column if not exists tries integer not null default 1;
