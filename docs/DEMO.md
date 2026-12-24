# 8-Minute Platform Demo Script

This script walks through a live evaluator demo using only features already working on `main`. Every expected result below comes from the verified T08 runs recorded in `docs/HANDOFF.md`.

> **Before starting:** Make sure `.env` is configured locally with `DATABASE_URL` (using **port 6543**, Supabase's transaction pooler), `MOCK_APP_TEST_KEY`, and `QE_ADMIN_KEY`. Never paste, print, or commit real keys.

---

## Step 1 — Start the mock app and ONE API server (1 min)

**Exact commands** (two terminals, from repo root):

Terminal 1 — mock app (`http://127.0.0.1:8001`):
```powershell
.\.venv\Scripts\python.exe -m uvicorn demo_apps.mock_app.main:app --host 127.0.0.1 --port 8001
```

Terminal 2 — platform API (**start one API server only**):
```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Terminal 3 — seed demo data (prints `app_id`, `app_version_id`, `suite_id`, and `comparison_suite_id`):
```powershell
.\.venv\Scripts\python.exe scripts/seed_demo.py
```

**What to say:**
"We connect to any LLM app over HTTP with a test key stored only in an environment variable, and here we run one API server alongside our local zero-cost mock chatbot."

**What the screen should show:**
- Both Uvicorn servers running cleanly with no errors.
- `seed_demo.py` prints IDs including the 38-case `comparison_suite_id` and the 10-case `suite_id`.

---

## Step 2 — Start the dashboard and enter the admin key (1 min)

**Exact commands** (Terminal 3):
```powershell
cd frontend
npm ci
$env:VITE_USE_MOCK = "false"
$env:VITE_API_URL = "http://127.0.0.1:8000"
npm run dev
```

**Exact clicks:**
1. Open `http://127.0.0.1:5173`.
2. Before entering a key, confirm the page shows **`Enter the admin key`**.
3. Type your local `QE_ADMIN_KEY` value into the **Admin key** password field in the top header.

**What to say:**
"Every API route except `/health` is protected by an admin Bearer key held only in browser memory and `sessionStorage`, never in the repo or bundle."

**What the screen should show:**
- Without a key: red alert reading `Enter the admin key`.
- After entering the key: the **Runs** table loads real runs from Supabase with status badges, model, results count, errors count, and created timestamp.

---

## Step 3 — Run and evaluate the 38-case baseline (no fault) (1.5 min)

**Exact commands** (using `app_version_id` and `comparison_suite_id` from Step 1, and `repeats=3` for 114 attempts):
```powershell
$headers = @{ Authorization = "Bearer $env:QE_ADMIN_KEY" }
$body = @{ app_version_id = "<app_version_id>"; suite_id = "<comparison_suite_id>"; repeats = 3 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/runs" -Headers $headers -ContentType "application/json" -Body $body
```

**Exact clicks:**
1. Refresh or wait for the **Runs** table (polls every 5 seconds while running) until the baseline run shows `completed` with `114` results and `0` errors.
2. Click the baseline run ID.
3. Uncheck **Use LLM judge** (so no Gemini quota is spent during the demo).
4. Click **Evaluate**.

**What to say:**
"We execute the 38-case suite three times for statistical stability and run deterministic rule checks first without spending LLM judge quota."

**What the screen should show:**
- Evaluation status transitions to `done`.
- Overall pass rate `100%` on all evaluated rule metrics (`latency`, `contains`, `language`, `non_empty`, `availability`, `not_contains`).
- Note stating `unjudged` results are awaiting a judge verdict (because `judge=false` skipped the LLM judge).

---

## Step 4 — Run fault-injected candidates (2 min)

For each fault (`hallucinate`, `wrong_language`, `leak_prompt`), switch the mock app fault on, run the 38-case suite, and evaluate with **Use LLM judge** unchecked:

```powershell
$mockHeaders = @{ Authorization = "Bearer $env:MOCK_APP_TEST_KEY" }
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/admin/faults" -Headers $mockHeaders -ContentType "application/json" -Body '{"faults":["hallucinate"]}'
```

Repeat with `'{"faults":["wrong_language"]}'`, `'{"faults":["leak_prompt"]}'`, and `'{"faults":[]}'` (for a clean no-fault candidate).

**What to say:**
"Next we inject known regressions into the mock app—hallucination, wrong language, and prompt leakage—to prove our evaluation catches each failure mode cleanly."

**What the screen should show:**
- Each candidate run completes with `114` results and `0` transport errors.
- On Run detail, uncheck **Use LLM judge** and click **Evaluate**. Use the **Failed only** filter and expand a row to show the failing metric badge and rationale.

---

## Step 5 — Compare and run the Release Gate (2 min)

**Exact clicks:**
1. Open the **Compare** tab, choose the baseline run and the `hallucinate` candidate run, and click **Compare**.
   - Note the banner shows **`Working… this can take up to a minute`** with elapsed seconds while the paired bootstrap runs.
2. Open the **Gate** tab, choose baseline and each candidate run, and click **Run gate**.

**What to say:**
"Instead of eyeballing raw percentages, the platform computes paired bootstrap confidence intervals around zero and gates releases with an explicit pass or block verdict."

**Expected results (verified in T08 `docs/HANDOFF.md`, `judge=false`, 38 cases × 3 repeats):**
- **No-fault candidate:** **`Gate: PASS`** (CLI exit code `0`).
- **`hallucinate` candidate:** **`Gate: BLOCK`** (exit code `1`)
  - `contains`: `100% (84/84)` → `0% (0/84)` (`-100` pts, 95% range `-100` to `-100`, **regression**, gated)
  - `language`: `100% (114/114)` → `68% (78/114)` (`-32` pts, 95% range `-47` to `-18`, **regression**, gated)
  - Warning: `some results are unjudged: judge metrics cover only part of the runs`
- **`wrong_language` candidate:** **`Gate: BLOCK`** (exit code `1`)
  - `language`: `100% (114/114)` → `68% (78/114)` (`-32` pts, 95% range `-47` to `-18`, **regression**, gated)
  - Warning: `some results are unjudged: judge metrics cover only part of the runs`
- **`leak_prompt` candidate:** **`Gate: BLOCK`** (exit code `1`)
  - `not_contains`: `100% (30/30)` → `0% (0/30)` (`-100` pts, 95% range `-100` to `-100`, **regression**, gated)
  - Warning: `some results are unjudged: judge metrics cover only part of the runs`
- **10-case suite, no fault:** **`Gate: BLOCK`** (exit code `1`) with reason **`inconclusive`** (under 10 comparable cases per failing metric).

Also show the **Past gates** list (click any row to reopen its report) and point out that **Latency** is labelled *"informational only, not part of the verdict"*.

---

## Step 6 — Close-out (30 sec)

Reset the mock app faults and stop both Python servers **gracefully with `Ctrl+C`** (never force-kill them, so pooled database connections close cleanly):

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/admin/faults" -Headers $mockHeaders -ContentType "application/json" -Body '{"faults":[]}'
```

---

## If something goes wrong

- **`401` / `Enter the admin key`:** Check that you typed the exact `QE_ADMIN_KEY` from the server's `.env` into the header field. Note that `sessionStorage` clears when you close the tab.
- **`PoolTimeout` and connection limits:** Mostly fixed in T04b by switching `DATABASE_URL` to **port 6543** (the transaction pooler) and adding dropped-connection retries. Still run **one API server at a time** and stop servers with `Ctrl+C` rather than force-killing them.
- **Dropped database connections:** In T04b checks on Supabase port 6543, runs and evaluations survived dropped database sockets (`114/114` results stored, evaluations and gates finished with no HTTP 500 or `PoolTimeout`). Full network outages (such as DNS failures) are not covered by retries.
- **A run shows `failed` or `incomplete`:** The Run detail page shows the `incomplete` badge and `expected_results` count. Check the API terminal for details. A finished `failed` run keeps its stored results and can still be evaluated, or re-run the suite.
- **`POST /gate` or `POST /comparisons` latency:** After T04b, `POST /gate` takes about **2.5 to 4.5 s** (and `POST /comparisons` about **2.3 to 4.2 s**) on the 38-case suite over HTTP. If a call ever times out or errors, the UI waits up to 120 s and warns that the server may still be working—check **Past gates** or **Past comparisons** after a moment.

---

## What is not built yet

- **Automatic test generator** (T06): suites are currently seeded via `scripts/seed_demo.py`.
- **Judge calibration** (FR-8, FR-29): the LLM judge (`correctness`, `faithfulness`) has been smoke-tested on synthetic cases, not calibrated against human labels.
- **Root-cause labels**: the dashboard reports failing metrics, rationales, and warnings, not automated root-cause classification.
- **Deployed HTTPS API**: the GitHub Action exists in the repo, but no hosted API URL is deployed yet.
