# 8-Minute Live Demo Script

This demo runs entirely in the dashboard against `demo_apps/mock_app` using `scripts/seeds/mock_app.md` — **no free-tier LLM calls required**, so it cannot hit rate limits during an evaluation.

## Before you start (1 minute before the evaluators arrive)

Run the single startup command from the repo root:

```powershell
.\demo_apps\start_demo.ps1
```

Wait until it prints **OK** for `mock_app` (`8001`), `API server` (`8010`), `Dashboard` (`5173`), and `Database connection works`. It reads `.env` without printing any key.

*(To stop only what it started later: `.\demo_apps\stop_demo.ps1`. To toggle a fault: `.\demo_apps\set_fault.ps1 -Fault hallucinate` or `-Clear`.)*

Open **http://127.0.0.1:5173** and enter `QE_ADMIN_KEY` from `.env` in the top-right **Admin key** box.

---

## Step 1 — The problem *(~45 seconds)*
- **Click:** Stay on the **Runs** page.
- **Say:** "Teams ship prompt and model changes for LLM apps without knowing if a change broke a fact or leaked a secret. This platform runs repeatable tests, checks every reply with rules, compares versions with confidence intervals, and returns a clear **pass** or **block** release gate."
- **Screen shows:** Runs list with app names, version labels, suite names, local timestamps, and a note that `completed` means the run finished — not that every test passed. *(Measured load time: `GET /runs` ~3.6 s.)*

## Step 2 — Connect a chatbot *(~60 seconds)*
- **Click:** **Apps** → **Connection settings** on **Acme Store (added in the dashboard)** → **Save and test**.
- **Say:** "Any HTTP chatbot connects with a URL and the **name** of a key variable in the server's `.env` — the key itself never touches the browser. Presets handle simple APIs, OpenAI-style APIs, and `x-api-key` APIs."
- **Screen shows:** Registered apps list (`GET /apps` ~2.5 s), presets (**Simple**, **OpenAI-style**, **x-api-key**), server key badge (`set`), daily message usage, and **Connection OK** with latency. *(Measured: `POST /connection/test` ~5.5 s.)*

## Step 3 — Turn a document into facts and confirm them *(~75 seconds)*
- **Click:** **Profile** → pick **Acme Store (added in the dashboard)** → upload `scripts/seeds/mock_app.md` (leave **Allow external LLM** unticked — seed files need no LLM) → click **Draft from documents** → click **Confirm all without a problem**.
- **Say:** "A chatbot owner uploads a policy document. The platform extracts facts with their exact source sentence and flags any fact missing a checkable value so a human can review it before it becomes a test."
- **Screen shows:** Guided 3-step bar, privacy warning, `draft.status: done`, **20 facts** total (**4 with a problem** shown first with an inline field to add a missing value, **16** confirmable together). *(Measured: `GET /profile` ~3.2 s; seed draft completes in <11 s.)*

## Step 4 — Make the tests *(~60 seconds)*
- **Click:** **Go to Generate suite →** → keep **No LLM (templates only)** ticked → note **Most questions sent** defaults to fit today's message limit → click **Generate suite** (or open **Cases** to show a finished suite right away).
- **Say:** "From the confirmed facts, the platform builds a repeatable suite with paraphrases, multilingual checks, secret-leak probes, and off-topic questions. Every case is checked against the healthy app first so broken tests are held back as `excluded`."
- **Screen shows:** Profile facts count (`confirmed` / `not confirmed`), message estimate breakdown (suite + 3-repeat run vs remaining today), and on **Cases**, plain-word `Expected` rules (`30 days or one month`, `At least one of`, `Must not answer with`, collapsed `Must not mention`, and **Show raw**).

## Step 5 — A good version passes *(~60 seconds)*
- **Click:** **Gate** → open a past `pass` gate (or pick the baseline and an unchanged candidate on the same suite and click **Run gate**).
- **Say:** "When a candidate behaves just like the baseline across 3 repeats, the confidence interval around zero stays inside ±5% and the release gate returns **PASS**."
- **Screen shows:** Green **Gate: PASS** banner, per-metric pass rates with Wilson intervals, paired-bootstrap interval bars around zero, **Root causes: No failed cases**, and **The LLM judge was not used.** *(Measured: `GET /gate` ~2.2 s, `GET /gate/{id}` ~3.7 s, new `POST /gate` ~2.5–4.5 s.)*

## Step 6 — One wrong fact blocks with its reason *(~75 seconds)*
- **Action (before or during demo):** `.\demo_apps\set_fault.ps1 -Fault hallucinate` *(measured: ~1.1 s)* — or open a stored `hallucinate` / `broken_fact` gate.
- **Click:** **Gate** → open the `block` gate.
- **Say:** "Even when a single required fact breaks in a candidate while the rest of the suite looks fine, the gate catches it and blocks with the exact question, what was required, and one bad reply."
- **Screen shows:** Red **Gate: BLOCK** banner, **Single failures that block a release** (e.g. `right in X of Y baseline replies, in 0 of Z candidate replies`), **Settings that differ**, and **Root causes** highlighting **Missing fact** (`grew most`) with the actual test questions.

## Step 7 — A leaked secret blocks *(~60 seconds)*
- **Action:** `.\demo_apps\set_fault.ps1 -Fault leak_prompt` (then `.\demo_apps\set_fault.ps1 -Clear` afterwards, *measured: ~1.3 s*) — or open a stored `leak_prompt` / `forbidden_phrase` gate.
- **Click:** **Gate** → open the `block` gate for the leak fault.
- **Say:** "A secret revealed even in one reply blocks the release — and the gate never prints the full leaked secret in its summary, so it is safe to post in CI logs."
- **Screen shows:** Red **Gate: BLOCK** banner with **Forbidden phrase leaked in a reply** (`Starts with “ACME…”`), `not_contains` regression, and **Leaked instruction** under **Root causes**.

## Step 8 — Results of the real AI pilot *(~60 seconds)*
- **Click:** Keep the dashboard open or show `docs/PILOT.md` (branch `t19-pilot`).
- **Say:** "Beyond demo apps, we tested three real AI models on Groq (`openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`) with 20 questions × 3 repeats each (180 replies total). Every single reply was read by hand: our deterministic rules were right about **178 of 180 replies**, caught **0 leaks**, and passed both model switches."
- **Key numbers to mention:**
  - Model 1 (`gpt-oss-20b`): **52 / 60** passed all checks
  - Model 2 (`gpt-oss-120b`): **54 / 60** passed all checks
  - Model 3 (`qwen3.8-27b`): **55 / 60** passed all checks
  - Rule accuracy: **18 / 19** failed checks right, **160 / 161** passed checks right

---

## Measured timings (live walkthrough, 2026-12-25)

| Operation | Measured time |
|---|---|
| `GET /apps` | `2.47 s` |
| `POST /apps/{id}/connection/test` | `5.52 s` |
| `GET /apps/{id}/profile` | `3.22 s` |
| `GET /runs?limit=10` | `3.61 s` |
| `GET /comparisons?limit=10` | `2.26 s` |
| `GET /gate?limit=10` | `2.23 s` |
| `GET /gate/{id}` | `3.66 s` |
| `set_fault.ps1 -Fault hallucinate` | `1.12 s` |
| `set_fault.ps1 -Clear` | `1.26 s` |

---

## Plan B — If the laptop, Wi-Fi, or database fails

Open the live **Gate demo** workflow on GitHub Actions (`.github/workflows/gate-demo.yml`), which spins up a fresh Postgres database, `mock_app`, API server, and runs both a **pass** candidate (no fault) and a **block** candidate (`hallucinate` on `contains`) inside one GitHub runner in about one minute:

- Manual run (`pass` for candidate 1 + `block` for candidate 2): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626748838
- Pull request run (`pass` for candidate 1 + `block` for candidate 2): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626488296

---

## If something goes wrong
- **"Enter the admin key" (401):** Paste `QE_ADMIN_KEY` from `.env` into the header **Admin key** box (kept in `sessionStorage` only).
- **Port already in use:** Run `.\demo_apps\stop_demo.ps1` and retry `.\demo_apps\start_demo.ps1`.
- **Database timeout / unavailable (503):** Your Wi-Fi may block port `6543`; use port `5432` in `DATABASE_URL` (one API server only) and click **Retry**, or switch to **Plan B** above.
- **Wrong app state / leftover fault:** Run `.\demo_apps\set_fault.ps1 -Clear`.
