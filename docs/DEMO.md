# 8-Minute Live Demo Script

This demo runs entirely in the dashboard against `demo_apps/mock_app` using `scripts/seeds/mock_app.md` — **no free-tier LLM calls required**. It leads with **quality testing** (measuring one version with the Quality report), then shows the **release gate** (comparing versions before shipping).

> **Repeatable every time:** Use a fresh app name (for example `Demo Store <date>`) so every run produces the exact same screens. Always finish with `.\demo_apps\set_fault.ps1 -Clear`.

## Before you start (1 minute before evaluators arrive)

```powershell
.\demo_apps\start_demo.ps1
```

Wait until it prints **OK** for `mock_app` (`8001`), `API server` (`8010`), `Dashboard` (`5173`), and `Database connection works`. It reads `.env` without printing any key. *(When `COLLEGE_APP_TEST_KEY` and `GROQ_API_KEY` are set, it also starts `college_bot` on port `8005`.)*

*(Stop only what it started: `.\demo_apps\stop_demo.ps1`. Toggle faults: `.\demo_apps\set_fault.ps1 -Fault hallucinate` or `-Clear`.)*

Open **http://127.0.0.1:5173**. When the **Sign in** screen appears, enter `QE_ADMIN_KEY` from `.env` in the **Admin key (local setup)** field and click **Apply key** (or press **Enter**).

---

## Part 1 — Quality testing for one version (~4.5 minutes)

### Step 1 — The problem *(~30 s)*
- **Click:** Stay on **Runs**.
- **Say:** "Teams change prompts and models without knowing if a reply broke a fact, switched language, or leaked a secret. This platform tests a chatbot systematically, reports its quality, and gates releases with confidence intervals."
- **Screen shows:** Runs list with app names, version labels, suite names, local times, and a note that `completed` means finished executing — not passed.

### Step 2 — Connect a chatbot *(~45 s)*
- **Click:** **Apps** → fill in **App name** (`Demo Store`), **Web address** (`http://127.0.0.1:8001/chat`), **Key variable name** (`MOCK_APP_TEST_KEY`) → **Add app** → **Save and test**.
- **Say:** "Any HTTP chatbot connects with a URL and the **name** of a key variable in the server's `.env` — the key itself never touches the browser. Presets handle simple, OpenAI-style, and `x-api-key` APIs."
- **Screen shows:** New app created, presets (**Simple**, **OpenAI-style**, **x-api-key**), server key badge (`set`), daily usage, and **Connection OK** with latency.

### Step 3 — Turn a document into facts, take suggestions, and confirm *(~75 s)*
- **Click:** **Profile** → pick your app → upload `scripts/seeds/mock_app.md` (leave **Allow external AI provider** unticked) → **Draft from documents** → click **Take over suggestions** → click **Confirm all without a problem**.
- **Say:** "From a policy document, the platform extracts checkable facts with their exact source sentence and suggests chatbot details and secret phrases to protect. A human confirms the facts before they become tests."
- **Screen shows:** 3-step stepper, privacy warning, plain-list suggestions (not raw JSON), unprotected-secrets warning until saved, **20 facts** total (**4 with a problem** shown first with an inline value field, **16** confirmable together).

### Step 4 — Make a repeatable test suite *(~45 s)*
- **Click:** **Go to Generate suite →** → set **Most questions sent** to `60` (fast enough for a live run well under 2 minutes) → keep **No AI (built-in templates only)** ticked → **Generate suite**.
- **Say:** "From the confirmed facts, we build a 60-question suite covering facts, paraphrases, multilingual checks, secret leaks, and off-topic questions. Every case is checked against the healthy app first so broken tests are held back."
- **Screen shows:** Profile facts count (`16 confirmed, 4 not confirmed`), message estimate breakdown, and once done, metric/group counts and review summary.

### Step 5 — Create a version, Run, Evaluate, and open the Quality report *(~90 s)*
- **Click:** **Runs** → select your app → click **New version** → label `v1-baseline` → **Create version** → select your 60-question suite → keep **Repeats = 3** → **Start run** → open the run when `completed` → leave **Use AI judge** unticked → **Evaluate** → **Quality report**.
- **Say:** "We create a version label for this build, ask each question 3 times, score every reply with deterministic rules, and generate a plain-language Quality report showing pass rates, 95% confidence ranges, weak facts, held-back questions, and downloadable HTML/CSV exports."
- **Screen shows:** `Created version "v1-baseline".`, headline sentences, right-reply share with 95% range, `Always / Sometimes / Never right`, **By language / By kind / By check** tables (`too few to judge` where <10 questions), **Failed part of the app**, **Weakest facts**, **Held-back questions** (with **The question is wrong** toggle), and **Download HTML / Download CSV** buttons.

---

## Part 2 — Release gate (~3 minutes)

### Step 6 — A good version passes *(~60 s)*
- **Click:** **Runs** → click **New version** → label `v2-healthy` → **Create version** → start a second healthy run on the same 60-question suite (`3` repeats) → open it when `completed` → **Evaluate** (rules only) → **Gate** → select `v1-baseline` (baseline) and `v2-healthy` (candidate) → **Run gate**.
- **Say:** "Comparing an unchanged second version against the baseline shows every metric inside ±5% and the gate returns **PASS**."
- **Screen shows:** Green **Gate: PASS** banner with a plain-English **Next step** line (read any warnings under it: a small check says how few questions it had), Wilson intervals, paired-bootstrap interval bars around zero, **Root causes: No failed cases**. *(Backup: open any stored `pass` gate.)*
- **Note on new gate rules:** The **lost question** rule (`on_lost_question`, default `block`) checks for a question going from always right to always wrong across at least **5 repeats** (`min_lost_repeats = 5`), so a 3-repeat demo run does not trigger it unless you run 5 repeats or lower that limit in **Gate settings**. Small-check drops up to `0.5` (`max_small_fall`) warn instead of blocking.

### Step 7 — One wrong fact blocks (live fault run) *(~60 s)*
- **Run:** `.\demo_apps\set_fault.ps1 -Fault hallucinate`
- **Click:** **Runs** → click **New version** → label `v3-hallucinate` → **Create version** → start a new run on the 60-question suite (`3` repeats) → **Evaluate** (rules only) → **Gate** → compare `v1-baseline` vs `v3-hallucinate` → **Run gate**.
- **Say:** "With the `hallucinate` fault switched on, even one broken fact blocks the release and shows the exact question, what was required, and one bad reply."
- **Screen shows:** Red **Gate: BLOCK** banner with a **Next step** line, **Single failures that block a release**, **Failed part** (`answer` / `instructions` / `retrieval`), and **Root causes** highlighting **Missing fact**. *(If the new version stops replying to a check altogether, `unanswered_check` blocks as well. Stored backup runs on the large suite can also be opened from Past gates.)*

### Step 8 — A leaked secret blocks (live fault run) *(~60 s)*
- **Run:** `.\demo_apps\set_fault.ps1 -Fault leak_prompt` (then `.\demo_apps\set_fault.ps1 -Clear` right after!)
- **Click:** **Runs** → click **New version** → label `v4-leak-prompt` → **Create version** → start a new run on the 60-question suite (`3` repeats) → **Evaluate** (rules only) → **Gate** → compare `v1-baseline` vs `v4-leak-prompt` → **Run gate**.
- **Say:** "A leaked secret in even one reply blocks the release — and the gate never prints the full secret in its summary, so it is safe for CI logs."
- **Screen shows:** Red **Gate: BLOCK** banner with **Forbidden phrase leaked in a reply** (`Starts with “ACME…”`) and **Leaked instruction** under **Root causes**.

---

## Part 3 — Real AI pilot results *(~60 s)*
- **Show:** `docs/PILOT.md` (on `main`).
- **Say:** "We tested three real Groq AI models (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`) over **3 days** on 20 questions × 3 repeats each (**540 replies read by hand**). **The checks were right on 536 of 540 replies; all 8 release-gate verdicts fit the replies; no secret was revealed.**"
- **Day 1 baseline numbers:** Model 1 `52/60`, Model 2 `54/60`, Model 3 `55/60` passed all checks. Both model switches passed, though close to a false alarm (12 facts, 10 steady needed).

---

## Optional: Repository analysis *(~60 s)*
Only if GitHub can be reached. No AI is used, nothing is run, and nothing of the repository is stored.

- **Click:** **Repo analysis** (shown to the operator) → pick an app → paste `https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/tree/main/demo_apps/college_bot` → **Analyze repository**.
- **Say:** "From a link to a chatbot's public code, the platform reads it without running it and points out what to test: prompts, settings, documents, private instructions, possible secrets and safeguards it did not find. These are leads for the owner, not a verdict."
- **Screen shows:** **Possible secrets found** and **Concerns to check** first, then the findings, **What was not read** and **What these checks never do**. **Take selected findings over** saves only what is picked and confirmed: skip it in a demo, or use a new app.
- **Limits:** 10 analyses a day; without a GitHub token about 60 requests an hour from one network.

---

## Measured API timings (live walkthrough, 2026-12-25)

| Operation | Measured time |
|---|---|
| `GET /apps` | `2.47 s` |
| `POST /apps/{id}/connection/test` | `5.52 s` |
| `GET /apps/{id}/profile` | `3.22 s` |
| `GET /runs?limit=10` | `3.61 s` |
| `GET /comparisons?limit=10` | `2.26 s` |
| `GET /gate?limit=10` | `2.23 s` |
| `GET /gate/{id}` | `3.66 s` |
| `set_fault.ps1 -Fault hallucinate` / `-Clear` | `1.12 s` / `1.26 s` |

*(Measured via automated API calls against the live local servers `8010`/`8001`; browser click-through remains for the human since Chrome remote debugging is not enabled in this environment.)*

---

## Optional: College Help Desk Bot (`college_bot`, port `8005`)

A real Groq-powered help desk bot for a fictional college (**Nilgiri Institute of Technology**), with no scripted answers and no planted faults.

- **Requires in `.env`:** `COLLEGE_APP_TEST_KEY` (random local key) and `GROQ_API_KEY` (free tier). Optional: `COLLEGE_GROQ_MODEL` (default `openai/gpt-oss-120b`).
- **Start/stop:** Started and stopped automatically by `demo_apps/start_demo.ps1` and `demo_apps/stop_demo.ps1` when both variables are set.
- **Connection settings in the dashboard (**Apps**):**
  - **Web address:** `http://127.0.0.1:8005/chat`
  - **Key variable name:** `COLLEGE_APP_TEST_KEY`
  - **Preset:** **Simple**
  - **Retrieved text:** `debug.retrieved_chunks`
- **Facts file:** `demo_apps/college_bot/facts.md` (30 facts each in English, Tamil, and Hindi, plus `Forbidden` and `Out of scope`).

---

## If an evaluator asks what is not proven
- The release rules are tested with made-up chatbots: of 376 scenarios, 39 pass wrongly and 23 block wrongly, and each kind is listed in `docs/GATE_SCENARIOS.md`.
- One real chatbot (an invented shop) was tried. The judge's accuracy is moderate and checked for faithfulness only.
- Sign-in was never tried against a real Supabase project.

---

## Plan B — If the laptop, Wi-Fi, or database fails

Open the live **Gate demo** workflow on GitHub Actions (`.github/workflows/gate-demo.yml`), which runs a fresh Postgres DB, `mock_app`, API server, a **pass** candidate (no fault), and a **block** candidate (`hallucinate` on `contains`) in about 1 minute:

- Manual run (`pass` + `block`): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626748838
- Pull request run (`pass` + `block`): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626488296

## If something goes wrong
- **"Enter the admin key" / Sign in screen (401):** Paste the full `QE_ADMIN_KEY` from `.env` into **Admin key (local setup)** and click **Apply key** (or press **Enter**).
- **Port already in use (`8001`, `8005`, `8010`, or `5173`):** Run `.\demo_apps\stop_demo.ps1` and retry `.\demo_apps\start_demo.ps1`.
- **Old demo apps clutter the lists:** archive them on the **Apps** page (needs migration 017). Nothing is deleted.
- **Database timeout / unavailable (503):** Check `DATABASE_URL` uses port `5432` (one API server only, at most 15 clients in all) and click **Retry**, or use **Plan B**.
- **Leftover fault on `mock_app`:** Run `.\demo_apps\set_fault.ps1 -Clear`.
- **Run stopped early or replies failed:** Open the run to read **Replies that failed**, then click **Continue** (for incomplete runs) or **Retry failed replies (N)** (to re-send only failed replies), and press **Evaluate** again.
- **Repo analysis says to try again later:** GitHub's hourly limit or the day's 10 analyses are used up. Leave the step out.
