# AGENTS.md: rules for every coding agent (Claude Code, Antigravity)

Read this file fully before doing anything. Claude Code reads it via `CLAUDE.md`, Antigravity via `GEMINI.md`; both files should contain only: "Read and follow AGENTS.md."

## Project
Quality Engineering Platform for LLM-enabled systems. It connects to any chatbot or LLM app through an endpoint and a test key, generates tests, runs them, scores them (rules plus LLM judge), compares versions with confidence intervals, explains the likely root cause, and gives a release-gate verdict (pass or block). Requirements live in `docs/SRS.md`. Do not invent requirements; if something is unclear, write the question in `docs/QUESTIONS.md` and continue with the safest assumption.

## Stack
React + Vite (frontend), FastAPI (backend), Supabase Postgres (database, with pgvector if needed), NumPy and SciPy (statistics), GitHub Actions (gate). Platform LLMs use free tiers only, through a single `llm_client`: the judge uses Gemini and has no fallback; suite generation and discovery use Groq, then OpenRouter. Embeddings run locally.

## Repo layout
```
backend/   app/ (api, core, packs, adapters, judge, gate)   tests/
frontend/  src/
demo_apps/ mock_app/  rag_bot/  multilingual_bot/
scripts/
docs/      (see "Shared memory files")
.github/workflows/
```

## Ownership: one agent per folder
- Claude Code owns `backend/`, `scripts/`, `.github/`.
- Antigravity owns `frontend/` and `demo_apps/`.
- Never edit a folder you do not own. If you need a change there, add a request to `docs/HANDOFF.md`.
- Work on a git branch named `tNN-short-name` per task. Never commit to `main` directly.

## Shared memory files (you maintain these, not the human)
Create each file if it does not exist, and keep it current. These are how agents know what the others have done.

| File | Purpose | Update when |
|------|---------|-------------|
| `docs/STATUS.md` | Table of tasks T01..T12: status (todo, in progress, review, done), owner, branch, date | start and end of every task |
| `docs/HANDOFF.md` | Newest first. What you finished, what you left unfinished, what the next agent must know, requests to the other agent | end of every session |
| `docs/DECISIONS.md` | Short entries: decision, reason, date, alternatives rejected | whenever you choose a library, schema shape or approach |
| `docs/API.md` | Backend endpoints, request and response shapes, auth header, error codes | whenever an endpoint changes |
| `docs/SCHEMA.md` | Tables, columns, relations, and the migration file for each | whenever the schema changes |
| `docs/QUESTIONS.md` | Open questions for the human or the manager | when blocked or unsure |
| `docs/tasks/TNN.md` | The task brief you were given; add a "Result" section when done | end of task |

**Session start:** read `AGENTS.md`, `docs/STATUS.md`, the top of `docs/HANDOFF.md`, `docs/DECISIONS.md` and your task brief, in that order.
**Session end:** update `STATUS.md`, add a `HANDOFF.md` entry, and list any new commands or environment variables.

HANDOFF entry format:
```
## YYYY-MM-DD HH:MM, <agent>, <task id>
Done: ...
Not done / known issues: ...
Next agent must know: ...
Requests to other agent: ...
How to run / test: ...
```

## Rules
1. **Secrets:** never write real keys, tokens or database URLs into any file or commit. Read them from `.env` (git-ignored). Keep `.env.example` with empty placeholders, and update it when you add a variable.
   The application and its start scripts may load `.env`. An agent must not read, copy or pass any value from any `.env` in its own commands or scripts unless the user allows that variable for that task. If a check needs a key you were not allowed, ask, or ask the user to do the check.
2. **Cost:** never call a paid API in tests or development. Use the mock app and recorded replies. Platform LLM calls go only through `llm_client`, which caches, retries on HTTP 429, and enforces a request budget. Only suite generation falls back to a second provider; replies the judge cannot get a verdict for stay unjudged.
3. **Data:** send only synthetic data to free-tier LLM providers.
4. **Tests:** every task adds tests and they must pass before you mark it done. Run them and paste the result summary in `HANDOFF.md`.
5. **Scope:** do only what the task brief asks. Do not refactor unrelated code.
6. **Test key:** the platform sends `Authorization: Bearer <test key>` to the app under test. Never hardcode a key.
7. **Done means:** the task's "Done when" test passes, `STATUS.md` and `HANDOFF.md` are updated, and the branch is pushed ready for review. Then stop and wait for review; do not start the next task.

## Review
The manager reviews each branch against the task's "Done when" test, the SRS, and rules 1 to 5. Fix review comments listed in `HANDOFF.md` before new work.

## How merging works
1. After finishing a task, open a PR: `gh pr create --fill --base main`.
2. Do not merge until the human says "approved".
3. On approval, merge: `gh pr merge --squash --delete-branch`.
4. If the PR conflicts, run `git fetch` and `git merge origin/main`, resolve by keeping both sets of lines in `docs/HANDOFF.md` and `docs/STATUS.md`, push, then merge.
5. Do not open status-only PRs. A task's own PR sets its STATUS.md row to review; the next task's PR flips the previous row to done.

## First action for the first agent
Create the `docs/` files above with empty templates, `.env.example`, `.gitignore` (include `.env`), `CLAUDE.md` and `GEMINI.md`, and set up `docs/STATUS.md` with tasks T01 to T12 as "todo".
