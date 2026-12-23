# Handoff

Newest first.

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
