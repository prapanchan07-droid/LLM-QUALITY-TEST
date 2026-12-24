-- T17: a daily message limit per app, counted here so that all servers and the
-- command line share the count.

-- Null: the default, 100 a day, or none for an app on localhost.
alter table apps
    add column if not exists daily_limit integer check (daily_limit >= 0);

-- One row per app that got a message, changed by one statement per claim.
create table if not exists app_usage (
    app_id  uuid primary key references apps (id) on delete cascade,
    day     date not null,         -- UTC
    sent    integer not null,      -- requests on that day
    granted integer not null,      -- of the last claim
    next_at timestamptz not null   -- when the next request may be sent (requests per minute)
);

alter table app_usage enable row level security;
