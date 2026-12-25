# Schema

Tables are created in `backend/migrations/001_init.sql`. `backend/migrations/002_run_reproducibility.sql` adds columns to `runs` and `results`; `backend/migrations/003_comparison_reports.sql` adds `comparison_reports` and `comparisons.report_id`; `backend/migrations/004_run_reliability.sql` adds evaluation columns and `expected_results` to `runs`.

All tables except `jobs` and `app_usage` have `id uuid` (primary key, `gen_random_uuid()`) and `created_at timestamptz not null default now()`; these are not repeated below. All foreign keys are `on delete cascade` and indexed. Row level security is enabled with no policies, so Supabase's REST API cannot read or write them; the backend connects as the table owner.

| Table | Columns | Relations and constraints |
|-------|---------|---------------------------|
| `apps` | name text, endpoint_url text, auth_type text (default `bearer`), auth_env_var text, profile jsonb; from 010: daily_limit integer (nullable) | `auth_env_var` holds the NAME of the environment variable with the test key (uppercase identifier), never the key. `profile.http` holds the connection settings (`docs/API.md`), `profile.forbidden` more forbidden phrases. `daily_limit` null: 100 a day, or none if the address is on localhost |
| `app_versions` | app_id uuid, label text, notes text | app_id -> apps; unique (app_id, label) |
| `test_suites` | app_id uuid, name text, pack text; from 006: metadata jsonb, generation_status text (`running`, `done`, `failed`), generation_error text | app_id -> apps |
| `test_cases` | suite_id uuid, category text, input jsonb, expected jsonb, tags text[]; from 006: excluded boolean not null default false, suspect_reason text; from 007: group_key text (nullable: the fact or template a case rephrases) | suite_id -> test_suites |
| `runs` | app_version_id uuid, suite_id uuid, status text (default `pending`), started_at, finished_at, cost_estimate numeric(12,6); from 002: model text, prompt_version text, dataset_version text, seed bigint, temperature float8, config jsonb; from 004: evaluation_status text (`running`, `done`, `failed`), evaluation_error text, expected_results integer; from 009: error text (why the run failed); from 011: connection_settings jsonb (nullable) | -> app_versions, test_suites. 002 columns are nullable (NFR-1). `connection_settings` is how the run was sent, see below. `started_at` is the first start: continuing a run does not change it |
| `results` | run_id uuid, test_case_id uuid, response jsonb, latency_ms int, error text; from 002: repeat_index int not null default 0; from 005: tries int not null default 1, unique (run_id, test_case_id, repeat_index) | -> runs, test_cases; several rows per (run, case) are expected ; one per repeat |
| `scores` | result_id uuid, metric text, value float8, passed boolean, judge text, rationale text; from 008: rule_version integer not null default 1 | result_id -> results. `rule_version` is `app.judge.rules.RULE_VERSION`; the default marks scores from before T12b. 4 is the version from T19b on |
| `comparisons` | run_a_id uuid, run_b_id uuid, metric text, delta float8, ci_low float8, ci_high float8, significant boolean; from 003: report_id uuid | both -> runs (run_a baseline, run_b candidate); report_id -> comparison_reports. No row for a metric with no comparable case |
| `comparison_reports` (003) | run_a_id uuid, run_b_id uuid, verdict text, report jsonb | baseline and candidate run; verdict is `regression`, `improvement`, `no_change` or `inconclusive`; `report` is the full API result; from T12a it holds `root_causes` |
| `gate_verdicts` | comparison_set jsonb, verdict text, reasons jsonb | verdict is `pass` or `block` |
| `app_usage` (010) | app_id uuid, day date (UTC), sent int, granted int, next_at timestamptz | primary key app_id -> apps. At most one row per app: the messages sent to it on `day`. `next_at` is when the next one may go (`requests_per_minute`); `granted` belongs to the last claim |
| `jobs` (009) | kind text (`run`, `evaluation`, `generation`), target_id uuid (the run, or the suite being generated), beat_at timestamptz | primary key (kind, target_id), no foreign key. One row per unfinished job, written and removed together with its status. `beat_at` is its last sign of life |

`gate_verdicts.comparison_set` (T08) holds `comparison_id`, `baseline_run_id`, `candidate_run_id`, `policy` and `warnings`. No migration was needed.

`comparison_reports.report.root_causes` (T12a) holds `baseline`, `candidate` and `change` (failed cases per label), `grew_most`, and `cases` with a `root_cause` for every failed case. Labels: `empty_reply`, `leaked_instruction`, `off_topic_answer` (from T19b), `wrong_language`, `missing_fact`, `unsupported_claim`, `availability`, `other`, `config_or_infra`. The rules are in `docs/API.md`. They are computed from `scores`, `results.error` and `test_cases.category`, so no migration was needed. Older reports do not have the key; comparing the same runs again adds it.

`comparison_reports.report.single_failures` (T16) holds `min_replies`, `facts`, `broken_facts`, `forbidden_phrases` and `built_in_phrases`, as described in `docs/API.md`. They are read from the stored `scores.rationale` of failed `contains` and `not_contains` checks, so no migration and no new evaluation was needed.

**Counting messages (010).** A job claims its messages before it sends them, with one `insert ... on conflict do update` that returns how many it may send. Two servers that claim at the same time wait for each other's row, so `sent` never passes the limit. An app without a limit and without a pace is counted once, when a job ends.

**Settings of a run (011, T17b).** `runs.connection_settings` is written once, when the run starts. It holds the connection settings of the app with their defaults. `endpoint_url` in it is not the address but a fingerprint (the first 12 characters of its SHA-256), which only shows whether the address changed. The key is replaced by `[REDACTED]` if a setting should contain it, and the name of the key's variable and `health_url` are left out. Null for older runs. `comparison_reports.report.settings_changed` lists what differs between two runs.

`schema_migrations` (filename, applied_at) is created by `scripts/apply_migration.py`.
