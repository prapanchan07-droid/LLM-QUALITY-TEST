-- T35: who owns what, when sign-in is on. Null: nobody yet, which is the operator's.
-- Versions, suites, runs and comparisons belong to the owner of their app. A gate result
-- stays when its runs are deleted, so it has an owner of its own.
-- The ids are those of Supabase's users (auth.users). No foreign key: a plain Postgres,
-- as in the tests, has no such table.
alter table apps add column if not exists owner_id uuid;
alter table gate_verdicts add column if not exists owner_id uuid;
create index if not exists apps_owner_id on apps (owner_id);
create index if not exists gate_verdicts_owner_id on gate_verdicts (owner_id);
