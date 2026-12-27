-- T12b: the version of the rules that produced a score (app.judge.rules.RULE_VERSION).
-- The default is 1 for good: existing scores used version 1, and so does any
-- older copy of the code that does not write this column.
alter table scores add column if not exists rule_version integer not null default 1;
