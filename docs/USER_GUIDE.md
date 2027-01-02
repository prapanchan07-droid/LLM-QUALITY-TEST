# User Guide

This guide explains how to use the **LLM Quality Engineering** dashboard in plain English. It checks a chatbot or AI app **before** you release a change, so you can see whether it got better or worse.

---

## Before you start

- If sign-in is turned off (local setup), type your **Admin key** in the top bar (or on the prompt shown if the API returns 401). Never paste real secret keys into git or documents.
- Only use **synthetic or public** data with free AI providers.
- Navigation tabs at the top of the screen:
  **Runs** · **Compare** · **Gate** · **Profile** · **Generate suite** · **Cases** · **Apps** · **Repo analysis** (operator only)
- A **Skip to main content** link appears when you press `Tab` from the top of the page. Every screen also shows a **Next step** note at the top explaining what to do there.

---

## Every screen and its buttons

### 1. Apps
Manage the chatbots you want to test.

- **Add a chatbot**
  - **App name**: a clear name (for example, `Acme Store`).
  - **Web address (endpoint URL)**: where the chatbot accepts chat requests (for example, `http://127.0.0.1:8001/chat`).
  - **Key variable name** (operator only, optional — leave blank if using **Chatbot key**): the environment variable name in the server's `.env` file (must end in `_TEST_KEY`, or be `QE_API_KEY`). Never paste the key itself here.
  - **Daily message limit** (optional): blank uses the default (100 a day, or none on `localhost`).
  - **Add app**: saves the app and opens its connection settings.
- **Registered apps**
  - **Show archived**: tick to show apps you previously archived.
  - **Connection settings**: opens the settings panel for that app.
  - **Archive** → **Confirm archive** / **Cancel**: hides the app from the default list without deleting its runs, comparisons, or gate results. (Requires migration `017_archive_apps.sql`.)
  - **Restore** (on archived apps): brings the app back so it can start new runs again.
- **Connection settings**
  - **Chatbot key** + **Save key** / **Remove key**: saves the chatbot's key encrypted on the server. It is never shown again.
  - **Presets**: **Simple (demo apps)**, **OpenAI-style**, **x-api-key (Anthropic-style)**.
  - **Key header**, **Key prefix**, **Reply field path**, **Sources field path**, **Tool calls field path**, **Stream path**, **Stream end**, **Timeout (seconds)**, **Max parallel messages**, **Requests per minute**, **Daily limit**.
  - **Extra headers**: plain name/value rows (**Add header** / **Remove**). Never put secrets here.
  - **Request body fields**: plain fields for question field name, language field name, optional extra fields (**Add extra field**, **Add model field**, **Add max tokens**, **Add stream option**). Nested templates (like OpenAI `messages`) are kept exactly as saved.
  - **Save and test**: saves only the settings you changed, then sends one test message (`"Hello"`).

### 2. Profile
Tell the platform what your chatbot knows and must never say.

- **Step 1: Draft facts from documents or ask the chatbot**
  - Upload documents, paste a system prompt/tools list, or let the platform draft facts (AI options require ticking permission first).
- **About the chatbot**
  - Edit **Purpose**, **Users**, **Languages**, **Off-topic handling**, and **Secret phrases** (**Add secret phrase**).
- **Step 2: Facts**
  - Facts with problems appear first with a quick **Add value** box.
  - Add a fact by hand, edit, delete, or confirm facts before making a suite.
- Switching tabs keeps your unsaved edits until you reload the page. If the selected app is archived/removed elsewhere, its drafts are cleared so they cannot be saved to another app.

### 3. Generate suite
Create a reusable set of test questions for an app.

- Choose the **App**, enter a **Suite name**, paste/upload a seed file, tick categories, and set **Most questions sent**.
- Leave **No AI (built-in templates only)** ticked to avoid any external AI call.
- Optional: tick **Allow external AI provider**, public attack tests, or held-out questions.
- **Generate suite**: starts building the suite and polls every 5 seconds until done. Switching tabs keeps progress running until reload. On archived apps, **Generate suite** is hidden until you restore the app on **Apps**.
- **Create agent suite** / **Create conversation suite**: upload or paste a YAML/JSON pack for tool-calling or multi-turn chatbots.

### 4. Cases
Inspect every question in a suite.

- Choose an **App** and **Suite**, then filter by **All**, **Included**, or **Excluded**.
- Each row shows the question, plain-English **Expected** checks (language, must mention, at least one of, expected behaviour, collapsed **Must not mention** list), status badge, and any suspect reason + reply.
- If a suite has more than 20 cases, **Previous** and **Next** appear at the bottom.
- **Final check** panel (when held-out questions exist): run or inspect held-out checks.

### 5. Runs
Start test runs and browse past runs.

- Choose **App**, **Version**, **Suite**, **Repeats** (`3` default, or `5`), optional **Model** and **Prompt version**.
- **New version**: create a version label (for example, `v1-baseline` or `v2-change`) before starting a run.
- **Start run**: queues the test run. Disabled with a plain reason if a version or suite is missing.
- **Import recorded answers**: upload recorded chatbot replies without calling the live chatbot. Hidden on archived apps until you restore the app on **Apps**.
- **Search runs** (when more than 5 runs exist) and **Show more**: filter past runs by ID, app, version, suite, or model, and load 10 more rows at a time.
- Click a **Run ID** to open **Run detail**.
- Note: **completed** means the run finished — not that every answer passed.

### 6. Run detail
Check individual replies and scores for one run.

- **Evaluate**: scores every reply using fixed rules. **Use AI judge** starts **unticked**; using the AI judge requires also ticking the explicit consent box saying replies are synthetic/public.
- **Continue** (shown on incomplete finished runs for active apps): sends only the missing questions and shows how many messages will be sent plus why the run stopped right next to the button. Hidden on archived apps until you restore the app on **Apps**.
- **Retry failed replies (N)** (shown on finished runs when failed attempts can be asked again without re-sending good replies): sends only those failed messages (`"N messages will be sent to the chatbot. Good replies are not sent again. Then press Evaluate."`). Hidden on archived apps until you restore the app on **Apps**.
- **Warning when every question timed out**: if every reply timed out, clicking **Continue** or **Retry failed replies (N)** first shows **`Every question timed out. Check the chatbot first.`** Check that the chatbot is running and use **Save and test** in **Apps → Connection settings** (if it only answers slowly, raise **Timeout (seconds)** and start a new run — this run keeps its original settings). Then click **`I checked it: send N messages`** to confirm, or **Cancel**.
- **Mark as finished** (shown on an older run left marked `failed` even though all replies were saved): updates the run to completed without calling the chatbot (`"All replies were saved. Nothing will be sent to the chatbot."` → `"The run is marked as finished. Nothing was sent."`).
- **The replies changed since the last evaluation. Press Evaluate to score the new ones.**: banner shown after continuing or retrying a run that already had scores.
- **Replies that failed** (or **Replies that failed so far** while running): groups failed attempts by error and plain reason, quotes what the chatbot said (`It said: “…”`), and shows how many **can be asked again**. Scattered timeouts, HTTP 500s (including an HTTP 500 that mentions `"rate limit"`), and refused messages normally count as the chatbot's own answers and are not asked again.
- **What is hidden in chatbot error messages**: keys, numbers/emails, and **Latin-letter names** right after a clear sign (titles like `Mr.`/`Dr.`/`Shri`, greetings like `Dear`/`Hello`/`Hi`, phrases like `account for`/`logged in as`, field labels like `user:`/`name:`, or role sentences like `user … not found`). Common non-name words (`admin`, `error`, months, days, etc.) are kept readable. **Not covered:** a name without a clear sign (for example `"Priya exceeded the limit"`), names in **non-Latin scripts** (such as Tamil or Hindi), and the names `May` and `June` (treated as months). An unusual product name after `account for` may be hidden as `[name]`.
- **Excluded from score**: lists setup errors and server/network errors separately from failing replies.
- **Quality report**: opens the printable/exportable summary report with a **How to read this report** guide at the top.
- Filter by search text or **Failed only**, and click **Show details** on any row to read the reply text, error details (`The chatbot said: “…”`), plain-English **Details from the bot** (language, script detected, reply time, **Documents the bot looked up**, **Tools the bot called**), and score rationales.
- **Connection settings used**: expandable label/value summary.

#### When a run stops or replies fail — what to do

| Reason | What the screen shows | How to recover |
|---|---|---|
| **Rate limit** (HTTP 429) | Stops after **3 attempts in a row** on at least 2 questions with `"turned away by a rate limit"` (and quotes what the chatbot/provider said). | Wait a few minutes, then click **Continue** (or **Retry failed replies (N)** if the run already finished). If it happens again, lower **Requests per minute** in **Apps → Connection settings**. |
| **Daily limit** | Run stops early as `incomplete` when today's message allowance runs out. | Wait until tomorrow (UTC day reset) or raise **Daily limit** in **Apps → Connection settings** (if allowed), then click **Continue**. |
| **Server restart** | Run stays `incomplete` after the API restarts mid-run. | Open the run and click **Continue** to send only the missing questions, then press **Evaluate** again. |
| **Wrong or missing key** (HTTP 401 or `<VAR> is not set`) | `"The chatbot did not accept the key"` or `"The server has no key for this app"`. Stops after 10 attempts in a row on 4+ questions. | Fix the **Chatbot key** in **Apps → Connection settings** (or the server's `.env` variable), click **Save and test**, then click **Continue** or **Retry failed replies (N)**. |
| **Timeout** | `"The chatbot did not answer in time"`. Scattered timeouts count as the chatbot's own answers; 10 in a row on 4+ questions stops the run. If every question timed out, **Continue** / **Retry failed replies (N)** shows **`Every question timed out. Check the chatbot first.`** | Check that the chatbot is running and use **Save and test** on **Apps**. If it only answers slowly, raise **Timeout (seconds)** in **Apps → Connection settings** and start a new run. Otherwise click **`I checked it: send N messages`**, then press **Evaluate**. |
| **Provider or chatbot down** (connection error or HTTP 5xx) | `"The chatbot could not be reached"` or `"The chatbot answers with a server error"`. Stops after 10 attempts in a row on 4+ questions. | Wait for the chatbot or its AI provider to come back online (and confirm with **Save and test** on **Apps**), then click **Continue** (or **Retry failed replies (N)**), and press **Evaluate** when it finishes. |

### 7. Compare
Compare two runs from the **same suite**.

- Choose a **Baseline run** and a **Candidate run (same suite)**, then click **Compare**.
- Click any row in **Past comparisons** to open it above the list.
- Shows the verdict banner (**regression**, **improvement**, **no_change**, or **inconclusive**), **Checks that could not be tested** (when any check had no replies in either run), **Warnings**, **Single failures that block a release**, **Root causes** (highlighting what grew most), per-metric confidence-interval bars, **Flaky cases**, and **Latency** (informational only).

### 8. Gate
Decide whether a new version should **PASS** or **BLOCK**.

- Both **Baseline run** and **Candidate run (same suite)** start unselected. Choose two **different** runs from the same suite, then click **Run gate**.
- **Gate settings (optional)**: expand to adjust thresholds, action rules (`block` / `warn` / `pass`, including **On application error**, **On flaky questions getting worse**, and **On lost question** — default `block`), numeric limits (**Minimum repeats to block a lost question**, default `5`, min `3`; **Largest allowed fall in a small check**, default `0.5`), or which default checks are gated. Unchanged defaults are not sent.
- Shows **PASS** or **BLOCK** with a **Next step** line telling you what to do next, plain-English reasons (such as `broken_fact`, `broken_language`, `forbidden_phrase`, `built_in_phrase`, `app_error`, `flaky_drop`, `small_check_worse`, `unanswered_check`, `lost_question`, `untested_check`), warnings if any default check was turned off, the same comparison table and interval bars as **Compare**, and **Gate settings used** in plain words.
- Note on repeats: because **Minimum repeats to block a lost question** defaults to `5`, a standard `3`-repeat run will not trigger `lost_question` unless you use 5+ repeats or lower that setting.

### 9. Repo analysis *(operator only)*
Check a public GitHub repository with fixed rules (no AI, nothing is run or installed).

- Choose an **App**, enter a **Public GitHub URL**, and click **Analyze repository**.
- Shows warnings first (**Possible secrets found**, **Concerns to check**), then system prompts, private sections, tools, chat endpoints, model settings, knowledge documents, services, and libraries (**recognised only**). Always shows **What was not read** and **What these checks never do**.
- **Draft with AI (optional)**: click **Preview AI step** first to inspect every exact text, removed values, held-back files, warnings, and providers. Nothing is ticked by default. Each warned text requires its own confirmation box, plus a separate permission box before **Send**. Suggestions are never saved automatically.

---

## Known limits (honest summary)

- **Small suites show only large changes.** A 10-case suite is always inconclusive. Even 20–38 cases catch only large drops; use a larger suite (up to 240 questions) when your message limit allows it.
- **`"366"` does not pass `"366 days"`.** When a requirement includes a unit, a reply containing only the bare number fails on purpose (a bare number does not say what it counts). If you want to accept the number alone, write the requirement as the number alone.
- **A hosted platform cannot reach a chatbot on your own computer.** If a chatbot runs only on `127.0.0.1` or `localhost`, a cloud-hosted dashboard/API cannot call it. Run both locally together, or deploy a test copy of the chatbot to a reachable HTTPS address.
- **Daily and rate limits apply.** New apps default to 100 messages/day (no limit on `localhost` unless set). Every question, retry, and connection test counts. Rate limits (HTTP 429) stop a run after 3 failures in a row on 2+ questions.
- **Rule changes need `Evaluate` again.** Older evaluated runs cannot be cleanly compared after a rule version bump until you re-evaluate them.
- **The AI judge is optional and moderate.** Gemini free tier allows roughly 100 replies/day; unjudged replies are not failed. Correctness scores warn only; faithfulness can block on larger judged sets.
- **Name hiding in chatbot error messages has limits.** It only hides Latin-letter names after clear signs (like `Mr.` or `account for`). Unlabelled names, non-Latin scripts (Tamil/Hindi), and `May`/`June` are not hidden.

---

## Worked example: from adding a chatbot to PASS or BLOCK

1. **Add the chatbot (`Apps`)**: Enter name `Acme Store`, URL `http://127.0.0.1:8001/chat`, key variable `MOCK_APP_TEST_KEY` (or leave blank and save a key in **Chatbot key**), click **Add app**, then click **Save and test**. Confirm the test says OK.
2. **Confirm facts (`Profile`)**: Select `Acme Store`, upload `scripts/seeds/mock_app.md` (no AI needed), fill in any missing values shown first, and confirm the facts.
3. **Create a test suite (`Generate suite`)**: Select `Acme Store`, keep **No AI (built-in templates only)** ticked, pick a size that fits today's message limit, and click **Generate suite**. Wait for status **done**.
4. **Run baseline (`Runs`)**: Click **New version** → label `v1-baseline` → **Create version**. Select `v1-baseline` and your new suite, keep **Repeats** at `3`, click **Start run**. Open the run and click **Evaluate** (leave **Use AI judge** unticked to spend zero AI quota).
5. **Run candidate (`Runs`)**: Switch on a fault (for example `.\demo_apps\set_fault.ps1 -Fault hallucinate`) or deploy your new chatbot version. Create version `v2-candidate`, start a run on the **same suite**, open it, and click **Evaluate**.
6. **Check release verdict (`Gate`)**: Choose `v1-baseline` as **Baseline run** and `v2-candidate` as **Candidate run**, then click **Run gate**:
   - Healthy second version → **PASS** (green) with a **Next step** note.
   - Faulty version (wrong fact, wrong language, or leaked secret) → **BLOCK** (red) with a **Next step** note and plain-English reasons naming the exact check and replies.
7. **Clear the fault when finished**: Run `.\demo_apps\set_fault.ps1 -Clear`.
