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
| 2026-12-23 | Q6 resolved: timeouts count as availability and latency failures and are not retried; HTTP 401, 403 and 404 are platform or config errors and not scored; 5xx and connection errors are infrastructure errors, excluded from scoring and reported separately; the FR-30 warm-up and 429 retry is a later task T04b | Human decision | Retrying timeouts |
| 2026-12-23 | Q7 resolved: one admin key QE_ADMIN_KEY as a Bearer token is added with T08; until then the API runs on 127.0.0.1 only | Human decision | Authentication in T04 or T05 |
| 2026-12-23 | 408 and 429 are `infra_error`; other 4xx, a missing key variable and a missing reply field are `config_error`; unknown errors are `infra_error` | Q6 did not list them; none should count against the app's quality (FR-30) | Scoring them as failures |
| 2026-12-23 | An answered result also gets `availability` passed=true | Without it the availability pass rate could only be 0 | Rows for timeouts only |
| 2026-12-23 | Overall pass rate is per result (all its scores pass); results awaiting a verdict count on their rules and are reported as `unjudged` | Keeps the number meaningful without an LLM; consumers can block on `unjudged` | Dropping unjudged results |
| 2026-12-23 | Judge model is Gemini `gemini-3.6-flash`; request timeout 120 s | 3.8-flash returned 503 or timed out; 3.6-flash judged 5 results in 24 s | Waiting for 3.8-flash |
| 2026-12-24 | Migration 003: `comparison_reports` holds the full result as jsonb; `comparisons` rows link to it | `comparisons` is one row per metric with nothing to group or return them | Recomputing on GET (scores can be replaced); jsonb on every metric row |
| 2026-12-24 | The 10-case floor applies per metric | A verdict from 1 or 4 cases is not honest | Applying it to the run's total cases |
| 2026-12-24 | A second, 38-case mock-app suite for comparisons; the 10-case suite is unchanged | Every rule metric needs at least 10 cases | Editing the 10-case suite |
| 2026-12-24 | Flaky cases are excluded from rates, delta and verdict, with `delta_including_flaky` and a warning | T07 brief; the extra number shows what exclusion hides | Averaging flaky cases into the verdict |
| 2026-12-24 | Latency percentiles are over per-case mean latency, paired bootstrap | Repeats averaged first, as for pass rates | Percentiles over all attempts |
| 2026-12-24 | Scores are written with one multi-row insert | Row-by-row took over 5 minutes for about 700 rows on Supabase | One round trip per row |
| 2026-12-24 | Pooled connections are autocommit; multi-statement writes open `conn.transaction()` | Each call cost three 220 ms round trips; five 38-case evaluations took 100 to 127 s under polling | A larger pool (the session pooler's client limit is shared by every local process) |
| 2026-12-24 | A result write and the final status write are retried once after `PoolTimeout` | No connection was obtained, so a retry cannot duplicate a row | Retrying other database errors (the write may have happened) |
| 2026-12-24 | A `failed` run keeps its partial results; it can be evaluated and compared, marked `incomplete` and warned about | The results are real; hiding them loses information | 409 on evaluate; deleting partial results |
| 2026-12-24 | `expected_results` is stored when the run is created | The suite can change later | Counting the suite's cases at read time (still the fallback for old runs) |
| 2026-12-24 | `evaluation_status` and the exception type only are stored and logged | Messages can contain URLs or keys | Storing the message |
| 2026-12-24 | `gate_verdicts.comparison_set` links the comparison and holds the applied policy and warnings | The existing columns are enough | A migration with a foreign key |
| 2026-12-24 | "Inconclusive" is decided over the gated metrics only | A judge metric with 1 case, or latency, would otherwise block every release | Using the comparison's overall verdict |
| 2026-12-24 | The rule metric `latency` is reported, never gated | T08 brief; T07 showed latency is noise | Gating on `max_latency_ms` failures (timeouts still fail `availability`) |
| 2026-12-24 | Admin key is checked in ASGI middleware, inside CORS | Covers `/docs` and unknown paths; a 401 stays readable in the browser | A per-route dependency |
| 2026-12-24 | `gate.py` uses the standard library only; the CLI needs `httpx` | `--report` and the GitHub Action need no server packages | Importing the comparator (NumPy, SciPy) |
| 2026-12-24 | The comparison report records `runs.{side}.attempts` and `incomplete` | The gate must work from a saved report | Querying the runs again |
| 2026-12-24 | `DATABASE_URL` should use Supabase's transaction pooler (port 6543) (Q10) | The session pooler allows 15 clients; the transaction pooler worked with `select ... for update`, transactions, pipeline mode and batched inserts (prepared statements were already off) | A `DB_POOL_MAX` setting |
| 2026-12-24 | `db.connection()` pings each connection and hands dead ones back at once | `psycopg_pool`'s `check=` sleeps 1, 2, 4... s per dead connection, so five dead ones pass the 30 s timeout | `check=ConnectionPool.check_connection`; no check |
| 2026-12-24 | Retry once after `OperationalError` only for reads and repeatable writes; run, comparison and gate ids are chosen by the client, with `on conflict do nothing` | A retry after a lost reply cannot duplicate | Retrying every statement; no retry of inserts |
| 2026-12-24 | App and version and suite creation are not retried | A repeat could create a second row | Client ids there too (not needed for runs or gates) |
| 2026-12-24 | Other 5xx keep T04's two retries; a warm-up goes to `/health` without the key | The brief lists 429, 502, 503, 504 and connection errors | Treating every 5xx alike |
| 2026-12-24 | Comparison and summary read through `load_runs` (one connection, pipeline mode, no replies); the report and its rows are one SQL statement | `POST /gate` took 17 to 20 s; the bootstrap was only 0.3 s of it | Vectorising the bootstrap; caching across requests |
| 2026-12-24 | Generator: the model proposes questions; code sets the checks. `must_contain` strings must occur in the seed fact, forbidden markers are added by code and never sent to the LLM | A model-written expectation could be wrong or leak a secret | Letting the model write `expected` |
| 2026-12-24 | A case the app fails with no fault is stored with `excluded = true`; runs skip excluded cases and `dataset_version` covers the included ones | Suspects stay reviewable without failing every gate | Deleting them; a second suite |
| 2026-12-24 | Gemini generate model is `gemini-3.6-flash` | `gemini-3.8-flash` answered HTTP 503 | Waiting; Groq or OpenRouter (no keys) |
| 2026-12-24 | The bootstrap resamples groups of cases (`group_key`), and under 10 groups is inconclusive (Q11) | Rewordings of one fact are not independent evidence; resampling cases gave ranges that were too narrow | Keeping case resampling; one case per fact (too few cases) |
| 2026-12-24 | LLM refusals and injections and edge inputs have no group | They come from no single fact or template | One group per category (would leave too few groups) |
| 2026-12-24 | `statement_timeout` is set per transaction with `set_config(..., true)` in the same pipeline as the statement | The transaction pooler ignores the startup option, and a session `SET` would reach other clients | `options=-c ...`; `alter role`; an explicit transaction per statement (two more round trips) |
| 2026-12-24 | The client also limits its waits: 3 s for the liveness check, 35 s for a reply, 20 s in all for a working connection | A server-side timeout cannot help when the network goes silent; 20 s lets the API answer 503 before a client's 30 s limit | TCP keepalives alone (did not end the wait); a watchdog thread |
| 2026-12-24 | `psycopg` is at least 3.3.11 | The limit uses the `timeout` argument of `Connection.wait` | Copying psycopg's wait loop |
| 2026-12-24 | `GET /apps` returns id, name and created_at only | Lists must not show the key variable's name (T06c brief), although Antigravity asked for `endpoint_url` and `auth_env_var` | Returning the whole row |
| 2026-12-24 | Root causes are computed in the comparison from stored scores, errors and categories, and saved in the report (T12a) | No migration, no LLM call, and old runs get labels when they are compared again | A column on `results` or `scores` |
| 2026-12-24 | One label per case, causes before effects (`wrong_language` before `missing_fact`), with `failed_checks` next to it | A fact written in words is missing because the language is wrong, never the reverse | Several labels per case (counts would not add up) |
| 2026-12-24 | `unsupported_claim` was added to the labels in the T12a brief | A failed `faithfulness` verdict would otherwise be `other`, although it is the main failure of a RAG app | `other` |
| 2026-12-24 | `language` fails on any letter of a script that the expected language does not use; Latin is always allowed (Q13, T12b) | Catches replies that mix scripts; brand names and units are often in Latin letters | A share limit such as 5% (one more number to choose, and a short foreign phrase would pass) |
| 2026-12-24 | Every score stores the rule version, and a comparison of different versions is inconclusive as a whole | A changed rule looks like a changed app. Judge scores depend on the rules too, because the judge sees only replies that passed them | A version per metric; a warning only |
| 2026-12-24 | `rule_version` defaults to 1 in the database for good | Older code that does not write the column scores with version 1 | A nullable column |
| 2026-12-24 | Suite generation and discovery use Groq, then OpenRouter, and never Gemini | Gemini's free tier has 20 requests a day for this model, and one suite can take 10 or more; the judge needs them | Gemini as the last fallback (it would still be used up on a bad day) |
| 2026-12-24 | Judge metrics are inconclusive unless one model gave all verdicts of both runs | Models differ in strictness, which looks like a change in the app | A warning only (as before) |
| 2026-12-24 | The judge uses Gemini only. Replies over its quota stay unjudged (Q14) | T11 calibrates only this model, and verdicts of two models cannot be compared | Groq and OpenRouter as fallback (until T06e) |
| 2026-12-24 | After 2 batches in a row without an answer the judge sends nothing more in that evaluation, but still reads stored verdicts | With the quota used up, a run of 624 replies kept asking for 24 to 39 minutes (simulated); now it ends after 4 to 5 | Stopping at the first refusal (one busy moment would end it); a cap of 20 a day in `models.yaml` (our day starts at midnight UTC, Gemini's at midnight Pacific time) |
| 2026-12-24 | A stored LLM reply counts only while its provider is in the purpose's list | Otherwise an old fallback verdict would come back from the cache | The provider in the cache key (all stored replies would be lost); deleting the cache by hand |
| 2026-12-24 | Every unfinished run, evaluation and suite generation has a row in `jobs`. The server that works on it renews the row every 10 s, and every API server marks jobs as failed whose row stays unchanged (T14) | Tells a stopped server from a slow one, also with several servers on one database | A maximum duration (would fail slow jobs); failing everything unfinished at start-up (would fail the jobs of other servers); database session locks (the transaction pooler on port 6543 has no sessions) |
| 2026-12-24 | The watcher counts checks without a renewal (6, 20 s apart) and does not compare `beat_at` with the clock | After sleep or a database outage a live server renews its rows before enough checks have passed | "Older than two minutes" |
| 2026-12-24 | The lists of comparisons and gates read only the columns they return | `GET /comparisons` loaded every full report and took 12 to 17 s | Paging |
