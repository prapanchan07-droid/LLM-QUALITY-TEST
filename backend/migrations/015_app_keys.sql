-- T37: the key of an app, entered on screen. Encrypted by the backend with AES-256-GCM and
-- QE_MASTER_KEY, which is not in the database. Never stored in plain text. A table of its
-- own, so that no query for apps can carry it along.
create table if not exists app_keys (
    app_id     uuid primary key references apps (id) on delete cascade,
    nonce      bytea not null,
    ciphertext bytea not null,
    updated_at timestamptz not null default now()
);
alter table app_keys enable row level security;
