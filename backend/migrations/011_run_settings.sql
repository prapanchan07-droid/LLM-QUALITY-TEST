-- T17b: the connection settings each run was sent with, so that a comparison can
-- show what changed and a run can be continued later with the same settings.
-- Never the app's key; its address only as a fingerprint. Null: not known,
-- because the run is older than this column.
alter table runs add column if not exists connection_settings jsonb;
