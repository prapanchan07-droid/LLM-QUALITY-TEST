# Schema

Tables are created in `backend/migrations/001_init.sql`. `backend/migrations/002_run_reproducibility.sql` adds columns to `runs` and `results`.

All tables have `id uuid` (primary key, `gen_random_uuid()`) and `created_at timestamptz not null default now()`; these are not repeated below. All foreign keys are `on delete cascade` and indexed. Row level security is enabled with no policies, so Supabase's REST API cannot read or write them; the backend connects as the table owner.

| Table | Columns | Relations and constraints |
|-------|---------|---------------------------|
| `apps` | name text, endpoint_url text, auth_type text (default `bearer`), auth_env_var text, profile jsonb | `auth_env_var` holds the NAME of the environment variable with the test key (uppercase identifier), never the key |
| `app_versions` | app_id uuid, label text, notes text | app_id -> apps; unique (app_id, label) |
| `test_suites` | app_id uuid, name text, pack text | app_id -> apps |
| `test_cases` | suite_id uuid, category text, input jsonb, expected jsonb, tags text[] | suite_id -> test_suites |
| `runs` | app_version_id uuid, suite_id uuid, status text (default `pending`), started_at, finished_at, cost_estimate numeric(12,6); from 002: model text, prompt_version text, dataset_version text, seed bigint, temperature float8, config jsonb | -> app_versions, test_suites. 002 columns are nullable (NFR-1) |
| `results` | run_id uuid, test_case_id uuid, response jsonb, latency_ms int, error text; from 002: repeat_index int not null default 0 | -> runs, test_cases; several rows per (run, case) are expected |
| `scores` | result_id uuid, metric text, value float8, passed boolean, judge text, rationale text | result_id -> results |
| `comparisons` | run_a_id uuid, run_b_id uuid, metric text, delta float8, ci_low float8, ci_high float8, significant boolean | both -> runs |
| `gate_verdicts` | comparison_set jsonb, verdict text, reasons jsonb | verdict is `pass` or `block` |

`schema_migrations` (filename, applied_at) is created by `scripts/apply_migration.py`.
