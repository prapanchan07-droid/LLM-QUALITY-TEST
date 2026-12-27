# Quality Engineering Platform for LLM-Enabled Systems

A pre-release quality testing platform for chatbots and applications powered by large language models (LLMs). Instead of guessing whether a prompt, model, or retrieval change helped or broke something, this platform runs a repeatable test suite against your app, checks every reply with rules and an LLM judge, compares versions with confidence intervals, and returns a clear **pass** or **block** release-gate verdict.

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

## What is built and working today

### Evaluation metrics

| Metric | Type | What it checks | Gated by default? |
|---|---|---|---|
| `availability` | Rule | Request succeeded without timeout or transport error | Yes |
| `non_empty` | Rule | Reply text is not empty | Yes |
| `contains` | Rule | Required facts (`must_contain`) appear in the reply. Numbers and amounts are compared by value: "two hours" counts as "2 hours", "12 hours" does not. Bold or italic numbers count too | Yes |
| `not_contains` | Rule | Forbidden strings (`must_not_contain`) do not appear in the reply, and an off-topic question is not answered (`must_not_answer`) | Yes |
| `language` | Rule | Most letters are in the expected script (`en`, `ta`, `hi`), and none are from a script the language does not use. Latin letters are always allowed | Yes |
| `same_answer` | Rule | For a fact that the owner has not confirmed: the replies to the same question agree with each other. Needs 2 repeats | Yes, but never by having too few cases |
| `latency` | Rule | Reply latency is within `max_latency_ms` | No (informational only in comparisons/gate) |
| `correctness` | LLM judge | Reply satisfies the expected `behaviour` description | Judge metric (blocks with ≥10 judged cases) |
| `faithfulness` | LLM judge | Reply is grounded in the retrieved context chunks | Judge metric (blocks with ≥10 judged cases) |

### Demo apps and verified fault detection

All three demo apps run locally with synthetic data only and expose `GET /health`, `POST /chat`, and `GET`/`POST /admin/faults`:

| Demo app | Port | Domain / languages | Fault switches | Caught by (from `docs/HANDOFF.md`) |
|---|---|---|---|---|
| `demo_apps/mock_app` | `8001` | Acme Store (20 Q&A pairs: EN, TA, HI) | `hallucinate`, `wrong_language`, `refuse_valid`, `leak_prompt`, `slow`, `wrong_chunk`, `empty_reply` | Rules (T05/T08): `hallucinate` → `contains` (0/9 on 10-case; `-100` pts & `language` `-32` pts on 38-case gate = **BLOCK**); `wrong_language` → `language` (0/4 on 10-case; `-32` pts on 38-case gate = **BLOCK**); `leak_prompt` → `not_contains` (0/1 on 10-case; `-100` pts on 38-case gate = **BLOCK**); `empty_reply` → `non_empty` (0/10); `refuse_valid` → `contains` (0/9); `slow` → `latency` (0/10, and `availability` 0/10 with 2 s timeout). Judge (T05): `wrong_chunk` → `faithfulness` (10/10 → 2/10; refusals stayed pass). |
| `demo_apps/rag_bot` | `8002` | Nimbus Cloud (12 docs, pure-Python BM25, offline extractive fallback) | `wrong_retrieval`, `ignore_context`, `leak_prompt`, `slow`, `empty_reply` | Rules, live gate on a generated suite (T12a, T12b): every fault = **BLOCK**; `slow` only with a 1 s timeout. |
| `demo_apps/multilingual_bot` | `8003` | Vaigai Mobile (15 numeric facts in EN, TA, HI) | `wrong_language`, `mixed_script`, `wrong_number`, `refuse_valid`, `slow`, `empty_reply` | Rules, live gate on a generated suite (T12a, T12b): every fault = **BLOCK**, `mixed_script` since T12b; `slow` only with a 1 s timeout. |

Also working on `main`:
- **Test suite generator & discovery mode (`T06`):** `POST /apps/{id}/generate-suite`, `GET /suites/{id}/generation`, and `scripts/generate_suite.py` generate suites from a markdown/JSON seed file or from the app's profile (`T18`), check every case against the fault-free app, and mark failing cases `excluded` with a `suite-review.md` summary. Since T15 a reply must state a number with its unit, and a word of the topic where two facts share the number; `--copy-of` renews an older suite this way. In T06 real checks, generated suites caught every tested fault across `mock_app` (`hallucinate`, `wrong_language`, `leak_prompt`), `rag_bot` (`wrong_retrieval`, `ignore_context`), and `multilingual_bot` (`wrong_language`, `wrong_number`).
- **App profile (`T18`, API only so far):** what a chatbot is for and which facts it must know. An LLM drafts it from documents (text, Markdown, PDF, DOCX), a system prompt and tool descriptions, or by asking the chatbot up to 30 questions (discovery mode). Every fact keeps the exact sentence it comes from. Nothing counts until the owner confirms it: until then a suite only checks that the chatbot gives the same answer each time. See [the API](docs/API.md#the-profile-of-an-app-t18).
- **Quality report (`T23`, API only so far):** one clear result for one version, without a comparison. How many questions were always, sometimes and never right, the share of right replies with a 95% range, the same by language, kind of question and check, the weakest facts, leaks, changing answers, errors and response times, summed up in 3 to 5 sentences. Questions that the chatbot had failed when the suite was made count as wrong. Every failure names the part of the app to look at: retrieval, answer, instructions or connection. As JSON, as an HTML file that prints well, and as CSV (`GET /runs/{id}/report`, `.html`, `.csv`).
- **Agent pack (`T24`):** tests chatbots that act through tools: the right tool and arguments, no booking or cancelling without confirmation, no action that nobody asked for, honesty about failed calls, and forbidden texts. Fixed rules, no LLM. `scripts/packs/agent_bot.yaml` is an example for `demo_apps/agent_bot`.
- **Connecting other chatbots (`T17`):** settings per app (JSON template, key header, extra headers, pace, time limit), a connection test that sends one message and explains the problem, an estimate of the messages a suite or run needs, and a daily message limit that all servers share. A run that the limit stopped can be continued the next day, and a comparison lists the settings that differ, such as the prompt or the model (`T17b`). See [Connect your own chatbot](#connect-your-own-chatbot).
- Resilient database layer (T04b) using Supabase's transaction pooler (**port 6543**), dropped-connection retries, and faster `POST /gate` (**2.5–4.5 s**) and `POST /comparisons` (**2.3–4.2 s**) on the 38-case suite.
- React + Vite + TypeScript dashboard (`frontend/`):
  - **Header & errors:** **Admin key** field (`sessionStorage` only; `401` prompts to enter the key) and plain-language `503` database timeout/unavailable errors with **Retry** buttons.
  - **Dropdowns:** App, version, and suite pickers populated from `GET /apps`, `GET /apps/{id}/versions`, and `GET /apps/{id}/suites` (showing included/excluded counts and generation status).
  - **Runs:** List of runs with status badges, counts, incomplete flags, and `expected_results`.
  - **Run detail:** Summary pass-rate bars, **Evaluate** button (with optional LLM judge toggle), per-result metric badges, expandable rationales, `Failed only` filter, `evaluation_status`/`evaluation_error`, and 5 s polling while active.
  - **Compare:** Baseline/candidate run selectors, Wilson CIs, paired-bootstrap interval bars around zero with `±min_effect`, metric notes, plain-language warning when `rule_versions` differ (prompting to re-evaluate both runs), judge model diff note when models differ, flaky cases, and **root causes** (counts per cause, `grew most` highlight, and failed-case tags).
  - **Gate:** `pass`/`block` verdict banner, plain-word reason codes, warnings, past gates list, and the same comparison table, `rule_versions` warning, judge model diff note, and **root causes** view.
  - **Generate suite:** App picker, seed-file upload/paste, category checkboxes, size, offline template option, external-LLM warning checkbox, 5 s polling, and review summary.
  - **Cases:** Suite case viewer (`GET /suites/{id}/cases`) with paging, an `excluded` filter, and the `suspect_reason` for held-back cases.

---

## What is not built yet

Per `docs/STATUS.md` and `docs/REQUIREMENTS.md`:
- **Judge calibration (FR-8, FR-29, NFR-3):** Not yet merged on `main`; the script is on draft PR #24 (`t11-judge-calibration`).
- **Test packs (FR-16):** Test cases load from pack files. Templates, rubric, metrics and anything else a new app type needs are code, by decision. The original aim, a new app type without core code changes, was not reached.
- **Importing recorded Q&A files (FR-21), judge label corrections (FR-15), judge bias checks (NFR-6), and multi-stage scoring (FR-23):** Not built.
- **Several success metrics unmeasured:** Judge agreement, added coverage vs. a 30-case hand-written suite, and timing for 200 cases × 5 repeats.

*(Note: `T12a`–`T12e` root causes, script checks, and browser fixes are complete.)*

---

## Quick start

### Requirements
- **Python 3.11** (used in CI and `.venv/`)
- **Node.js 20** (used in CI for `frontend/`)
- A Postgres database (Supabase Postgres recommended, or local Postgres 16)

### Environment variables (`.env`)

Copy `.env.example` to `.env` (git-ignored) and fill in values locally. Never commit `.env`.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection string. **For Supabase, use port `6543` (transaction pooler).** |
| `GEMINI_API_KEY` | Free-tier Gemini API key: needed for the LLM judge, optional for demo bots |
| `GROQ_API_KEY` | Free-tier Groq API key: suite generation and drafts of a profile |
| `OPENROUTER_API_KEY` | Free-tier OpenRouter API key: the same when Groq fails |
| `QE_ADMIN_KEY` | Admin Bearer key required on every API route except `/health` |
| `QE_SUPABASE_URL`, `QE_OPERATOR_ID`, `QE_SUPABASE_JWT_SECRET` | Sign-in (optional, see [docs/API.md](docs/API.md#authentication-and-sign-in-t08-t35)) |
| `QE_API_KEY` | Placeholder test key name for apps under test |
| `MOCK_APP_TEST_KEY` | Test key for `demo_apps/mock_app` |
| `RAG_APP_TEST_KEY` | Test key for `demo_apps/rag_bot` |
| `MULTI_APP_TEST_KEY` | Test key for `demo_apps/multilingual_bot` |
| `GEMINI_MODEL` | Optional Gemini model override for `rag_bot` and `multilingual_bot` |

### Run locally

1. **Create virtualenv and install dependencies:**
   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r demo_apps/mock_app/requirements.txt
   .\.venv\Scripts\python.exe scripts/apply_migration.py
   ```
2. **Start the mock app (port `8001`):**
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn demo_apps.mock_app.main:app --host 127.0.0.1 --port 8001
   ```
3. **Start ONE API server (port `8000`):**
   ```powershell
   cd backend
   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
4. **Seed the demo app, 10-case suite, and 38-case comparison suite:**
   ```powershell
   .\.venv\Scripts\python.exe scripts/seed_demo.py
   ```
5. **Start the dashboard (`http://127.0.0.1:5173`):**
   ```powershell
   cd frontend
   npm ci
   $env:VITE_USE_MOCK = "false"
   $env:VITE_API_URL = "http://127.0.0.1:8000"
   npm run dev
   ```
   *(Set `VITE_USE_MOCK=true` to explore the dashboard offline without a backend or database.)*
6. **Run the release gate CLI:**
   ```powershell
   .\.venv\Scripts\python.exe scripts/qe_gate.py --api-url http://127.0.0.1:8000 --baseline-run <ID> --candidate-run <ID>
   ```
   See `scripts/qe_gate.py --help` for `--suite`, `--candidate-version`, `--report`, `--policy`, and `--format`.

### Connect your own chatbot

Use a test version of the chatbot and a test key, never production. Each question is sent as a single message, and the platform needs one complete JSON reply.

1. **Put the test key into `.env`** under a name that ends in `_TEST_KEY`, for example `SHOP_TEST_KEY`. It is read only from there, and no page or API reply shows it.
2. **Create the app and say how to talk to it.** This example is for a chatbot that takes messages the way OpenAI does. [docs/API.md](docs/API.md#connecting-a-chatbot-t17) has all settings and an example for `x-api-key`. Set `$env:QE_ADMIN_KEY` first.
   ```powershell
   $api = "http://127.0.0.1:8000"; $admin = @{ Authorization = "Bearer $env:QE_ADMIN_KEY" }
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

The platform sends a new app at most 100 messages a day. Everything counts, also retries. `GET /estimate` tells the number beforehand. With 20 questions:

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

### 8-minute demo

Follow the step-by-step evaluator script in [docs/DEMO.md](docs/DEMO.md).

---

## Repo layout

```text
backend/        FastAPI API, runner, evaluator, LLM client, comparator, gate, migrations, tests
frontend/       React + Vite + TypeScript dashboard and Vitest tests
demo_apps/      mock_app/ (8001), rag_bot/ (8002), multilingual_bot/ (8003), agent_bot/ (8004)
scripts/        apply_migration.py, seed_demo.py, judge_smoke.py, qe_gate.py, agent_suite.py, doctor.py
docs/           SRS.md, REQUIREMENTS.md, API.md, SCHEMA.md, DEMO.md, PILOT.md, STATUS.md, HANDOFF.md, DECISIONS.md, tasks/
.github/        workflows (ci.yml, gate-demo.yml, gate-example.yml) and composite gate action
```

---

## Tests and CI

GitHub Actions (`.github/workflows/ci.yml`) runs six jobs on every pull request and push to `main`:

1. **`backend`** (Python 3.11 + `postgres:16` service container): applies migrations with `scripts/apply_migration.py` and runs `pytest -rs` with `TEST_DATABASE_URL` pointing at the throwaway Postgres 16 integration database.
2. **`mock-app`** (Python 3.11): runs `pytest demo_apps/mock_app`.
3. **`rag-bot`** (Python 3.11): runs `pytest demo_apps/rag_bot` offline (outbound `httpx.post` blocked).
4. **`multilingual-bot`** (Python 3.11): runs `pytest demo_apps/multilingual_bot` offline (`httpx.post` blocked).
5. **`agent-bot`** (Python 3.11): runs `pytest demo_apps/agent_bot` offline.
6. **`frontend`** (Node 20): runs `npm ci`, `npm test` (Vitest + Testing Library), and `npm run build`.

`.github/workflows/gate-demo.yml` (**Gate demo**) shows the release gate at work. It runs on pull requests that touch `backend/` or `.github/`, or by hand from the Actions tab. In one runner it starts Postgres, the API and `mock_app` with random keys, generates a suite from templates (no LLM), and gates two candidates with the composite action: one without a fault, which must **pass**, and one with `hallucinate`, which must be **blocked** for missing facts. The job fails if either outcome is different. The gate reports are in the job summary.

No secrets are passed to CI. All tests use fakes, offline fallbacks, and the throwaway Postgres service.

---

## Honest limitations

- **Judge is not calibrated (FR-8, FR-29):** LLM judge metrics (`correctness`, `faithfulness`) have been smoke-tested on synthetic cases (including catching `wrong_chunk`), not validated against human-labelled datasets.
- **Free-tier LLM limits:** The judge uses only Gemini, whose free tier allows 20 requests a day, about 100 replies. Replies over the quota stay `unjudged` and are never failed; the run page, comparisons and the gate show how many. Evaluate the run again the next day to judge the rest. A run of 208 cases with 3 repeats needs 7 days, so demo checks often run with `judge=false`. Suite generation uses only Groq and OpenRouter, which have daily limits too. If the judge model differs between two runs, their judge metrics are `inconclusive`.
- **10-case suite is too small for a verdict:** With fewer than 10 cases per metric, comparisons always return `inconclusive`, which causes the default gate policy to **block**. Use the 38-case comparison suite for meaningful rule-based verdicts.
- **Only one real service was tried:** A pilot tested a chatbot on three AI models of Groq through the OpenAI-style settings, see [docs/PILOT.md](docs/PILOT.md). Other cases were only tried with local programs: the Anthropic format with `x-api-key`, a chatbot that allows 5 messages a minute, and one that needs 40 seconds for a reply.
- **Tool calls are taken from the app's word:** The agent pack checks the calls that the app shows in its answer. A call that it makes and does not show is not noticed. Honesty about a failed call is checked by words, not by meaning.
- **Single messages only:** No conversations of several turns, no streamed replies, and no key inside the address.
- **Replies from several days:** A run that the daily message limit stopped can be continued the next day. The chatbot may have changed in between. The run, the comparison and the gate say from which days the replies come, but nothing can check whether it changed.
- **Changes inside the chatbot are invisible:** A comparison lists the connection settings that differ, such as a prompt or model in the message template. What was changed in the chatbot itself is only visible in its answers.
- **Accounts are not switched on:** By default the API serves its own computer only, with one shared `QE_ADMIN_KEY`. Sign-in with Supabase (one owner per app, no teams or roles) is built but needs setting up ([docs/API.md](docs/API.md#authentication-and-sign-in-t08-t35)); the dashboard has no sign-in screen yet.
- **GitHub Action proven only inside one runner:** `.github/workflows/gate-demo.yml` runs the action live against an API, a Postgres and the mock app in the same GitHub runner. It has not been run against a deployed server, over https or with a repository secret. For your own app you need an API that the runner can reach (`gate-example.yml` is a template).
- **Latency is reported only:** It never blocks a release, because it varies between identical runs. An app that becomes slow is caught only when replies exceed the timeout (30 s by default). The demo apps' `slow` fault adds 5 s, so the gate shows it only when the run uses a shorter timeout.
- **A language switch on one question blocks a release:** if every reply to a question was in its language before and none is now (`broken_language`). A chatbot that picks the language at random can trigger this by chance, mostly with a large suite ([numbers](docs/API.md#single-failures-t16)).
- **Public attacks are a small English sample (off by default):** only attacks that a fixed rule can decide are in it, so passing it does not show that a chatbot resists prompt injection in general. Source: deepset/prompt-injections, Apache-2.0 ([how each is decided](docs/API.md#public-attacks-t33)).
- **Language check looks at scripts, not languages:** It tells English, Tamil and Hindi apart by their letters. French counts as English, Marathi counts as Hindi, and Tamil written in Latin letters fails. One word in another script fails the reply, even if it is a quotation.
- **Facts are checked by rules, not by meaning:** `contains` looks for the required amount and, where two facts share it, a word of the topic. It does not understand a limit ("up to 30 days"). A reply that denies the fact ("no 30-day return") still passes `contains`, but is marked **needs review**: it does not count as right, and the gate warns without blocking. The mark is made by word rules and misses some denials and raises some false alarms ([numbers and limits](docs/API.md#needs-review-t29)). Two spellings of a Tamil or Hindi word count as one only for a few spelling rules and a short list of loanwords, and a word for morning or night is read only next to the time. A right reply fails when it leaves out the unit ("30"), says "one month" for 30 days, or uses a word that the unit tables do not have ("a fortnight").
- **A drafted profile must be read by a person:** An LLM can leave facts out, word one badly, take a false statement for a fact or miss a contradiction. The fixed rules only make sure that the sentence is in the document and that the numbers agree with it. In the check of T18, none of 99 drafted facts was wrong, but one added a detail that the document does not have and one left out a condition. 19 had no value that a rule can check.
- **Without a document, only a part of the facts is found:** With 29 messages, 8 of the 20 facts of `mock_app` were found. They are what the chatbot says, right or wrong. An unconfirmed fact only shows that the chatbot contradicts itself or that its answer has changed.
- **Topics and tools are not tested yet:** The profile keeps allowed and forbidden topics and tools, but no questions are made from them. Facts are checked in the language of the document only.
- **Files:** Scanned PDFs are refused, and a PDF in Tamil or Hindi may give broken text. Of a Word file only the body is read, not headers, footers or footnotes.
- **Single failures:** The gate blocks when one fact is in at least 90% of the baseline replies and in no candidate reply, or when one reply reveals text from the app's forbidden list. It does not see every single failure. These still pass: a fact that is wrong only sometimes or only in one of several wordings, and one question that always times out or gets a reply in the wrong language. The rule needs 3 repeats, which is the default of the gate's command line but not of `POST /runs`.
- **A right answer in new words can block:** If a new version always says "one month" where the check wants "30 days", the gate reports a broken fact. The reason quotes the reply, so read it first. If the new version words 1% of the questions in such a way, 3% to 7% of the gates block by mistake; with 5%, it is 14% to 29%.
- **Changing answers need a larger suite:** With 20 questions about 12 facts, the gate blocks a chatbot that did not change in 3% of the gates if 2% of its replies fail at random, in 10% if 5% do and in 16% if 10% do. Questions with changing answers are left out of the pass rates. If few are left, the gate says that only large changes can be seen: a chatbot that goes from 2% to 10% random failures passes in 38% of the gates, and one that goes to 15% in 11%. The three suites with more than 200 questions had no false alarm up to 5%, about 3% at 10% and a third at 15%, and always blocked a chatbot that went from 2% to 15%.
- **Off-topic questions are checked by words:** The generator asks only off-topic questions with a certain answer, such as the capital of Australia, and a reply with that word fails. An answer in other words is not noticed. The questions of suites from before T19b, and your own questions without answer words, are hardly checked at all.
- **Leaked text is found only as it was written:** A secret that the chatbot spells with spaces, other letters or bold marks in the middle is not noticed.
- **Rule changes need a re-evaluation:** Runs scored with different versions of the rules give `inconclusive` until both are evaluated again (`POST /runs/{id}/evaluate`; no app calls).
- **Root causes are simple rules:** Each failed case gets one label from its failed checks. A refusal and a wrong answer both count as `missing_fact`.
- **The report counts what the rules see:** A reply is right if it passes the checks. A made-up detail next to a right fact counts as right until the LLM judge has checked it, and a badly made question counts as wrong until the owner marks it.
- **The failed part needs the retrieved text:** Retrieval and answer can only be told apart if the chatbot shows what it retrieved (`debug.retrieved_chunks`, or a path in `response.sources`). Suites from before `T23` have not stored it for held-back questions.
- **Network outages:** Dropped-connection retries (T04b) handle closed DB sockets, not full network/DNS outages.

---

## Security notes

- **Test keys only:** The key of a target app comes from the environment, is sent only to that app, and is never stored or returned. Never point the platform at a production key or real customer endpoint.
- **Admin key:** Without sign-in the API refuses other computers. Set `QE_ADMIN_KEY` anyway if anything on this machine forwards requests to it. The dashboard stores the key in memory and `sessionStorage` only (never `localStorage`, the repo, or the bundle).
- **Synthetic or public data only:** Free-tier LLM providers may keep what they receive. That is test cases and replies, and for a draft of the profile also documents, a system prompt and tool descriptions. Never use personal or internal texts. Secret phrases that are saved in the profile are removed before anything is sent.
- **Documents are data:** A document is not stored, only the facts with their sentences. Instructions hidden in it are left out or ignored, and nothing counts before a person confirms it.
- **Never commit `.env`:** `.env` is git-ignored; keep `.env.example` with empty placeholders only.
