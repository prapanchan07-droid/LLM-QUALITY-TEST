-- T23: what the quality report says about questions that were held back when their
-- suite was made (excluded = true).
alter table test_cases
    add column if not exists suspect_reply text,  -- what the app said then. Null: nothing, or the suite is older
    add column if not exists suspect_part  text,  -- the part of the app that failed (app/core/root_cause.py)
    -- The owner says that the question is wrong, not the app. Then it does not count.
    add column if not exists question_wrong boolean not null default false;
