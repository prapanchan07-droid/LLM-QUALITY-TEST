-- T14: background jobs that have not finished. Whoever works on a job renews
-- `beat_at` every few seconds. When that stops, its server has stopped, and any
-- API server marks the job as failed (app/core/jobs.py).
create table if not exists jobs (
    kind      text not null check (kind in ('run', 'evaluation', 'generation')),
    target_id uuid not null,  -- the run, or the suite being generated
    beat_at   timestamptz not null default now(),
    primary key (kind, target_id)
);

alter table jobs enable row level security;

-- Why a run failed, like evaluation_error and generation_error.
alter table runs add column if not exists error text;

-- Once: jobs that stopped before this table existed. With a row that nobody
-- renews, they are marked as failed too. Only those without any progress for 3
-- hours: an older server may still work on a newer one. (Results of a live run
-- are at most a few minutes apart.)
insert into jobs (kind, target_id)
select 'run', r.id from runs r
where r.status in ('pending', 'running') and r.created_at < now() - interval '3 hours'
  and not exists (
      select 1 from results x where x.run_id = r.id and x.created_at > now() - interval '3 hours')
union all
select 'generation', s.id from test_suites s
where s.generation_status = 'running' and s.created_at < now() - interval '3 hours'
on conflict (kind, target_id) do nothing;
