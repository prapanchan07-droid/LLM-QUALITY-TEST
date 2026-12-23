# Decisions

Newest first.

| Date | Decision | Reason | Alternatives rejected |
|------|----------|--------|-----------------------|
| 2026-12-23 | `psycopg` 3 with `psycopg-pool`, plain SQL | Small, direct, and migrations are already SQL; prepared statements off for Supabase's transaction pooler | SQLAlchemy, asyncpg |
| 2026-12-23 | Migration runner records applied files in `schema_migrations` | Re-running is safe | Re-running every file; Alembic |
| 2026-12-23 | RLS enabled with no policies on all tables | Supabase exposes `public` over REST; this closes it | Leaving RLS off; a separate schema |
| 2026-12-23 | Python 3.11, virtualenv in `.venv/`, `requirements.txt` | Default 3.8 on this machine is end-of-life | Python 3.8 or 3.14 |
| 2026-12-23 | `QE_API_KEY` replaces the `APP_TEST_KEY` placeholder | Name used in the SRS | Keeping `APP_TEST_KEY` |
| 2026-12-23 | `main` points at a baseline commit holding only docs and root files | Gives `t01-scaffold` a base to review against | Committing T01 to `main`; no `main` |
| 2026-12-23 | `docs/SRS.md` is the working requirements file; `SRS.docx` kept as the original | Agents can read and diff Markdown | Keeping only the Word file |
| 2026-12-23 | Reproducibility fields are columns on `runs`, plus `config jsonb` for the rest | NFR-1; queryable | Everything in one jsonb column |
| 2026-12-23 | Providers: Gemini `gemini-3.8-flash`, then Groq `openai/gpt-oss-120b`, then OpenRouter `openrouter/free`; names and limits in `models.yaml` | Order from FR-24; `openrouter/free` routes only to free models, so it survives model churn. It may pick a different model each call | Pinning `:free` model ids; Groq Llama models (shut down) |
| 2026-12-23 | Plain `httpx` for all providers; `jsonschema` and `pyyaml` added | Three small classes, no vendor SDKs | Provider SDKs |
| 2026-12-23 | Synchronous client, thread-safe | Matches the `complete()` signature; async code can use a thread | Async client |
| 2026-12-23 | Non-retryable errors (400, 401, 403) and a `Retry-After` over 30 s fall through without waiting | Waiting cannot help | Backoff on every error |
| 2026-12-23 | Cache key excludes purpose and model | T03 brief: provider-independent prompt, system, schema, seed | Including model |
| 2026-12-23 | Only `QE_API_KEY` or `*_TEST_KEY` variables can be sent to an app, and redirects are not followed | The unauthenticated API chooses both the variable and the address; this stops platform secrets being sent out | Allowing any variable name |
| 2026-12-23 | The key is replaced with `[REDACTED]` in everything an adapter returns | An app can echo the Authorization header | Trusting the app |
| 2026-12-23 | `endpoint_url` is the full chat URL; field mapping lives in `apps.profile.http` | No schema change; works for any path | Appending `/chat`; new columns |
| 2026-12-23 | Timeouts and 429 are recorded as errors without retry | T04 brief: retry only 5xx and connection errors | Retrying as FR-30 describes (see QUESTIONS 6) |
| 2026-12-23 | Runs execute as FastAPI background tasks; storage behind a `Repository` interface | Smallest option; tests use an in-memory fake | A job queue |
