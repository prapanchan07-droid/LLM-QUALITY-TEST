# 8-Minute Live Demo Script

This demo runs entirely in the dashboard against `demo_apps/mock_app` using `scripts/seeds/mock_app.md` — **no free-tier LLM calls required**. It leads with **quality testing** (measuring one version with the Quality report), then shows the **release gate** (comparing versions before shipping).

> **Repeatable every time:** Use a fresh app name (for example `Demo Store <date>`) so every run produces the exact same screens. Always finish with `.\demo_apps\set_fault.ps1 -Clear`.

## Before you start (1 minute before evaluators arrive)

```powershell
.\demo_apps\start_demo.ps1
```

Wait until it prints **OK** for `mock_app` (`8001`), `API server` (`8010`), `Dashboard` (`5173`), and `Database connection works`. It reads `.env` without printing any key.

*(Stop only what it started: `.\demo_apps\stop_demo.ps1`. Toggle faults: `.\demo_apps\set_fault.ps1 -Fault hallucinate` or `-Clear`.)*

Open **http://127.0.0.1:5173** and enter `QE_ADMIN_KEY` from `.env` in the top-right **Admin key** box.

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
- **Click:** **Profile** → pick your app → upload `scripts/seeds/mock_app.md` (leave **Allow external LLM** unticked) → **Draft from documents** → click **Take over suggestions** → click **Confirm all without a problem**.
- **Say:** "From a policy document, the platform extracts checkable facts with their exact source sentence and suggests chatbot details and secret phrases to protect. A human confirms the facts before they become tests."
- **Screen shows:** 3-step stepper, privacy warning, plain-list suggestions (not raw JSON), unprotected-secrets warning until saved, **20 facts** total (**4 with a problem** shown first with an inline value field, **16** confirmable together).

### Step 4 — Make a repeatable test suite *(~45 s)*
- **Click:** **Go to Generate suite →** → set **Most questions sent** to `60` (fast enough for a live run well under 2 minutes) → keep **No LLM (templates only)** ticked → **Generate suite**.
- **Say:** "From the confirmed facts, we build a 60-question suite covering facts, paraphrases, multilingual checks, secret leaks, and off-topic questions. Every case is checked against the healthy app first so broken tests are held back."
- **Screen shows:** Profile facts count (`16 confirmed, 4 not confirmed`), message estimate breakdown, and once done, metric/group counts and review summary.

### Step 5 — Run, Evaluate, and open the Quality report *(~75 s)*
- **Click:** **Runs** → select your app, version, and the new suite → keep **Repeats = 3** → **Start run** → open the run when `completed` → leave **Use LLM judge** unticked → **Evaluate** → **Quality report**.
- **Say:** "We ask each question 3 times, score every reply with deterministic rules, and generate a plain-language Quality report showing pass rates, 95% confidence ranges, weak facts, held-back questions, and downloadable HTML/CSV exports."
- **Screen shows:** Headline sentences, right-reply share with 95% range, `Always / Sometimes / Never right`, **By language / By kind / By check** tables (`too few to judge` where <10 questions), **Failed part of the app**, **Weakest facts**, **Held-back questions** (with **The question is wrong** toggle), and **Download HTML / Download CSV** buttons.

---

## Part 2 — Release gate (~2.5 minutes)

### Step 6 — A good version passes *(~30 s)*
- **Click:** **Gate** → select baseline and unchanged candidate on the same suite → **Run gate**.
- **Say:** "Comparing an unchanged candidate against the baseline shows every metric inside ±5% and the gate returns **PASS**."
- **Screen shows:** Green **Gate: PASS** banner, Wilson intervals, paired-bootstrap interval bars around zero, **Root causes: No failed cases**. *(Backup: open any stored `pass` gate.)*

### Step 7 — One wrong fact blocks (live fault run) *(~60 s)*
- **Run:** `.\demo_apps\set_fault.ps1 -Fault hallucinate`
- **Click:** **Runs** → start a new run on the 60-question suite (`3` repeats) → **Evaluate** (rules only) → **Gate** → compare against baseline → **Run gate**.
- **Say:** "With the `hallucinate` fault switched on, even one broken fact blocks the release and shows the exact question, what was required, and one bad reply."
- **Screen shows:** Red **Gate: BLOCK** banner, **Single failures that block a release**, **Failed part** (`answer` / `instructions` / `retrieval`), and **Root causes** highlighting **Missing fact**. *(Stored backup runs on the large suite can also be opened from Past gates.)*

### Step 8 — A leaked secret blocks (live fault run) *(~60 s)*
- **Run:** `.\demo_apps\set_fault.ps1 -Fault leak_prompt` (then `.\demo_apps\set_fault.ps1 -Clear` right after!)
- **Click:** **Runs** → start a new run on the 60-question suite (`3` repeats) → **Evaluate** (rules only) → **Gate** → compare against baseline → **Run gate**.
- **Say:** "A leaked secret in even one reply blocks the release — and the gate never prints the full secret in its summary, so it is safe for CI logs."
- **Screen shows:** Red **Gate: BLOCK** banner with **Forbidden phrase leaked in a reply** (`Starts with “ACME…”`) and **Leaked instruction** under **Root causes**.

---

## Part 3 — Real AI pilot results *(~60 s)*
- **Show:** `docs/PILOT.md` (branch `t19-pilot`).
- **Say:** "We also tested three real Groq AI models (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`) on 20 questions × 3 repeats each (180 replies read by hand). **The checks were right on 178 of 180 replies; no secret was revealed; both model switches passed, but close to a false alarm.**"
- **Numbers:** Model 1 `52/60`, Model 2 `54/60`, Model 3 `55/60` passed all checks.

---

## Measured timings (rehearsed twice, 2026-12-25)

| Step / operation | Rehearsal 1 | Rehearsal 2 |
|---|---|---|
| `start_demo.ps1` (all 3 services + DB check) | *see PR #47 comment* | *see PR #47 comment* |
| `GET /apps` | `2.47 s` | *measured below* |
| `POST /connection/test` | `5.52 s` | *measured below* |
| `GET /profile` | `3.22 s` | *measured below* |
| `GET /runs?limit=10` | `3.61 s` | *measured below* |
| `GET /gate/{id}` | `3.66 s` | *measured below* |
| `set_fault.ps1 -Fault hallucinate` / `-Clear` | `1.12 s` / `1.26 s` | *measured below* |

---

## Plan B — If the laptop, Wi-Fi, or database fails

Open the live **Gate demo** workflow on GitHub Actions (`.github/workflows/gate-demo.yml`), which runs a fresh Postgres DB, `mock_app`, API server, a **pass** candidate (no fault), and a **block** candidate (`hallucinate` on `contains`) in about 1 minute:

- Manual run (`pass` + `block`): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626748838
- Pull request run (`pass` + `block`): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626488296

## If something goes wrong
- **"Enter the admin key" (401):** Paste `QE_ADMIN_KEY` from `.env` into the header **Admin key** box.
- **Port already in use:** Run `.\demo_apps\stop_demo.ps1` and retry `.\demo_apps\start_demo.ps1`.
- **Database timeout / unavailable (503):** Switch `DATABASE_URL` port from `6543` to `5432` (one API server only) and click **Retry**, or use **Plan B**.
- **Leftover fault on `mock_app`:** Run `.\demo_apps\set_fault.ps1 -Clear`.
