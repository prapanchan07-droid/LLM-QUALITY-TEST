-- Archive apps without deleting their runs, comparisons, or gate results.
-- Without this column, listing apps still works and only archiving/restoring asks for migration 017.
alter table apps add column if not exists archived_at timestamptz;
create index if not exists apps_archived_at on apps (archived_at);
