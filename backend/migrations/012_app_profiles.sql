-- T18: what an app should know, one row per fact. The rest of its profile
-- (purpose, languages, topics, secret phrases, tools) stays in apps.profile.
create table if not exists app_facts (
    id              uuid primary key default gen_random_uuid(),
    app_id          uuid not null references apps (id) on delete cascade,
    nr              bigint generated always as identity,  -- the order they were found in
    question        text not null,
    answer          text not null,
    required        jsonb not null default '[]',  -- as must_contain in test_cases.expected
    language        text not null check (language in ('en', 'ta', 'hi')),
    source_kind     text not null check (source_kind in ('document', 'system_prompt', 'chatbot', 'owner')),
    source_name     text,     -- of a document
    sentence        text,     -- where the fact is from, word for word
    confirmed       boolean not null default false,  -- by the owner: only then can it make a reply wrong
    edited          boolean not null default false,  -- by the owner: a new draft leaves it alone
    same_twice      boolean,  -- asked twice, the app said the same. Null: not asked twice
    second_question text,
    second_answer   text,
    conflicts_with  jsonb not null default '[]',  -- ids of facts that say something else
    created_at      timestamptz not null default now()
);

create index if not exists app_facts_app_id_nr_idx on app_facts (app_id, nr);
alter table app_facts enable row level security;

-- The last draft of each app. The documents it was made from are not stored.
create table if not exists profile_drafts (
    id         uuid primary key references apps (id) on delete cascade,  -- the app
    status     text not null check (status in ('running', 'done', 'failed')),
    error      text,
    about      jsonb,  -- suggested purpose, languages, topics and so on
    report     jsonb,  -- what was dropped or left out, and why
    started_at timestamptz not null default now()
);

alter table profile_drafts enable row level security;

-- A draft is a background job as well (app/core/jobs.py). Its target is the app.
alter table jobs drop constraint if exists jobs_kind_check;
alter table jobs add constraint jobs_kind_check
    check (kind in ('run', 'evaluation', 'generation', 'profile'));
