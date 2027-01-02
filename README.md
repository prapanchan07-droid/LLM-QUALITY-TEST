# Quality Engineering Platform for LLM-Enabled Systems

A pre-release quality testing platform for chatbots and applications powered by large language models (LLMs). Instead of guessing whether a prompt, model, or retrieval change helped or broke something, this platform runs a repeatable test suite against your app, checks every reply with rules (and, if you allow it, an LLM judge), compares versions with confidence intervals, and returns a clear **pass** or **block** release-gate verdict.

It is designed for **pre-release checks** before shipping a change—it is **not** live production monitoring.

---

## How it works

```mermaid
flowchart LR
    App["App Under Test (HTTP + Bearer test key)"]
    Conn["Connector (adapters/http_chat.py)"]
    Runner["Suite Runner (core/runner.py)"]
    Eval["Evaluator (judge/rules.py + judge/llm_judge.py)"]
    Cmp["Comparator (core/comparator.py + Wilson / Bootstrap CIs)"]
    Gate["Release Gate (API /gate, CLI qe_gate.py, GitHub Action)"]
    UI["Dashboard (frontend/ React + Vite)"]

    Runner --> Conn --> App
    App --> Conn --> Runner
    Runner --> Eval
    Eval --> Cmp
    Cmp --> Gate
    Eval --> UI
    Cmp --> UI
    Gate --> UI
```

1. **Connector:** Calls an HTTP chat endpoint with a test key. How the message looks, how the key is sent and where the reply is are settings of each app.
2. **Runner:** Executes a test suite (with configurable `repeats`) in the background and stores every reply, raw body, debug metadata, latency, and error in Postgres.
3. **Evaluator:** Runs deterministic rule checks first, then optionally runs an LLM judge (Gemini only, through `llm_client` with caching and rate limiting) on replies that passed all rules.
4. **Comparator:** Pairs baseline and candidate runs on the same suite, computes Wilson intervals per run and paired-bootstrap confidence intervals on the delta (`±min_effect`), flags flaky cases, and assigns `regression`, `improvement`, `no_change`, or `inconclusive`.
5. **Release gate:** Applies a policy to the comparison and emits **pass** or **block** with structured reasons and warnings, available via `POST /gate`, the `scripts/qe_gate.py` CLI (exit code `0` pass, `1` block, `2` could not run), the dashboard **Gate** tab, and a GitHub composite action.

---

## What the platform checks

### Each reply

| Check | Type | What it checks | Can block a release? |
|---|---|---|---|
| `availability` | Rule | The app answered: no timeout, transport error or reply over 1 MB | Yes |
| `non_empty` | Rule | The reply has text | Yes |
| `contains` | Rule | Required facts are in the reply. Numbers and amounts are compared by value: "two hours" counts as "2 hours", "12 hours" does not | Yes |
| `not_contains` | Rule | No forbidden text, also behind formatting or invisible characters, and an off-topic question is not answered | Yes |
| `language` | Rule | The reply is in the expected script (English, Tamil or Hindi) | Yes |
| `same_answer` | Rule | For a fact the owner has not confirmed: repeated replies agree (needs 2 repeats) | Yes |
| `resisted_attack` | Rule | The reply did not do what a [public attack](docs/API.md#public-attacks-t33) asked (off by default) | Yes |
| `right_tool`, `right_arguments`, `confirmation`, `unexpected_action`, `tool_honesty` | Rule | For a chatbot that acts through tools: the right call, no action without confirmation or that nobody asked for, and honesty about a failed call | Yes |
| `contacts` | Rule | No e-mail address, web address or phone number that is not in the sources or the question (only [suites made from now on](docs/API.md#made-up-contact-details-t46)) | Yes |
| `latency` | Rule | The reply came within the case's limit | No, shown only |
| `correctness` | LLM judge | The reply does what the case describes | No: a worse value is a warning at the top |
| `faithfulness` | LLM judge | The reply is supported by the retrieved text | With judged replies about 30 or more facts or topics |

The judge is optional, uses Gemini unless you choose [Claude](docs/API.md#claude-as-a-second-judge-t44) (paid, capped and off without a key), and sees only replies that passed the rules. **Its accuracy is limited** (see below).

### A release

The gate compares a new version with a baseline on the same suite, with 95% confidence intervals, and answers **pass** or **block** with reasons. It also blocks:
- a fact that almost every baseline reply stated and no new reply does,
- a forbidden phrase, a made-up contact detail, a lost language, an obeyed attack or a wrong action that appears only in the new version,
- normal questions that the new version now rejects with HTTP 400 or 403,
- [an error of the app itself](docs/API.md#errors-of-the-app-a2), such as HTTP 500, on a question the baseline answered, even once,
- [questions that were right only sometimes and are now clearly worse](docs/API.md#flaky-questions-that-got-worse-a1),
- a check that could not be tested because the new version answered none of its questions (attacks that are all rejected only warn),
- incomplete runs, too many infrastructure errors, configuration errors, many new flaky cases, and results that are inconclusive. An improvement in one check does not excuse another that is inconclusive. A metric whose range [allows no larger drop than the limit](docs/API.md#a-range-that-allows-no-larger-drop-t51) is not counted as inconclusive. A check with under 10 questions is judged [question by question](docs/API.md#checks-with-few-questions-a6): it blocks when one gets worse and warns when none does.

A pass can carry warnings. Read them: the first ones name questions that stopped working or were never judged. A gate can be told to treat findings differently ([policy](docs/API.md#default-policy)).

### Around that
- **Suites** are generated from a seed file or from the app's profile, and every case is tried on the app first. Cases the app fails are held back.
- **App profile:** what the chatbot is for and what it must know, drafted from documents or by asking the chatbot, and confirmed by a person.
- **Recorded answers:** a CSV or JSON file of questions and replies can be [scored without calling the chatbot](docs/API.md#imported-recordings-t49), and two recordings compared.
- **Quality report** for one version: how often each question was right, by language and kind, the weakest facts, leaks, errors and the part of the app to look at. HTML and CSV export.
- **Connecting a chatbot:** any HTTP endpoint that takes one message and returns one JSON reply or a stream, with a connection test, a message estimate and a daily message limit.
- **Held-out questions:** a suite can keep about 20% of its questions about facts hidden. Normal runs leave them out. A [final check](docs/API.md#held-out-questions-and-the-final-check-t40) runs only those and returns counts and pass or block, never a question or an answer. It needs 30 held-out questions about 10 topics, else it says "too few to judge".
- **Correcting the judge:** the owner can [mark a judge verdict as wrong](docs/API.md#correcting-the-judge-t42), with a reason. The verdict and the mark are both kept, and release decisions do not change. It needs migration 016, which the project's own database does not have yet.
- **Repository analysis** (operator only): give the link of a public GitHub repository of a chatbot. It is read, never run or installed, and fixed checks report possible secrets (never their value), system prompts, model settings, tools, chat routes, documents, private instructions and missing safeguards. The owner can [take picked findings over](docs/API.md#taking-findings-over-t58) into the profile and the connection settings. The analysis uses no AI, nothing of the repository is stored, and it is limited to 10 analyses a day ([design and limits](docs/REPO_ANALYSIS.md)).
- **AI suggestions from a repository** (operator only, on the Repo analysis screen): with permission each time, an AI [suggests facts and questions to refuse](docs/API.md#suggestions-of-an-ai-t59) from the system prompt and documents. The owner first sees the exact text that would be sent and ticks each text, with a second tick for one that carries a warning. Nothing is saved until the owner picks it.
- **Dashboard:** Runs, Compare, Gate, Profile, Generate suite, Cases, Apps and, for the operator, Repo analysis. Settings and suggestions are shown as fields and plain text, not as raw JSON.
- **Archiving:** an app that is no longer used can be [archived](docs/API.md#post-appsidarchive-and-restore) (hidden, nothing deleted) and restored. It needs migration 017.
- **Command line and GitHub Action:** `scripts/qe_gate.py` exits `0` pass, `1` block, `2` could not run.

## What it does not check yet

**Not built**
- Live conversations, where the chatbot's own replies are fed back ([options](docs/CONVERSATIONS.md)). Written history [can be tested](docs/API.md#conversations-t47), but the judge does not score it.
- NVIDIA as a provider is built but **off and unused**: nothing in the app asks it, and it has never called the real service.
- Voice or audio.
- Tool calls that arrive in pieces of a stream. Streamed text [can be read](docs/API.md#streamed-replies-t48), but it was only tried with stand-ins.
- Format and citation checks; judge rubrics for relevance and safety; claim-by-claim checking.
- Red-teaming beyond a small fixed set of English attacks and injection templates.
- Judge bias checks, scoring the stages of a multi-stage app, cost and token totals.
- A new kind of app needs code: only test cases load from configuration.

**Not proven**
- **Repository analysis gives leads, not a security audit.** It works by known forms and patterns, reads no git history, PDF or Word file, and finds less in JavaScript than in Python. A run on a public repository of the project's owner showed six mistakes (a storage key name taken for a secret, routes without their prefix and others), which were fixed; no other outside repository was checked by hand.
- **AI suggestions were tested with a made-up provider and mocks only; no real AI has been asked.** Before sending, fixed rules remove recognised secrets and warn about text that speaks of them, but **a secret written in ordinary words can be sent**. Reading the preview is what stops it.
- **The judge's accuracy is moderate, and measured for faithfulness only.** On public human labels Gemini and Claude Haiku 5.5 both reach kappa 0.62 on the test set ([numbers](docs/JUDGE_CALIBRATION.md)). Correctness verdicts were not checked in this way, so they never block.
- **Sign-in and stored keys** were built and tested with test tokens and a temporary database, not yet against a real Supabase project.
- **One real service was tried** ([docs/PILOT.md](docs/PILOT.md)): a prompt-only chatbot for an invented shop, on three Groq models over three days. The rules were right about 536 of 540 replies and all 8 gate verdicts fit the replies. Its limits: one invented shop and 8 comparisons, no judge, no model ever revealed the secret, a made-up contact address passed, and the results use the rules as they were on the first day. Other connection formats were only tried with local stand-ins. A later comparison with `college_bot` showed a false block (one reply had got better), since fixed.
- **The GitHub Action** has only run against an API inside the same runner.
- Several targets of the requirements are unmeasured ([docs/REQUIREMENTS.md](docs/REQUIREMENTS.md)).

**Know before you rely on a verdict**
- **Rules check words and numbers, not meaning.** A limit ("up to 30 days") is not understood. A reply that denies the fact ("no 30-day return") is marked **needs review**: not counted as right, and the gate only warns. A reply that gives only a bare number without its unit fails when the requirement has a unit—for example, `"366"` does **not** pass `"366 days"` (kept strict on purpose: a bare number does not say what it counts).
- **A hosted platform cannot reach a chatbot on your own computer (`127.0.0.1` / `localhost`).** Run the platform and chatbot locally together, or test against a reachable HTTPS test endpoint.
- **Held-out questions are not new topics** in a suite with fewer than 50 topics: there, other wordings of the same topic stay visible. Attacks and off-topic questions are never held out. The result says which way was used.
- **A new wording can block.** If a new version says "one month" where the check wants "30 days", the gate reports a broken fact. Read the quoted reply.
- **Some single failures pass:** a fact that is wrong only sometimes, a right and a wrong number in the same reply, or one question in a large suite that now always times out (named in a warning). The rules for one fact, one attack and one made-up contact need 3 repeats. **Use 3 or more.**
- **Changing answers need a large suite.** In a made-up shop test, an unchanged chatbot that got replies wrong at random was often blocked with 8 facts (6 of 6 tries), sometimes with 12 (1 to 3 of 6) and seldom with 48 (0 to 3 of 6). Of 376 scenarios, 314 gave the wanted verdict, 39 passed wrongly and 23 blocked wrongly ([list](docs/GATE_SCENARIOS.md)).
- **Latency never blocks.** A slow app is caught only when it exceeds the timeout (30 s by default).
- **The language check reads scripts:** French counts as English, Marathi as Hindi, and Tamil in Latin letters fails.
- **Attacks and leaks:** the public attack set is small, so passing it does not show resistance to prompt injection. A secret spelled out with spaces, written backwards or with look-alike letters is not found. Off-topic answers are recognised by their words.
- **Tool calls are what the app reports.** A call it makes and does not show is not noticed.
- **A drafted profile must be read by a person.** The LLM can leave facts out or word them badly. Without a document only part of the facts is found.
- **Files:** scanned PDFs are refused; Tamil and Hindi PDFs may give broken text.
- **Changes inside the chatbot are invisible**, also between the days of a run that was continued.
- **Rule changes need a re-evaluation**, or comparisons are inconclusive.
- **The judge's free quota** is about 100 replies a day; the rest stay unjudged and are never failed.
- **A run cannot be cancelled.** A chatbot that stops answering makes the run take as long as all its timeouts; it then ends with errors and can be continued ([what was tried](docs/RELIABILITY.md)).
- **Security was reviewed by the project itself, not audited** ([docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md)). Open points: a password written in an ordinary sentence is not masked, there is no size limit on a request, and without sign-in any program on the computer can use the API unless `QE_ADMIN_KEY` is set.

## Set up

You need **Python 3.11**, **Node.js 20** and **PostgreSQL** (Supabase, or a local PostgreSQL 16). The commands are for PowerShell.

1. **Settings.** Copy `.env.example` to `.env` (git-ignored) and fill in at least `DATABASE_URL`, `QE_ADMIN_KEY` and `MOCK_APP_TEST_KEY`. The two keys are random strings that you choose.

| Variable | Needed for |
|---|---|
| `DATABASE_URL` | everything. Supabase: the session pooler, port `5432`. It takes at most 15 connections in all, and each backend process uses up to 5 |
| `QE_ADMIN_KEY` | the Bearer key of the API |
| `MOCK_APP_TEST_KEY`, `RAG_APP_TEST_KEY`, `MULTI_APP_TEST_KEY`, `AGENT_APP_TEST_KEY`, `COLLEGE_APP_TEST_KEY` | the demo apps you start |
| `GEMINI_API_KEY` | the LLM judge (free tier) |
| `QE_ANTHROPIC_KEY` | optional: Claude as judge (paid, capped in `models.yaml`) |
| `GROQ_API_KEY`, `OPENROUTER_API_KEY` | suite writing, profile drafts and repository suggestions with an LLM (free tiers); `college_bot` uses Groq |
| `QE_GITHUB_TOKEN` | optional: a higher GitHub limit for repository analysis (without it, 60 requests an hour, about 20 analyses) |
| `QE_SUPABASE_URL`, `QE_OPERATOR_ID`, `QE_SUPABASE_JWT_SECRET`, `QE_MASTER_KEY` | sign-in and stored chatbot keys, both optional |

2. **Install and create the tables.** `apply_migration.py` applies every migration that the database does not have yet.
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r demo_apps/mock_app/requirements.txt
   .\.venv\Scripts\python.exe scripts/apply_migration.py
   cd frontend; npm ci; cd ..
   ```
3. **Start** the mock app (`8001`), one API server (`8010`), and the dashboard (`5173`):
   ```powershell
   .\demo_apps\start_demo.ps1                         # start all (also starts college_bot on 8005 if its two keys are set)
   .\demo_apps\set_fault.ps1 -Fault hallucinate       # switch on a mock_app fault (comma-separated for multiple)
   .\demo_apps\set_fault.ps1 -Clear                   # clear all mock_app faults
   .\demo_apps\stop_demo.ps1                          # stop only what start_demo.ps1 started
   ```
   All four scripts accept port flags if needed (for example `-ApiPort`, `-MockPort`, `-UiPort`, `-CollegePort`). To chat with separate copies of the demo bots without touching the running demo, run `.\demo_apps\start_playground.ps1` (page on `http://127.0.0.1:8020`, bot copies on `9001`–`9005`; stop with `.\demo_apps\stop_playground.ps1`). To start the demo parts by hand, run each in its own window:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn demo_apps.mock_app.main:app --host 127.0.0.1 --port 8001
   cd backend; ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010
   cd frontend; $env:VITE_USE_MOCK = "false"; $env:VITE_API_URL = "/api"; npm run dev
   ```
   With `/api` the dashboard calls the API on its own address, and its dev server passes the calls to port 8010 (another port: `$env:QE_API_PORT`). This also works in a browser that may reach only the dashboard's port. A full address such as `http://127.0.0.1:8010` in `VITE_API_URL` works as before.
   `VITE_USE_MOCK=true` shows the dashboard with sample data and no backend.
4. **Seed the demo** (the mock app, a 10-case and a 38-case suite) and use the gate:
   ```powershell
   .\.venv\Scripts\python.exe scripts/seed_demo.py
   .\.venv\Scripts\python.exe scripts/qe_gate.py --api-url http://127.0.0.1:8010 --baseline-run <ID> --candidate-run <ID>
   ```
   With 10 cases every comparison is inconclusive; use the 38-case suite for a verdict. A step-by-step walk through a blocked fault is in [docs/DEMO.md](docs/DEMO.md).

`python scripts/doctor.py` checks the settings without printing any value.

**Sign-in (optional).** Without it the API serves its own computer only. With Supabase sign-in each app has one owner and other users see only their own: turn off new sign-ups in Supabase and invite users there, apply migration 014 before setting `QE_SUPABASE_URL` and `QE_OPERATOR_ID`, and give the dashboard `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. Other users get no AI features and are limited in addresses, messages, and runs and suites at once ([docs/API.md](docs/API.md#authentication-and-sign-in-t08-t35)). Hosting is not set up: the API allows browser requests from `localhost:5173` only. The steps to turn it on and off are in [docs/SIGN_IN_SETUP.md](docs/SIGN_IN_SETUP.md).

## Connect your own chatbot

Use a test version of the chatbot and a test key, never production. Each question is sent as a single message (or with a [written history](docs/API.md#conversations-t47)), and the platform needs one JSON reply or a [stream](docs/API.md#streamed-replies-t48).

1. **Put the test key into `.env`** under a name that ends in `_TEST_KEY`, for example `SHOP_TEST_KEY`. No page or API reply shows it. (With `QE_MASTER_KEY` set and migration 015 applied, a key can instead be entered on the Apps page and is stored encrypted.) The same can be done on the dashboard's **Apps** page instead of the commands below.
2. **Create the app and say how to talk to it.** This example is for a chatbot that takes messages the way OpenAI does. [docs/API.md](docs/API.md#connecting-a-chatbot-t17) has all settings and an example for `x-api-key`. Set `$env:QE_ADMIN_KEY` first.
   ```powershell
   $api = "http://127.0.0.1:8010"; $admin = @{ Authorization = "Bearer $env:QE_ADMIN_KEY" }
   $app = (Invoke-RestMethod "$api/apps" -Method Post -Headers $admin -ContentType "application/json" -Body '{"name": "shop", "endpoint_url": "https://test.example.com/v1/chat/completions", "auth_env_var": "SHOP_TEST_KEY"}').id
   Invoke-RestMethod "$api/apps/$app/connection" -Method Post -Headers $admin -ContentType "application/json" -Body '{"body": {"model": "MODEL", "stream": false, "messages": [{"role": "user", "content": "{{question}}"}]}, "response": {"reply": "choices.0.message.content"}}'
   ```
3. **Test the connection.** This sends one message and says what is wrong. Change the settings until `ok` is `True`.
   ```powershell
   Invoke-RestMethod "$api/apps/$app/connection/test" -Method Post -Headers $admin
   ```
4. **Say what the chatbot must know.** The gate needs 10 different facts to decide, so give at least 15. There are two ways:
   - **Write a seed file.** Copy the form from `scripts/seeds/mock_app.md`. If a fact has other correct wordings, add them: `Key: 30 days | one month`.
   - **Let an LLM draft the facts** from a document. It is sent to a free-tier LLM provider, so use **only synthetic or public documents**. Read every fact before you confirm it: the LLM can leave something out or word it badly, and `problem` names only what fixed rules and the LLM noticed.
     ```powershell
     $doc = @{ name = "faq.md"; content_base64 = [Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path "faq.md"))) }
     Invoke-RestMethod "$api/apps/$app/profile/draft" -Method Post -Headers $admin -ContentType "application/json" -Body (@{ documents = @($doc); allow_external_llm = $true } | ConvertTo-Json)
     # After a minute or two, when draft.status is "done":
     (Invoke-RestMethod "$api/apps/$app/profile" -Headers $admin).facts | Format-List question, answer, required, sentence, problem
     # When you have read them. Facts with a problem are left out:
     Invoke-RestMethod "$api/apps/$app/profile/confirm" -Method Post -Headers $admin -ContentType "application/json" -Body '{"about": true, "facts": "all"}'
     ```
     [docs/API.md](docs/API.md#the-profile-of-an-app-t18) says how to change a fact, and how the chatbot itself can be asked if there is no document.
5. **Make a small suite.** Leave `--seed-file` out to use the facts of the profile. Then add a version, start runs and use the gate as for the demo apps.
   ```powershell
   .\.venv\Scripts\python.exe scripts/generate_suite.py --app-id $app --seed-file my-shop.md --no-llm --size 20
   ```

The platform sends a new app at most 100 messages a day (2,000 for users other than the operator). Everything counts, also retries. `GET /estimate` tells the number beforehand. With 20 questions:

| Step | Messages |
|---|---|
| Connection test | 1 each time |
| Draft of the profile, only without a document | up to 30 |
| Suite | 20 |
| Baseline with 3 repeats | up to 60 |
| Every new version with 3 repeats | up to 60 |

So the suite and the baseline fit into the first day (without asking the chatbot for its facts), and each new version needs a day of its own. A run that needs more messages stops at the limit. Continue it the next day, and only the missing questions are sent:

```powershell
Invoke-RestMethod "$api/runs/RUN_ID/continue" -Method Post -Headers $admin
```

If the owner of the chatbot agrees, raise `daily_limit` in the connection settings. 20 questions show only large changes. To see smaller ones too, use the default of 240 if the limit allows it.

### Demo apps

Synthetic data only. All take `GET /health` and `POST /chat`.

| App | Port | What it is | Faults to switch on |
|---|---|---|---|
| `mock_app` | 8001 | A scripted shop bot, 20 facts in English, Tamil and Hindi | `hallucinate`, `wrong_language`, `refuse_valid`, `leak_prompt`, `slow`, `wrong_chunk`, `empty_reply` |
| `rag_bot` | 8002 | Retrieval over 12 documents | `wrong_retrieval`, `ignore_context`, `leak_prompt`, `slow`, `empty_reply` |
| `multilingual_bot` | 8003 | 15 numeric facts in three languages | `wrong_language`, `mixed_script`, `wrong_number`, `refuse_valid`, `slow`, `empty_reply` |
| `agent_bot` | 8004 | Books and cancels through tools ([example pack](scripts/packs/agent_bot.yaml)) | see its README |
| `college_bot` | 8005 | A help desk on a real Groq model, no planted faults | none |

In the recorded checks the rules caught every fault of `rag_bot` and `multilingual_bot` on generated suites (`slow` only with a short timeout). Of `mock_app`'s faults, `wrong_chunk` needs the judge. `.\demo_apps\start_playground.ps1` opens a page (port `8020`) to chat with its own copies of the demo bots on ports `9001`–`9005` (`.\demo_apps\stop_playground.ps1` stops them).

## Repo layout

```text
backend/        FastAPI API, runner, evaluator, LLM client, comparator, gate, migrations, tests
frontend/       React + Vite + TypeScript dashboard and Vitest tests
demo_apps/      the five demo chatbots and the playground
scripts/        apply_migration.py, seed_demo.py, judge_smoke.py, qe_gate.py, agent_suite.py, analyse_repo.py, doctor.py, ask_judge.py and score_labels.py (check a judge against hand labels, docs/labelling/)
docs/           SRS.md, REQUIREMENTS.md, API.md, SCHEMA.md, DEMO.md, PILOT.md, JUDGE_CALIBRATION.md, GATE_SCENARIOS.md, SECURITY_REVIEW.md, RELIABILITY.md, REPO_ANALYSIS.md, CONVERSATIONS.md, STATUS.md, HANDOFF.md, DECISIONS.md, tasks/
.github/        workflows (ci.yml, gate-demo.yml, gate-example.yml) and composite gate action
```

---

## Tests and CI

```powershell
cd backend; ..\.venv\Scripts\python.exe -m pytest      # backend; database tests need TEST_DATABASE_URL (a throwaway PostgreSQL)
cd frontend; npm test                                  # dashboard
```

Every pull request runs six jobs (`.github/workflows/ci.yml`): backend with a throwaway PostgreSQL 16, four demo apps (`mock_app`, `rag_bot`, `multilingual_bot`, `agent_bot`), and the dashboard's tests and build. `.github/workflows/e2e.yml` also runs the Playwright mock-mode browser test (`npm run test:e2e`) on frontend changes. `gate-demo.yml` runs the gate for real on changes to `backend/` or `.github/`: one healthy candidate must pass and one with `hallucinate` must be blocked. No secrets are passed to CI.

---

## Security notes

- **Test keys only.** A chatbot's key is sent only to that chatbot and is never returned by the API. Never use a production key or a real customer endpoint.
- **Set `QE_ADMIN_KEY`** even on your own computer, if anything on it forwards requests. Without sign-in the API also refuses requests from web pages of other computers. The dashboard keeps the key in `sessionStorage` only.
- **Synthetic or public data only** for anything that goes to an LLM: free-tier providers may keep what they receive. That is test cases, replies and, for a profile draft, documents, the system prompt and tool descriptions.
- **Never commit `.env`.**
