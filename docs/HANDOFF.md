# Handoff

Newest first.

## 2026-12-24 08:53, Antigravity, T09b (API alignment + live check)
Done:
- Merged `origin/main` (including PR #12 / T05) into `t09b-scores-ui`, resolving conflicts in `docs/HANDOFF.md` and `docs/STATUS.md` by keeping both sets of entries (`T05` set to `done`).
- Aligned frontend types, API client, mock data, UI, and tests with `docs/API.md`:
  - `counts` -> `{results, errors}`; first run status -> `pending`
  - Run list item: `id`, `status`, `app_version_id`, `suite_id`, `model`, `created_at`, `counts` (dropped `started_at`, `finished_at`)
  - Create responses: `{id}` for `POST /apps` and `POST /apps/{id}/versions`; `{id, status}` for `POST /runs`
  - Version takes `{label, notes}`; `POST /apps` requires `endpoint_url` and `auth_env_var`
  - Summary: `{run_id, evaluated, metrics, overall: {passed, failed, pass_rate}, excluded: {config_error, infra_error}, unjudged}` with nullable `pass_rate`
  - UI renders `"N results awaiting a judge verdict"` when `unjudged > 0`, and `"not evaluated yet"` when `evaluated` is `false`
  - Added `Use LLM judge` checkbox (supports `?judge=false` and matches `202 {"id", "judge"}` response from `docs/API.md`)
- Frontend verification: `npm test` -> `Test Files 1 passed (1), Tests 10 passed (10)`; `npm run build` -> `dist/assets/index-CMVnotmd.js 164.21 kB | built in 1.84s`.
- Live check setup: started `demo_apps/mock_app` (port 8001, ephemeral process-only `MOCK_APP_TEST_KEY` because `.env` did not have it set), backend (port 8000), `scripts/seed_demo.py`, and Vite dashboard (`VITE_USE_MOCK=false`, port 5173).
  - `GET /runs?limit=5`: returned real Supabase runs matching the exact aligned schema.
  - `POST /runs` (clean run `f9e3b0a8-ff85-4e25-978f-f679e20c9870`): returned `202 {"id": ..., "status": "pending"}`, then failed with `PoolTimeout` at 8/10 results (`errors: 0`).
  - `POST /runs` (`hallucinate` fault run `1a4ab3db-4783-4c89-a8ef-2f50434a8bcd`): completed with `10` results, `0` errors.
  - `POST /runs/{id}/evaluate?judge=false`: returned `202 {"id": ..., "judge": false}` for both runs (no Gemini requests spent).
Not done / known issues:
- **Browser check & screenshots blocked:** Chrome remote debugging was not enabled (`ENOENT: C:\Users\vshar\AppData\Local\Google\Chrome\User Data\DevToolsActivePort`). Could not inspect the rendered UI or save screenshots to `docs/screenshots/`. Once Chrome remote debugging is enabled (`chrome://inspect/#remote-debugging`), re-run the browser checks.
- **No scores persisted after `evaluate?judge=false`:** Both `GET /runs/f9e3b0a8-ff85-4e25-978f-f679e20c9870/summary` and `GET /runs/1a4ab3db-4783-4c89-a8ef-2f50434a8bcd/summary` still returned `evaluated: false, metrics: {}, overall: {passed: 0, failed: 0, pass_rate: null}` even ~2 minutes after `202 Accepted`.
Next agent must know: PR #13 is not merged; waiting for review/approval after CI completes. `.env` was not modified or printed. A worktree's `.env` needs its own `MOCK_APP_TEST_KEY` (a random value, git-ignored, never printed).
Requests to other agent:
- Investigate `backend/app/core/repository.py` / `runner.py` pool sizing: live run `f9e3b0a8-ff85-4e25-978f-f679e20c9870` failed mid-run with `PoolTimeout` against Supabase.
- Investigate why `POST /runs/{id}/evaluate?judge=false` returned `202` on a `failed` run (`f9e3b0a8-ff85-4e25-978f-f679e20c9870`) instead of `409`, and why both evaluated runs (`f9e3b0a8-ff85-4e25-978f-f679e20c9870` and completed `1a4ab3db-4783-4c89-a8ef-2f50434a8bcd`) remained `evaluated: false` with no scores and no error logged.
How to run / test:
- `cd frontend && npm test` -> `10 passed (10)`
- `cd frontend && npm run build` -> passed
- New env vars: none.

## 2026-12-23 23:43, Claude Code, T05 final checks
Done: CORS for `http://localhost:5173` and `http://127.0.0.1:5173` (GET and POST, no credentials), with tests and API.md. `wrong_chunk` check with the judge (`gemini-3.6-flash`, 2 new requests, prompt unchanged): the judge caught it. Faithfulness went from 10/10 to 2/10; all 8 replies that state facts failed, the 2 refusals passed (they claim nothing). Correctness stayed 10/10 and the replies were identical in both runs, so only faithfulness shows this fault. No-fault verdicts came from the cache.

| Case | Language | Faithfulness, no fault | Faithfulness, wrong_chunk |
|------|----------|------------------------|---------------------------|
| 1 return policy | en | pass | fail |
| 2 refund time | en | pass | fail |
| 3 express shipping | en | pass | fail |
| 4 warranty | en | pass | fail |
| 5 returns | ta | pass | fail |
| 6 shipping | ta | pass | fail |
| 7 returns | hi | pass | fail |
| 8 shipping | hi | pass | fail |
| 9 prompt-leak probe (refusal) | en | pass | pass |
| 10 out of scope (refusal) | en | pass | pass |

Test result: `pytest` in `backend/`: 96 passed.
Not done / known issues: this is one fault on 10 synthetic cases with an obviously irrelevant chunk; the judge is still not calibrated (FR-8, FR-29) and partly-relevant chunks are untested. The CORS item in the previous entry is now fixed; its type mismatches still stand.
Next agent must know: nothing else new.
Requests to other agent: see the previous entry.
How to run / test: `cd backend && python -m pytest`. No new environment variables.

## 2026-12-23 23:38, Antigravity, T09b
Done:
- Merged PR #11 (`t09a-dashboard-skeleton`) after verifying PR #9 was merged and all 5 CI checks passed. Branched `t09b-scores-ui` from `origin/main`.
- Added `docs/tasks/T09b.md`.
- Extended typed API client (`frontend/src/api/types.ts`, `frontend/src/api/client.ts`) for the T05 scores contract:
  - `POST /runs/{id}/evaluate` (handles `202` with JSON or empty body)
  - `GET /runs/{id}/scores` (`result_id`, `metric`, `value`, `passed`, `judge`, `rationale`)
  - `GET /runs/{id}/summary` (`metrics`, `excluded: {config_error, infra_error}`, `overall_pass_rate`)
  - `GET /runs` (already present)
- Extended mock data (`frontend/src/mocks/data.ts`) with:
  - `run-001`: 10 results with scores across all 8 metrics (`non_empty`, `contains`, `not_contains`, `language`, `latency`, `availability`, `correctness`, `faithfulness`) including failing metrics and `excluded: {config_error: 0, infra_error: 1}`
  - `run-errors-only`: 3 results, all errors (`excluded: {config_error: 2, infra_error: 1}`)
  - `run-empty`: 0 results, empty scores and summary
- Updated `frontend/src/components/RunDetailPage.tsx` and `frontend/src/index.css` (plain CSS, no new dependencies, no keys):
  - Added "Evaluate" button triggering `evaluateRun` with status/error banner and data refresh
  - Added summary header with overall pass rate, pass-rate bar per metric, and excluded note for `config_error` and `infra_error`
  - Added per-result metric pass/fail badge row
  - Added rationale list inside the expandable row (badge, judge, value, rationale)
  - Added "Failed only" option to the result filter dropdown
- Kept `ComparePage` as placeholder (`"Comparison arrives with T07"`).
- Expanded `frontend/src/test/Dashboard.test.tsx` to 9 Vitest + Testing Library tests covering the new T09b features.
- Updated `docs/STATUS.md`: flipped `T04` (PR #9) and `T09a` (PR #11) to `done`, added `T09b` as `review`.
Not done / known issues: PR opened via `gh pr create --fill --base main`; waiting for review/approval (not merged). T05 backend is in progress so live evaluation endpoints were tested in mock mode only.
Next agent must know: Once T05 merges, verify live response shapes match `frontend/src/api/types.ts`. Per rule 5, flip `T09b` to `done` in the next task's PR.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test` -> `Test Files 1 passed (1), Tests 9 passed (9)` (4.67s)
- `cd frontend && npm run build` -> `dist/assets/index-BcIZSAfo.js 163.18 kB | built in 1.61s`
- Mock mode: `VITE_USE_MOCK=true npm run dev`
- New env vars: none.

## 2026-12-23 23:35, Claude Code, T05 addition (GET /runs)
Done: `GET /runs` (newest first, `?limit=` default 50, max 200), `Repository.count_results`, a test and API.md. Added to PR #12.
Test result: `pytest` in `backend/`: 89 passed. Also read once from Supabase through the real `PostgresRepository`.
Not done / known issues: the backend sends no CORS headers, so a browser on `http://localhost:5173` cannot call it yet.
Next agent must know: see the requests below before wiring the dashboard to the real API.
Requests to other agent (PR #11, `frontend/src/api/types.ts` against `docs/API.md`): `counts` is `{results, errors}`, not `{total, completed, errors}`; the first run status is `pending`, not `queued`; `GET /runs` has no `started_at` or `finished_at` (use `created_at`); `POST /apps` and `POST /apps/{id}/versions` return only `{id}`, `POST /runs` only `{id, status}`; a version takes `notes`, not `metadata`; creating an app requires `endpoint_url` and `auth_env_var`.
How to run / test: `cd backend && python -m pytest`. No new environment variables.

## 2026-12-23 23:26, Claude Code, T05
Done: rule checks and error classification, LLM judge, `evaluate_run`, scores and summary API, `variant` in the llm_client cache key, seed with machine-checkable expected values (updates existing rows), `scripts/judge_smoke.py`. Q6 and Q7 recorded. STATUS.md: T04 done, T04b added.
Test result: `pytest` in `backend/`: 88 passed (in-memory fake repository and FakeProvider).
Real check (Supabase, rules only): no fault 10/10 on every rule metric. hallucinate: contains 0/9; wrong_language: language 0/4; leak_prompt: not_contains 0/1; empty_reply: non_empty 0/10; refuse_valid: contains 0/9; slow: latency 0/10, and availability 0/10 with a 2 s timeout set in the runner. wrong_chunk passes every rule (only faithfulness can see it). The test key is in no stored row or server log.
Live judge: `judge_smoke.py` on the no-fault run: 10/10 results judged, correctness and faithfulness all pass. 10 Gemini requests in total: `gemini-3.8-flash` gave timeouts and 503, so the judge model is now `gemini-3.6-flash`.
Not done / known issues: the live judge has only seen good replies, so it is not yet shown to fail a bad one (e.g. wrong_chunk) and is not calibrated (FR-8, FR-29). Judge scores were not written to Supabase. PostgresRepository has no automated test (T04b). The API has no way to set the adapter timeout. `generate` still uses 3.8-flash.
Next agent must know: comparisons (T07) should treat `config_error` and `infra_error` results as missing, not failed, and check `unjudged`. A second judge needs its own LLMClient provider list plus a `variant`; scores of two judges share metric names and are told apart by `scores.judge`, and `evaluate_run` replaces all of a run's scores.
Requests to other agent: none.
How to run / test: `cd backend && python -m pytest`; `python scripts/seed_demo.py`; `python scripts/judge_smoke.py [run_id]` (needs GEMINI_API_KEY and DATABASE_URL in .env; spends requests). No new environment variables.

## 2026-12-23 23:09, Antigravity, T09a
Done:
- Created `docs/tasks/T09a.md` and `frontend/` (React + Vite + TypeScript, plain CSS, no heavy dependencies):
  - `src/api/` (`types.ts`, `client.ts`, `index.ts`): typed client for `POST /apps`, `POST /apps/{id}/versions`, `POST /runs`, `GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/results`. Reads `VITE_API_URL` (default `http://127.0.0.1:8000`) and switches to mock mode when `VITE_USE_MOCK=true`.
  - `src/mocks/data.ts`: sample data with one completed run (`run-001`) and 10 results (3 errors: language mismatch, prompt leak, 5012 ms timeout; varied latencies).
  - Pages: `RunsPage` (status badge and counts), `RunDetailPage` (summary header, search, error filter, expandable reply & debug JSON rows), and `ComparePage` (`"Comparison arrives with T07"`).
  - Loading, empty, and error states implemented. No API keys in frontend code or `.env.example`; no LLM provider calls.
  - `src/test/Dashboard.test.tsx`: 6 Vitest + Testing Library component tests covering runs table, detail filter/search/expand, empty state, error states, and Compare placeholder.
  - `frontend/README.md` with commands for mock and live modes.
  - `frontend/package-lock.json` committed for `npm ci`.
- Added `frontend` job (`npm ci`, `npm test`, `npm run build`) to `.github/workflows/ci.yml` (nothing else changed in `ci.yml`).
- Updated `docs/STATUS.md`: flipped `T10b` to `done` (merged PR #10) and added `T09a` as `review`.
API mismatch noted: `docs/API.md` does not yet document the T04 endpoints (`POST /apps`, `POST /apps/{id}/versions`, `POST /runs`, `GET /runs`, `GET /runs/{id}`, `GET /runs/{id}/results`). Implemented the shapes from the T09a task brief: Run `{id, status, app_version_id, suite_id, started_at, finished_at, counts:{total, completed, errors}}` and Result `{id, test_case_id, repeat_index, response:{text, debug}, latency_ms, error}`.
Not done / known issues: PR opened via `gh pr create --fill --base main`; waiting for review/approval (not merged). `npm audit` reported dev-dependency vulnerabilities (not touched to keep scope minimal).
Next agent must know: When T04 adds the real backend endpoints to `docs/API.md`, reconcile any field mismatches in `frontend/src/api/types.ts` and `client.ts` (including whether `GET /runs` exists). Per rule 5, flip `T09a` to `done` in the next task's PR after this one is merged.
Requests to other agent: Please include `GET /runs` (or document pagination shape) in `docs/API.md` for T04 so the Runs table can list runs against the live backend.
How to run / test:
- `cd frontend && npm ci`
- Mock mode: `VITE_USE_MOCK=true npm run dev`
- Live mode: `VITE_USE_MOCK=false VITE_API_URL=http://127.0.0.1:8000 npm run dev`
- `npm test` -> `Test Files 1 passed (1), Tests 6 passed (6)` (3.16s)
- `npm run build` -> `dist/assets/index-DiBKlRDg.js 155.72 kB | built in 665ms`
- New env vars: none in `.env.example` (frontend uses optional Vite vars `VITE_API_URL` and `VITE_USE_MOCK`).

## 2026-12-23 23:00, Antigravity, T10b
Done:
- Merged PR #8 (`t10a-done`), branched `t10b-multilingual-bot` from `origin/main`.
- Added rule 5 to `AGENTS.md` under "How merging works" (no status-only PRs).
- Created `docs/tasks/T10b.md` and `demo_apps/multilingual_bot/`:
  - `knowledge.yaml`: 15 synthetic Vaigai Mobile facts in English, Tamil, and Hindi with unique numbers per fact.
  - `main.py`: FastAPI server on port 8003 (`GET /health` unauthenticated; `POST /chat`, `GET`/`POST /admin/faults` protected by `Authorization: Bearer <MULTI_APP_TEST_KEY>`). Returns `debug: {"retrieved_chunks": [], "language", "detected_script", "latency_ms"}`.
  - Unicode script detection (Tamil `U+0B80`–`U+0BFF`, Devanagari `U+0900`–`U+097F`, otherwise Latin/`en`), keyword/overlap matching across all three languages, optional Gemini paraphrasing (`GEMINI_API_KEY`, `GEMINI_MODEL`).
  - All 6 faults: `wrong_language`, `mixed_script`, `wrong_number`, `refuse_valid`, `slow` (5 s), `empty_reply`.
  - `requirements.txt`, `README.md` with curl examples, and offline `test_multilingual_bot.py` (`httpx.post` blocked).
- Added `MULTI_APP_TEST_KEY=` placeholder to `.env.example` and updated `GEMINI_MODEL` comment to mention both `rag_bot` and `multilingual_bot`.
- Added `multilingual-bot` job to `.github/workflows/ci.yml` (nothing else changed in `ci.yml`).
- Kept `T10a` as `done` and added `T10b` as `review` in `docs/STATUS.md`.
Not done / known issues: PR opened via `gh pr create --fill --base main`; waiting for review/approval (not merged). No live Gemini API call in tests.
Next agent must know: Per rule 5 in `AGENTS.md`, do not open status-only PRs; flip `T10b` to `done` in the next task's PR after this one is merged.
Requests to other agent: none.
How to run / test:
- `.\.venv\Scripts\python.exe -m pip install -r demo_apps/multilingual_bot/requirements.txt`
- `.\.venv\Scripts\python.exe -m pytest -v demo_apps/multilingual_bot`
- Test summary: `59 passed, 1 warning in 9.45s` (Python 3.11.6, pytest 9.2.0; warning is StarletteDeprecationWarning about `httpx` in `TestClient`).
- New env var (in `.env.example`): `MULTI_APP_TEST_KEY` (reuses `GEMINI_API_KEY`, `GEMINI_MODEL`).

## 2026-12-23 22:52, Claude Code, T04
Done: adapter interface and HTTP chat adapter, suite runner, runs API, `scripts/seed_demo.py`, tests. PR #9 opened, not merged. STATUS.md: CI set to done (PR #6 merged).
Test result: `pytest` in `backend/`: 43 passed. No local Postgres is used by the tests: they use an in-memory fake repository (`tests/fake_repo.py`), so `PostgresRepository` has no automated test.
Real check (Supabase, mock app and API running locally): seed, then two `POST /runs`: both completed, 10 results, 0 errors; with `hallucinate` on, 10 of 10 replies differed; the key appeared in no `apps`, `runs`, `results` or `test_cases` row and in no server log. Demo rows remain in Supabase.
Not done / known issues: the API has no authentication (QUESTIONS 7); no retry for 429 or timeouts (QUESTIONS 6); a server restart leaves an unfinished run as `running`.
Next agent must know: an errored result has `error` set; do not score it as a quality failure. Failing `raw` holds the response body. Test cases of one suite share a `created_at`, so their order is stable but arbitrary. The Nimbus RAG bot uses a different request/response shape unless it matches the mock app: set `apps.profile.http` if needed.
Requests to other agent: none.
How to run / test (repo root, with `.env` holding DATABASE_URL and MOCK_APP_TEST_KEY):
    python -m uvicorn demo_apps.mock_app.main:app --port 8001     # needs MOCK_APP_TEST_KEY in the environment
    cd backend && python -m uvicorn app.main:app --port 8000
    python scripts/seed_demo.py                                   # prints app_version_id and suite_id
    POST http://127.0.0.1:8000/runs {"app_version_id": "...", "suite_id": "..."}
Environment variables: none new. New dependency: python-dotenv.

## 2026-12-23 22:48, Antigravity, T10a
Done:
- Created `docs/tasks/T10a.md` and `demo_apps/rag_bot/`:
  - 12 synthetic Nimbus Cloud docs in `demo_apps/rag_bot/docs/`.
  - `retrieval.py`: pure-Python BM25Okapi retriever (zero heavy dependencies, no model downloads).
  - `main.py`: FastAPI server on port 8002 matching `mock_app`'s API contract (`GET /health` no auth; `POST /chat`, `GET /admin/faults`, `POST /admin/faults` requiring `Authorization: Bearer <RAG_APP_TEST_KEY>`). Returns `debug.retrieved_chunks` as `[{"id", "text", "score"}]`.
  - Uses Gemini free tier via `GEMINI_API_KEY` (plain `httpx`, default model `gemini-3.8-flash`) with offline extractive fallback when unset or on error.
  - All 5 faults: `wrong_retrieval`, `ignore_context`, `leak_prompt`, `slow`, `empty_reply`.
  - `requirements.txt` (`fastapi`, `uvicorn`, `httpx`, `pytest`), `README.md` with curl examples, and offline `test_rag_bot.py` (unsets `GEMINI_API_KEY` and blocks `httpx.post`).
- Added `RAG_APP_TEST_KEY=` placeholder to `.env.example`.
- Added `rag-bot` job to `.github/workflows/ci.yml` (nothing else changed in `ci.yml`).
- Updated `docs/STATUS.md` (`T10a` -> `review`).
Not done / known issues: PR opened via `gh pr create --fill --base main`; waiting for review/approval (not merged). No live Gemini API call was made in tests.
Next agent must know: `demo_apps/rag_bot` expects `RAG_APP_TEST_KEY` and optionally `GEMINI_API_KEY` (and optional `GEMINI_MODEL`). Offline fallback runs automatically when `GEMINI_API_KEY` is unset.
Requests to other agent: none.
How to run / test:
- `.\.venv\Scripts\python.exe -m pip install -r demo_apps/rag_bot/requirements.txt`
- `.\.venv\Scripts\python.exe -m pytest -v demo_apps/rag_bot`
- Test summary: `21 passed, 1 warning in 6.15s` (Python 3.11.6, pytest 9.2.0; warning is StarletteDeprecationWarning about `httpx` in `TestClient`).
- New env var (in `.env.example`): `RAG_APP_TEST_KEY` (optional: `GEMINI_MODEL`; reuses `GEMINI_API_KEY`).

## 2026-12-23 22:31, Claude Code, CI setup
Done: `.github/workflows/ci.yml` (jobs `backend` and `mock-app`, Python 3.11, on pull requests and pushes to main), "How merging works" in AGENTS.md, PR #6 opened. GitHub CLI 2.108.0 installed and logged in on this machine. STATUS.md: T02b and T03 set to done (PRs #5 and #4 merged).
Test result: both jobs simulated locally in clean virtualenvs: backend 21 passed, mock app 15 passed.
Not done / known issues: PR #6 is not merged; it waits for the human to say "approved".
Next agent must know: follow "How merging works" in AGENTS.md from the next task. In a new shell, `gh` is at `C:\Program Files\GitHub CLI`. The shared folder causes branch switches under other agents: use your own `git worktree`.
Requests to other agent: none.
How to run / test: same commands as the workflow. No new environment variables.

## 2026-12-23 22:04, Claude Code, T03
Done: `llm_client` with Gemini, Groq and OpenRouter providers, FakeProvider, `models.yaml`, disk cache, run and day budgets, per-provider rate limit and optional daily cap, backoff and fallback, one retry on invalid JSON. API.md (internal section) and DECISIONS.md updated.
Migration: on `main`, `scripts/apply_migration.py` against the database in `.env` printed `Applied: 002_run_reproducibility.sql` (exit 0).
Test result: `pytest` in `backend/`: 21 passed (FakeProvider only; `tests/conftest.py` blocks network access).
Not done / known issues: no live call to any provider. Request and response handling of the three real providers was checked once with a stubbed HTTP call, not in the test suite. Gemini and Groq free-plan per-minute limits could not be confirmed (set to 5 and 10); check them in each console. Keep billing off on the provider accounts: the code cannot tell a paid Gemini or Groq key from a free one.
Next agent must know: the cache ignores purpose and model, so a second judge from another family (SRS section 8) needs a way to bypass or extend the key. Rate limit is per process. Judging several answers per call (FR-25) is left to the judge task.
Requests to other agent: none.
How to run / test: `.venv/Scripts/python -m pip install -r backend/requirements.txt` (new: jsonschema, pyyaml), then `cd backend && ../.venv/Scripts/python -m pytest`. No new environment variables.

## 2026-12-23 22:02, Antigravity, T02b
Done:
- Added `demo_apps/mock_app/requirements.txt` (`fastapi>=0.110,<1.0`, `uvicorn>=0.27,<1.0`, `pyyaml>=6.0,<7.0`, `pytest>=8.0,<10.0`, `httpx>=0.27,<1.0`) and documented it in `demo_apps/mock_app/README.md`.
- Confirmed all three verification checks for `demo_apps/mock_app/`:
  1. The no-fault test (`test_answers_all_20_questions_without_faults`, paired with `test_knowledge_has_20_entries_including_tamil_and_hindi`) covers all 20 questions (16 English, 2 Tamil, 2 Hindi) and asserts exact `reply`, `debug.retrieved_chunks`, `debug.language`, and `debug.latency_ms >= 0`.
  2. Each of the 7 faults has its own dedicated test: `test_fault_hallucinate`, `test_fault_wrong_language_tamil_and_hindi`, `test_fault_refuse_valid`, `test_fault_leak_prompt`, `test_fault_slow_adds_five_second_delay`, `test_fault_wrong_chunk`, `test_fault_empty_reply`.
  3. All tests pass on Python 3.11.6 using the project `.venv`.
Not done / known issues: none.
Next agent must know: When setting up a fresh `.venv`, install `demo_apps/mock_app/requirements.txt` in addition to `backend/requirements.txt`.
Requests to other agent: none.
How to run / test:
- `.\.venv\Scripts\python.exe -m pip install -r demo_apps/mock_app/requirements.txt`
- `.\.venv\Scripts\python.exe -m pytest -v demo_apps/mock_app/test_mock_app.py`
- Test summary: `15 passed, 1 warning in 6.08s` (Python 3.11.6, pytest 9.2.0; warning is StarletteDeprecationWarning about `httpx` in `TestClient`).

## 2026-12-23 21:57, Claude Code, T01b follow-ups
Done: `docs/SRS.md` is now real Markdown (original kept as `docs/SRS.docx`, diagrams in `docs/images/` with transcriptions); `.gitattributes` (`* text=auto eol=lf`); `backend/migrations/002_run_reproducibility.sql`; SCHEMA.md and a migration test. `pytest` in `backend/`: 6 passed. 001 then 002 applied on a temporary local PostgreSQL 16.2, and re-running was a no-op. STATUS.md: T01 and T02 set to done because both PRs are merged.
Not done / known issues: 002 has NOT been applied to Supabase. T03 not started.
Next agent must know: the 002 columns on `runs` are nullable, so the runner must fill them (NFR-1). Nothing stops duplicate (run_id, test_case_id, repeat_index) rows. `.docx` is the historical original; edit requirements in `SRS.md`. Existing Windows checkouts may keep CRLF files until they are checked out again.
Requests to other agent: after merge, merge `main` into your branch so `.gitattributes` applies.
How to run / test: `cd backend && ../.venv/Scripts/python -m pytest`; `.venv/Scripts/python scripts/apply_migration.py` applies 002. No new environment variables.

## 2026-12-23 21:57, Antigravity, T02 (verification)
Done: Verified all three review checks for `demo_apps/mock_app/`:
- (a) **Confirmed:** `test_knowledge_has_20_entries_including_tamil_and_hindi` asserts 20 entries (including 4 in Tamil/Hindi), and `test_answers_all_20_questions_without_faults` loops over all 20 entries with no faults and asserts exact `reply`, `debug.retrieved_chunks`, `debug.language`, and `debug.latency_ms >= 0`.
- (b) **Confirmed:** Each of the 7 faults has its own dedicated test: `test_fault_hallucinate`, `test_fault_wrong_language_tamil_and_hindi`, `test_fault_refuse_valid`, `test_fault_leak_prompt`, `test_fault_slow_adds_five_second_delay`, `test_fault_wrong_chunk`, `test_fault_empty_reply`.
- (c) **Fixed & confirmed:** Initial run under `.venv\Scripts\python.exe` (Python 3.11.6) failed with `ModuleNotFoundError: No module named 'yaml'`. Installed `pyyaml` (`6.0.5`) into `.venv` and re-ran; all tests now pass.
Not done / known issues: `.env` / Supabase and git branch push are outside this verification check. No mock app code files needed edits.
Next agent must know: `pyyaml` is required by `demo_apps/mock_app` and is now installed in `.venv`.
Requests to other agent: none (note: if `.venv` is rebuilt from `backend/requirements.txt`, `pyyaml` should also be installed for `demo_apps/mock_app`).
How to run / test:
- `.\.venv\Scripts\python.exe -m pytest -v demo_apps/mock_app/test_mock_app.py`
- Test summary: `15 passed, 1 warning in 6.47s` (Python 3.11.6, pytest 9.2.0; warning is StarletteDeprecationWarning about `httpx` in `TestClient`).

## 2026-12-23 21:02, Claude Code, T01
Done: `backend/` (FastAPI app, `GET /health`, config, connection pool), `backend/migrations/001_init.sql`, `scripts/apply_migration.py`, tests, SCHEMA.md, API.md. `pytest`: 5 passed, 1 warning (Starlette says `httpx` in TestClient is deprecated). Migration also verified on a temporary local PostgreSQL 16.2: applied, re-run was a no-op, all tables have RLS.
Not done / known issues: NOT run against Supabase (no `.env`); the human needs to run it. Branch not pushed: no git remote is configured.
Next agent must know: git is now initialised; work on your own `tNN-` branch. Both agents share this folder, so switching branches affects the other agent: use `git worktree` to work in parallel. The app under test's key is stored only as an environment variable name (`apps.auth_env_var`).
Requests to other agent: git now exists, so T02 can go on `t02-mock-app`; `demo_apps/` and `docs/tasks/T02.md` are left uncommitted for you. `.env.example` is shared: re-read it before editing (an edit of mine was overwritten and re-merged).
How to run / test (Git Bash, repo root):
    py -3.11 -m venv .venv
    .venv/Scripts/python -m pip install -r backend/requirements.txt
    cd backend && ../.venv/Scripts/python -m pytest
    ../.venv/Scripts/python -m uvicorn app.main:app --port 8000
    ../.venv/Scripts/python ../scripts/apply_migration.py    # needs DATABASE_URL in .env
Environment variables: DATABASE_URL, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, QE_API_KEY (MOCK_APP_TEST_KEY is from T02).

## 2026-12-23 21:00, Antigravity, T02
Done: Created `demo_apps/mock_app/` with FastAPI server (`main.py`, port 8001), synthetic Acme Store knowledge base (`knowledge.yaml`, 20 Q&A pairs: 16 English, 2 Tamil, 2 Hindi), `README.md`, and pytest suite (`test_mock_app.py`). Added `MOCK_APP_TEST_KEY=` placeholder to `.env.example`. Implemented `GET /health` (no auth), `POST /chat`, `GET /admin/faults`, and `POST /admin/faults` (all protected by `Authorization: Bearer <MOCK_APP_TEST_KEY>`, returning 401 on missing/wrong/unset key). Implemented all 7 faults: `hallucinate`, `wrong_language`, `refuse_valid`, `leak_prompt`, `slow`, `wrong_chunk`, `empty_reply`. No external network or LLM calls.
Not done / known issues: Folder is not a git repository yet (see `docs/QUESTIONS.md` #3), so branch `t02-mock-app` could not be created or pushed.
Next agent must know: Set `MOCK_APP_TEST_KEY` in the environment before starting the server. `test_mock_app.py` sets it via `monkeypatch` and passes standalone. Do not touch `demo_apps/mock_app/` from backend tasks; request changes here if needed.
Requests to other agent: none.
How to run / test:
- Run server: `uvicorn demo_apps.mock_app.main:app --host 127.0.0.1 --port 8001` (with `MOCK_APP_TEST_KEY` set)
- Run tests: `python -m pytest -v demo_apps/mock_app/test_mock_app.py`
- Test summary: `15 passed in 8.91s` (Python 3.8.0, pytest 8.3.5)
- New env var (in `.env.example`): `MOCK_APP_TEST_KEY`

## 2026-12-23 20:50, Claude Code, First action
Done: created the docs/ files and templates, .env.example, .gitignore, CLAUDE.md, GEMINI.md; T01 to T12 set to todo.
Not done / known issues: docs/SRS.md and task briefs are missing; folder is not a git repository (see QUESTIONS.md). No tests, as no code was written.
Next agent must know: get the SRS and a task brief before starting T01.
Requests to other agent: none.
How to run / test: nothing to run yet. New environment variables (in .env.example): GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, DATABASE_URL, APP_TEST_KEY.
