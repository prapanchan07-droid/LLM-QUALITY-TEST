-- T42: the owner says that a verdict of the LLM judge is wrong. The verdict stays in
-- scores; this row keeps what it was, so it survives a new evaluation, which replaces
-- the scores. No release decision reads this table. Without it, only marking a verdict
-- is not available.
create table if not exists judge_corrections (
    result_id       uuid not null references results (id) on delete cascade,
    metric          text not null,
    reason          text not null check (char_length(reason) between 1 and 500),
    -- The verdict that was called wrong. The owner's is the opposite of judge_passed.
    judge           text not null,
    judge_passed    boolean not null,
    judge_rationale text,
    created_at      timestamptz not null default now(),
    primary key (result_id, metric)
);
alter table judge_corrections enable row level security;
