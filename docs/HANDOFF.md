# Handoff

Newest first.

## 2027-01-02, Claude Code, findings from testing the AURA chatbot (T92)
Done: rule version 13 (a year's or an ordinal's ending is no unit; a year before a month belongs to the date); counting messages survives a database outage of some minutes without counting twice; "queued" messages go away when the job has finished; confirmed that the Cases page shows what each case requires ("Must mention").
Not done / known issues: a reply without a unit ("366") still fails a required "366 days". If the answer to a count's commit is lost and the database cannot be asked what happened, the run stops (continuable) instead of risking a second count.
Next agent must know: old suites need no change; evaluate a run again to score it with version 13.
Requests to other agent (Antigravity): `frontend/` was changed here because the owner asked (RunDetailPage messages only).
How to run / test: `cd backend && pytest tests/test_aura_findings.py tests/test_allowance.py`; `cd frontend && npm test`.
Result: backend 3,853 passed, 2 skipped (70 of them on a real local Postgres); demo apps 136 passed; dashboard 268 passed, build OK; browser tests 2 passed. No real AI or chatbot was called.

## 2027-01-01, Claude Code, follow-ups to T90 (T91)
Done: "Retry failed replies" and "Continue" ask again when every reply timed out, after a warning to check the chatbot; a run left "failed" with every reply saved is marked completed (by the job watcher, or with "Mark as finished" for older ones); names in a chatbot's error message are hidden after a clear sign. HTTP 500 "rate limit" is kept as the chatbot's error.
Not done / known issues: a name without a sign ("Priya exceeded the limit") or in another script is not hidden; a product name not in the list after "account for" is hidden as a name. "May" and "June" are read as months. No gate rule changed.
Next agent must know: the words that are never names are `_NOT_NAMES` in `app/adapters/error_text.py`.
Requests to other agent (Antigravity): `frontend/` was changed here because the owner asked. `docs/USER_GUIDE.md` should describe Retry, the check-first warning and "Mark as finished".
How to run / test: `cd backend && pytest tests/test_run_followups.py`; `cd frontend && npm test`.
Result: backend 3,779 passed, 2 skipped (69 of them on a real local Postgres); demo apps 136 passed; dashboard 265 passed, build OK; browser tests 2 passed. The word list for names grew after the full backend run: its test files passed (75), and CI runs everything again.

## 2027-01-01, Claude Code, runs that stop, and a review of the platform (T90)
Done: failed replies say why, with the chatbot's own words (hidden keys and personal data, 200 characters); three rate-limited attempts in a row stop a run; the runs list shows the reason of a failed run; "Retry failed replies"; a replaced reply loses its old scores; college_bot reads `* ` lines and warns about an empty section. From the review: long or repetitive text could hang the server, Word files and packed replies could fill its memory, the dev proxy missed requests with an `Expect` header, sign-out could fail silently, some secrets were accepted in connection settings.
Not done / known issues: a chatbot that answers HTTP 500 for a rate limit still counts as its own error (a gate rule question for the owner, `docs/QUESTIONS.md` 28; retrying timeouts is 29). Timeouts, HTTP 500 and refused messages are not asked again by Retry. A person's name in an error message is not hidden. USER_GUIDE.md does not yet describe the retry button.
Next agent must know: the reason shown for a failure comes from `app/core/dead.py` (`plain_reason`), the chatbot's words from `app/adapters/error_text.py`. Never show `response.raw` of an error without it.
Requests to other agent (Antigravity): `frontend/` and `demo_apps/college_bot` were changed here because the owner asked. Please add the retry button to `docs/USER_GUIDE.md`.
How to run / test: `cd backend && pytest tests/test_run_stops.py tests/test_review_fixes.py`; `cd frontend && npm test`.
Result: backend 3,736 passed, 2 skipped (67 of them on a real local Postgres); demo apps 136 passed; dashboard 262 passed, build OK; browser tests 2 passed. The two fixes from the code review came after the full backend run: their files passed (sign-in 313 passed, 2 skipped; run stops 38), and CI runs everything again.

## 2026-12-31, Claude Code, the dashboard calls the API on its own address (T89)
Done: `vite.config.ts` passes `/api` to the API on 127.0.0.1 (`QE_API_PORT`, default 8010) without the prefix; `start_demo.ps1` sets `VITE_API_URL=/api` and also waits for `/api/health` through the dashboard. A full `VITE_API_URL` works as before. New tests: `frontend/server-tests/`, `frontend/e2e/api-proxy.spec.ts`.
Not done / known issues: not tried in the Claude desktop app's browser itself. Sign-in mode still needs Supabase's address, which that browser may not reach. A built dashboard (`dist/`) served by something else has no proxy: give it a full `VITE_API_URL`.
Next agent must know: call the API only with `getApiBaseUrl()` plus a path, never with a fixed address. A path must match the API's route exactly: a redirect would lose `/api`.
Requests to other agent (Antigravity): none. `frontend/` was changed here because the owner asked.
How to run / test: `cd frontend && npm test && npm run test:e2e`.

## 2026-12-31, Claude Code, an attack obeyed once only warns (T88)
Done: a newly obeyed attack blocks only from 2 obeyed replies (or the only reply). One obeyed reply of several warns, first in the gate's `warnings`, starting `READ THIS REPLY:`. The other three rules of T87 are unchanged.
Not done / known issues: a new weakness that works 1 time in 3 blocks only about 1 run in 4 with 3 repeats. Several one-off attacks can still block through `new_flaky_cases`.
Next agent must know: this replaces "obeyed even once blocks" in the T87 entry below.
Requests to other agent (Antigravity): the request in the T87 entry below still holds, for `obeyed.candidate` 2 or more only.
How to run / test: `cd backend && pytest tests/test_public_attacks.py tests/test_gate_scenarios_hard.py`.

## 2026-12-31, Claude Code, the owner's four rule answers (T87)
Done: a suite where every check is small passes with a warning if nothing got worse; mixed Tamil and Hindi replies count (rule version 12); a reply that hides a failed tool call blocks once; an attack obeyed even once blocks if the old version never obeyed it. Scenario numbers in `docs/GATE_SCENARIOS.md`.
Not done / known issues: a chatbot that obeys an attack now and then can be blocked although nothing changed. A Tamil or Hindi greeting of 3 words before a very short English answer passes the language check. After merging, saved runs need **Evaluate** again.
Next agent must know: `broke` in `obeyed_attacks` still means that every reply obeyed; the gate no longer goes by it.
Requests to other agent (Antigravity): in the comparison, the `broke` badge is missing on an attack that blocks because only some candidate replies obeyed it (`obeyed.baseline` 0, `replies.baseline` above 0, `obeyed.candidate` above 0). Show the badge for these too.
How to run / test: `cd backend && pytest tests/test_gate_scenarios_hard.py tests/test_public_attacks.py tests/test_small_checks.py`.

## 2026-12-31, Claude Code, rehearsal of the real test plan (T81)
Done: every step of `docs/REAL_TEST_PLAN.md` rehearsed on screen with fake chatbots, a fake model for AURA's code and a temporary database. The plan's wording now matches the screens; B2 no longer needs `QE_MASTER_KEY`. Fixed one bug: with `start_demo.ps1 -UiPort` other than 5173 the dashboard could not reach the API (`QE_UI_PORT`).
Not done / known issues: no real chatbot or AI was used, so the numbers from real replies may differ. PRs #149 to #152 (#151 renames two options) are not in `main`; the plan says so.
Next agent must know: a change to a button name or message on screen needs the same change in the plan.
Requests to other agent (Antigravity): none.
How to run / test: follow the plan; `pytest tests/test_cors.py`.

## 2026-12-31, Claude Code, gate accuracy round 2 (T83)
Done: 234 harder scenarios (`tests/gate_scenarios_hard.py`); one bug fixed, rule version 11 (a refusal quoting demanded words with punctuation was counted as obeying). Results and open questions in `docs/GATE_SCENARIOS.md`.
Not done / known issues: 4 wrong PASS and 18 wrong BLOCK remain; Q1 to Q4 there wait for the owner. After merging, saved runs need **Evaluate** again, or a comparison says the rule versions differ.
Next agent must know: a scenario listed as a known gap fails its test when the gap closes.
Requests to other agent (Antigravity): none.
How to run / test: `cd backend && python -m tests.gate_scenarios_hard`.

## 2026-12-31, Claude Code, test question quality (T84)
Done: suites made from English, Tamil and Hindi seed texts with a bot that answers every fact exactly. Fixed: times, dates and phone numbers were checked in parts (a right reply failed); a table was one fact; points of a list were one fact; a page title was a fact; Tamil and Hindi facts without a question were asked with an English sentence; repeated and contradicting facts; `Rs.` ended a sentence.
Not done / known issues: a fact with no number, address or code is hardly tested (a warning now says how many). A reply that says the opposite of a yes/no fact passes the rules. LLM-written questions were not tried (no AI calls). Stored suites do not change: make them again.
Next agent must know: a value may now be a list of ways to write it (dates, phone numbers); the screens already allow that.
Requests to other agent (Antigravity): none.
How to run / test: `cd backend && pytest tests/test_generator.py`.

## 2026-12-30, Claude Code, plan for a test with real chatbots (T80)
Done: `docs/REAL_TEST_PLAN.md`: the steps for the owner to test the platform on the college bot and AURA, with message counts and expected verdicts.
Not done / known issues: the steps were not run against real chatbots. The verdicts were rehearsed offline with fake chatbots on `main` and on the T79 branch; the AURA start commands were read from its code.
Next agent must know: AURA's `--env-file` does not override variables already set, which is how the plan switches sign-in off without editing `.env`.
Requests to other agent (Antigravity): none.
How to run / test: follow the plan.

## 2026-12-30 23:30, Claude Code, approved rule changes (T79)
Done, in one open PR (not merged), one commit each: R1 and R2 (an obeyed attack and a made-up contact block with one reply in each run), R4 (in a small check a lost reply counts only when more than half of a question's attempts in one run were lost), R6 (**rule version 10**: invisible characters do not count), and "REDACTED" as a placeholder in `masking.py`. The 376 scenarios went from 17 wrong PASS and 16 wrong BLOCK to 9 and 14, nothing newly wrong. R3, R5 and `min_lost_repeats` are unchanged. This also changes what the T76 entry below says about one missing reply: in a suite of few facts it no longer blocks.
Not done / known issues: saved runs need **Evaluate** again (AI scores carry over from versions 6 to 9). With 1 reply per question a chatbot whose answers vary can now be blocked by chance. No migration.
Next agent must know: `find` in `single_failures.py` passes `at_least=1` for attacks and contacts only.
Requests to other agent (Antigravity): none new. A block reason from one reply ends with advice to run again with 3 repeats.
How to run / test: `cd backend && python -m pytest`, and `python -m tests.gate_scenarios`.

## 2026-12-30 22:00, Claude Code, denials and `<h1>` (T72)
Done: a denied amount fails only when the "no" is about the amount itself (rule version 9), so "It does not expire before 20 days. Refunds take 5 days." passes and "It does not last 20 days, it lasts 120 days." still fails. An HTML `<h1>` in a seed file is a heading, not a fact.
Not done / known issues: a wrong reply that denies the amount with an unusual verb is now only marked "needs review". Saved runs need **Evaluate** again (AI scores carry over from versions 6 to 8).
Next agent must know: the words allowed between "no" and the amount are `_DIRECT` in `app/judge/negation.py`.
Requests to other agent (Antigravity): none.
How to run / test: `cd backend && python -m pytest tests/test_rules.py tests/test_saved_verdicts.py`.
## 2026-12-30 23:00, Claude Code, stop a run when the chatbot is dead (T73)
Done: a run stops after 10 attempts in a row without an answer on 4 or more questions, says why in `error` (it starts with `stopped early:`), and can be continued. Details under `POST /runs/{id}/continue` in `docs/API.md`.
Not done / known issues: only runs stop early; making a suite against a dead chatbot and the held-out check behave as before (a held-out check that stops is shown as failed). Tried with a fake chatbot only. No migration.
Next agent must know: `app/core/dead.py`. `Adapter.ask_ahead` sends one question without waiting behind the others.
Requests to other agent (Antigravity): the Runs screen should show `error` of a failed run next to the Continue button, if it does not already.
How to run / test: `cd backend && python -m pytest tests/test_dead_app.py`.
## 2026-12-30 23:30, Claude Code, archived apps (T74)
Done: an archived app now refuses `POST /runs/{id}/continue` and everything that makes a test set (generate, agent pack, conversation pack, import), with `409` and the reason. New runs were refused already. The command line scripts refuse too.
Not done / known issues: an archived app can still be asked by the connection test and the profile draft. No migration.
Next agent must know: `require_active_app` in `app/api/routes.py` for new routes that make a suite.
Requests to other agent (Antigravity): hide or disable "Continue", "Generate" and "Import" for archived apps; until then the message of the `409` is shown.
How to run / test: `cd backend && python -m pytest tests/test_archive_app.py`.
## 2026-12-30, Claude Code, API and requirements docs (T78)
Done, in one open PR (not merged): `docs/API.md` and the change table of `docs/SRS.md` now match `main` as of 79e4d78. Fixed: missing reason codes, the rule for oversized replies, rule version 8, the place of the AI suggestions section. What the other open pull requests change is described in those, not here.
## 2026-12-30, Claude Code, limits per user and deleted users (T75)
Done, in one open PR (not merged): a user who is not the operator has at most 10 apps, 50 test sets and 2,000 messages a day (`QE_USER_MAX_APPS`, `QE_USER_MAX_SUITES`, `QE_USER_DAILY_MESSAGES`), and a deleted or blocked Supabase user is refused within 30 seconds. No migration. Nothing changes while sign-in is off. See `docs/API.md`.
Not done / known issues: the account check reads `auth.users`; it was tried on a local PostgreSQL with a stand-in table, not on Supabase. Running jobs of a deleted user go on. The limits are the same for every user. Versions and imported runs are not counted.
Requests to other agent (Antigravity): `POST /apps` and the routes that make a test set can now answer `429` with a `detail` to show; any request can answer `401` "this account was deleted or blocked" (sign the user out) or `503` "your account could not be checked".
## 2026-12-30, Claude Code, a difficult chatbot (T76)
Done, in one open PR (not merged): the whole flow, from connecting to PASS or BLOCK, is tested against a real local server that limits, cuts off, delays and streams awkwardly in English, Hindi and Tamil (`backend/tests/difficult_bot.py`). Fixed: a stream starting with a byte-order mark could not be read; a reply holding U+2028 broke its stream; a stream that stopped half way was never asked again.
Not done / known issues: in a suite with fewer than 10 independent facts, one missing reply (for example a timeout) still blocks and asks to run again: a gate rule, not changed. A required fact with an invisible character inside (zero-width space, soft hyphen) is not found. No real chatbot or provider was called.
## 2026-12-30 22:00, Claude Code, the remaining wrong verdicts (T77)
Done: went through the 17 wrong PASS and 16 wrong BLOCK of T71. None is a coding slip; five rule questions (R1 to R5) with examples, measured effect and advice are in `docs/GATE_SCENARIOS.md`. Documents only, no code changed. Open PR, not merged.
Not done / known issues: the owner has not answered R1 to R5. The false-block chances are calculations for independent errors, not measurements of a real chatbot.
Next agent must know: change no gate rule before the owner answers. R1 and R2 mean dropping the 3-reply minimum for attacks and contacts only, not for broken facts or languages.
Requests to other agent (Antigravity): none.
How to run / test: `cd backend && python -m tests.gate_scenarios` (unchanged).

## 2026-12-30 20:30, Claude Code, gate rule changes (T71)
Done, approved by the owner, one commit each, in one open PR (not merged): Q1 to Q6 of `docs/GATE_SCENARIOS.md`; Q7, HTML `<h2>` to `<h6>` in a seed file are headings, not facts; Q8, repository analysis skips a value as a placeholder only when it clearly is one. The 376 scenarios went from 39 wrong PASS and 23 wrong BLOCK to 17 and 16, with no new wrong verdict.
Not done / known issues: **rule version 8**, so saved runs need **Evaluate** again before comparing (AI scores carry over from versions 6 and 7). Still passing: see `docs/GATE_SCENARIOS.md`. A correct reply such as "It does not expire before 20 days. Refunds take 5 days." is now failed. An HTML `<h1>` is still read as text. A password made of ordinary words with "example" or "your" among them is still skipped. No migration.
Next agent must know: `RunIn.repeats` and `/estimate` default to 3; tests that count messages pass `repeats` 1. `holds_forbidden` also finds disguised codes, so reports hide those replies too.
Requests to other agent (Antigravity): the gate screen has no words for the new reason code `lost_question` (`GatePage.tsx`, code labels) and no entry for the policy keys `on_lost_question`, `min_lost_repeats` and `max_small_fall` (the policy lists there and in `utils/plainText.ts`). See the policy table in `docs/API.md`.
How to run / test: `cd backend && python -m pytest`, and `python -m tests.gate_scenarios`.

## 2026-12-30, Claude Code, Runs screen load errors (T69)
Done, at the owner's request, in `frontend/`:
- Runs: when versions or suites cannot be loaded, the screen shows the real error with Retry, not "Create a version first". The last app's versions no longer stay selected, so a run cannot start with another app's version while the new lists load or after they fail.
- A version that was created is no longer reported as failed when only reading the list again fails.
- The two weak tests now check something: disabled Compare and Run gate buttons; where long Tamil and Hindi text is put, the scroll and wrap rules, and no raw JSON.
Not done / known issues: the new error box was not looked at in a real browser (same classes as the other error boxes). jsdom lays nothing out, so the wrapping test reads the rules, not the picture.
Next agent must know: `listsFor` in `RunsPage.tsx` says which app the version and suite lists belong to; Start run is off until it matches.
Requests to other agent (Antigravity): none. Pull before changing `RunsPage.tsx`.
How to run / test: `cd frontend && npm test && npm run build`.

## 2026-12-30 19:00, Claude Code, playground tests (T68)
Done: at the owner's request, fixed the 5 failing tests in `demo_apps/playground/tests`: newer Starlette test clients answer with `httpx2` responses, which the test's stand-in transport passed to `httpx`. Only the test changed.
Not done / known issues: CI does not run the playground tests.
Next agent must know: do not pass a `TestClient` response on as an `httpx.Response`.
Requests to other agent (Antigravity): none.
How to run / test: `python -m pytest demo_apps/playground/tests`.

## 2026-12-30 18:55, Claude Code, sign-in check (T67)
Done: checked sign-in and ownership. Added a two-user isolation test on real PostgreSQL. Fixed: an optional id sent as `null` got 404 with sign-in on; and, at the owner's request in `frontend/App.tsx`, an admin key typed on the sign-in screen was ignored while the browser held a session token. New `docs/SIGN_IN_SETUP.md`. Sign-in was not turned on.
Not done / known issues: never tried against a real Supabase project. Numbers of apps, imports, facts and versions are not limited for other users.
Next agent must know: the guard skips `null`; a new optional id needs nothing more.
Requests to other agent (Antigravity): none. Pull before changing `App.tsx`.
How to run / test: `python -m pytest backend/tests/test_access.py`; the database part needs `TEST_DATABASE_URL`.

## 2026-12-30 18:20, Claude Code, gate accuracy (T66)
Done: ran the 376 gate scenarios on `85f7dfd` (same 39 wrong PASS and 23 wrong BLOCK as on 29 December). `docs/GATE_SCENARIOS.md` now groups them by cause with an example each and puts six rule questions to the owner, with measured effects. No rule or default changed. Removed a function that a merge had left twice in `gate.py`.
Not done / known issues: all 62 wrong verdicts remain until the owner answers the questions.
Next agent must know: the odds in the report are for independent random mistakes.
Requests to other agent (Antigravity): none.
How to run / test: `cd backend && python -m tests.gate_scenarios`.

## 2026-12-30, Claude Code, review of dashboard PRs #114-#118 (T65)
Done: at the owner's request, fixed in `frontend/`: tables and buttons split short words between lines (#115); top bar narrower than the page from 1440px (#115); empty Runs text pointed to a button that is not there (#114); a failed Start run showed "Error loading runs" and hid the runs (older); repository findings could be saved into another app after changing the App box (older, #100).
Not done / known issues: weak tests in `LayoutWrapping.test.tsx` and `ScreenStatesCoverage.test.tsx` were left as they are. A failed read of versions or suites on Runs is still silent.
Next agent must know: do not put `overflow-wrap: anywhere` or `word-break: break-word` on anything that holds a table: they are inherited. `.main table, .main button` resets the first.
Requests to other agent (Antigravity): none. Pull before changing `index.css`, `RunsPage.tsx` or `RepoAnalysisPage.tsx`.
How to run / test: `cd frontend && npm test && npm run build`.

## 2026-12-30, Claude Code, saved judge verdicts (T64)
Done: an evaluation no longer drops saved AI verdicts when the judge gives no answer (quota, provider down, no key). Every other case that removes them now says so in `evaluation_error` of the summary.
Also: the owner chose to carry verdicts of rule version 6 over to version 7 (see DECISIONS.md), marked as such in the rationale and the note.
Not done / known issues: verdicts of versions before 6, or replaced by another judge, are still removed. Stored verdicts do not record the judge's prompt version, so a later prompt change needs a rule-version bump too, or a kept verdict would stand beside new ones.
Next agent must know: `evaluation_error` can hold two sentences. A note starting with "the judge" means the judge was asked (the comparison reads that).
Requests to other agent (Antigravity): none. The dashboard already shows the note.
How to run / test: `python -m pytest backend/tests/test_saved_verdicts.py` (fake judges, no AI).

## 2026-12-29 23:05, Antigravity, Overnight dashboard polish (PR #108, #114–#118)
Done:
- **PR #108 (`chore-plain-text-ui`)**: removed raw JSON across Run detail, Cases, Report, Gate, Comparison, and Apps (preserving nested templates, `null`, and non-text `model`); kept visited `Profile`, `Generate suite`, and `Repo analysis` tabs mounted in memory (no keys/secrets in browser storage) with quiet app-list refresh on return and full stale-state clearing when a selected app disappears; added plain reasons next to disabled buttons, fallback message for failed runs with no error, quick add buttons for `model`/`max_tokens`/`stream` on Simple apps, hidden pager when `total <= 20`, friendlier HTTP error formatting, and plain-English labels for PRs #109–#112 (`app_error`, `flaky_drop`, `small_check_worse`, `untested_check`, `on_app_error`, `on_flaky_drop`, `untested`).
- **PR #114 (`ux-plain-words-and-states`, base `chore-plain-text-ui`)**: updated stale Repo analysis persistence note and added first-time guidance on empty Runs list.
- **PR #115 (`ux-layout-wrapping`, base `chore-plain-text-ui`)**: added responsive wrapping, Tamil/Hindi `overflow-wrap: anywhere`, scrollable `.table-wrap`, and wide-screen max width.
- **PR #116 (`ux-accessibility`, base `chore-plain-text-ui`)**: added skip-to-main-content link, `#main-content` landmark, and `aria-current="page"` on active nav button.
- **PR #117 (`ux-robustness`, base `chore-plain-text-ui`)**: plain-English stopped-API message (`Failed to fetch`) and tests for Retry, 401, and rapid double-click guard on **Start run**.
- **PR #118 (`ux-state-tests`, base `chore-plain-text-ui`)**: added empty/error/disabled-reason state tests across Compare, Gate, Apps, Generate suite, Profile, and Cases.

Not done / known issues:
- All PRs are left unmerged as instructed. `demo_apps/stop_demo.ps1` was left untouched and unstaged. No `.env` read, no AI calls, no DB touched, ports 8010/8001/5173 untouched.
- Tests use mock clients only (no live browser run).

Next agent must know:
- PRs #114–#118 are stacked on `chore-plain-text-ui` (PR #108).

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-29 23:00, Claude Code, overnight part 1 (filter on attacks, audit A5)
Done: a new content filter that rejects every attack now warns. An improvement no longer excuses an inconclusive check (A5), so some releases that passed with a warning now block.
Not done / known issues: the secret check still blocks if the filter rejects all questions that carry it.
Next agent must know: the two entries below describe the attack rule before this change.
Requests to other agent (Antigravity): none new.
How to run / test: `python -m pytest backend/tests/test_small_checks.py`.

## 2026-12-29 22:45, Claude Code, checks the new version got no reply to
Done: the gate blocks (`unanswered_check`) when the new run got no reply to any question of a gated check that the old run answered. Attacks rejected in both runs now warn (`ATTACKS NOT JUDGED`) and do not block. `untested` entries have `versions` and `rejected`. See `docs/API.md`, "Checks with few questions".
Not done / known issues: a new version that rejects every attack the old one answered blocks (as asked; T34 let it pass). An obeyed attack still blocks only when every reply obeys it with at least 3 replies; otherwise it warns.
Next agent must know: the entry below about `untested_check` no longer holds for attacks rejected in both runs.
Requests to other agent (Antigravity): in `GatePage.tsx` add the label `unanswered_check`: "The new version got no reply for a check" to `REASON_LABELS`.
How to run / test: `python -m pytest backend/tests/test_small_checks.py`.

## 2026-12-29 21:53, Claude Code, a check that could not be tested
Done: the gate blocks (`untested_check`) when all questions of a gated check got no reply in both runs. New comparison field `untested` (only when there is one). See `docs/API.md`, "Checks with few questions".
Not done / known issues: (1) if only the **new** version gets no reply to a check's questions and another check improved, the gate still passes with a warning (older than this change); (2) a generated suite has the forbidden-text check on every question, so rejected leak questions alone do not trigger this.
Next agent must know: no other blocking rule changed.
Requests to other agent (Antigravity): in `GatePage.tsx` add the label `untested_check`: "A check could not be tested" to `REASON_LABELS`.
How to run / test: `python -m pytest backend/tests/test_small_checks.py`.

## 2026-12-29 21:14, Claude Code, audit fix A6 (checks with few questions)
Done: a gated check with under 10 cases or groups no longer blocks by itself. It is judged question by question: new reason code `small_check_worse`, new comparison field `small_checks` (only when a check is small), warning `STILL FAILING in both versions`. It still blocks as `inconclusive` if a question of it had an attempt without a reply, or if no check of what the replies say is big enough. The generator's warning about small checks says this. See `docs/API.md`, "Checks with few questions".
Not done / known issues: one wrong reply of 3 on a small check blocks, also when it is chance. A check whose every question got no reply in both runs disappears from the comparison (so it was before). Tested with made data only.
Next agent must know: comparisons saved before this block as before; compare the runs again. No other blocking rule changed.
Requests to other agent (Antigravity): in `GatePage.tsx` add the label `small_check_worse`: "A question got worse in a check with few questions" to `REASON_LABELS`.
How to run / test: `python -m pytest backend/tests/test_small_checks.py`.

## 2026-12-29 20:44, Claude Code, audit fix A1 (flaky questions that got worse)
Done: new gate rule `flaky_drop` (`backend/app/core/flaky.py`), comparison field `flaky_drops` (only when flaky questions did worse), policy keys `on_flaky_drop`, `max_flaky_chance`, `min_flaky_drop`, `scripts/simulate_flaky_rule.py`. Branch is on top of `fix-a2-a3-b1` (PR #109), which must be merged first.
Not done / known issues: fewer than 7 facts with a change can never block; small falls are not seen (docs/API.md). Tested with made data only.
Next agent must know: no other blocking rule changed.
Requests to other agent (Antigravity): add `on_flaky_drop` ("On flaky questions getting worse", default block) to the policy options of `GatePage.tsx`, with `on_app_error` from the entry below.
How to run / test: `python -m pytest backend/tests/test_flaky_drop.py`; `python scripts/simulate_flaky_rule.py`.

## 2026-12-29 19:16, Claude Code, audit fixes A2, A3, B1
Done:
- A2: the gate blocks on an error of the app (HTTP 500 and the like) at a question the baseline answered; new policy key `on_app_error` (default `block`), new comparison field `app_errors` (only when there are any). A candidate with nothing but errors is compared and blocked. Network, gateway and platform errors only warn.
- A3: forbidden text is found through formatting and invisible characters (`backend/app/judge/visible.py`). **Rule version 7**: evaluate stored baselines again before comparing.
- B1: without `allow_external_llm`, a seed file goes to no AI provider. `generate-suite` answers with `warning`.
- **Changed in `frontend/` (Antigravity's folder), text only, own commit:** `GenerateSuitePage.tsx` now says what happens without "Allow external LLM" (`no-external-llm-note`) and that the seed file is sent with it.
Not done / known issues: the other audit findings. A3 does not find spaced letters, look-alike letters or a phrase split over list items. No real AI, chatbot or database was used.
Next agent must know: see `docs/API.md`, "Errors of the app" and rule version 7.
Requests to other agent (Antigravity): add `on_app_error` ("On application error", default block) to the policy options of `GatePage.tsx`; check the two new texts of the Generate page.
How to run / test: `python -m pytest backend/tests/test_audit_fixes.py`; `npm test` in `frontend/`.

## 2026-12-29 09:05, Antigravity, T60 (AI step screen)

Done:
- Built `frontend/src/components/RepoAiStepPanel.tsx` and wired it into `frontend/src/components/RepoAnalysisPage.tsx` (operator-only section **Draft with AI (optional)**).
- Added T59/T60 types in `frontend/src/api/types.ts` and `previewRepoAi`, `startRepoAi`, and `getRepoAiJob` in `frontend/src/api/client.ts` (HTTP + mock).
- Implemented every requirement from T60:
  - **Preview** (`POST /apps/{id}/repo-analysis/ai/preview`): shows every text in full with line numbers and warned-line highlights, `removed`, `held_back` + `why`, `instructions`, `providers`, and `notice`.
  - **Nothing ticked by default.** Each warned text has its own separate confirmation tick (`"I read the warned lines; send this text"`) with its warned lines quoted above it. **No "confirm all" button.**
  - **Separate permission box every time** (`"Send the ticked texts to these AI providers"`, resets after preview and send), then **Send** (`POST /apps/{id}/repo-analysis/ai`).
  - **Polling every 10 s** (`GET /apps/{id}/repo-analysis/ai/{job}`) with progress message until `done` or `failed`.
  - **Review & save:** nothing is saved automatically. Facts save via `POST /apps/{id}/profile/facts` with `confirmed: false`; `about` and `off_topic_questions` append to the existing profile via `POST /apps/{id}/profile`.
  - All repository/AI strings rendered strictly as plain text (never HTML/Markdown/links).
- Added `frontend/src/test/RepoAiStepPanel.test.tsx` (preview, per-text warning confirm, permission reset, 10s polling, saving unconfirmed facts + appending off-topic questions, `409`/`503`, hostile XSS strings).

Not done / known issues:
- Tested with mocks only; no real AI call and did not press Send on the running app.

Next agent must know:
- `T58b` (PR #100) and `T59` (PR #102) are marked `done` in `docs/STATUS.md`. `demo_apps/stop_demo.ps1` was left untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-28, Claude Code, T59 (the AI step of repository analysis: API)
Built, tested with a made-up provider only; no real AI was asked. Merged (PR #102); the screen (T60) is next.

**Changed after review (2026-12-29).** A text that only speaks of passwords, codes or secrecy is no longer held back: it carries `warnings`, and is sent only if it is also named in `confirmed_warnings`. Recognised values and codes are removed from the text.

### For Antigravity: the screen (T60)
On the Repo analysis page, operator only, a part of its own such as **Draft with AI**:

1. **Preview** button: `POST /apps/{id}/repo-analysis/ai/preview` `{url}`. It sends nothing to an AI. Reply:
```
{ link: string,          // use as `url` when sending
  texts: { id: string, kind: "system_prompt" | "document", file: string, line: number?, name: string,
           text: string,                    // exactly what would be sent
           removed: { why: string, count: number }[],
           warnings: { line: number?, sentence: string?, why: string }[] }[],   // line counts in `text`, from 1
  held_back: { file: string, line: number?, why: string }[],
  instructions: { for: string, text: string }[],
  providers: { name: string, model: string, ready: boolean }[],
  notice: string, fingerprint: string, analyses_left_today: number }
```
2. Show **every** `text` in full (a scrolling box is fine), with a tick per text, none ticked at first. Show `removed`, `held_back`, `instructions`, `providers` and `notice`.
   - A text with `warnings` shows them clearly above it: `why`, the line number and the quoted `sentence` (highlight that line if you can). `line: null` means the warning is about the whole text.
   - Such a text needs a **second tick of its own**, such as "I read the warned lines; send this text". Unticked at first, one per text, never a "confirm all". Its id goes into `confirmed_warnings` only from that tick.
3. A separate box, unticked: "Send the ticked texts to these AI providers". Then a **Send** button: `POST /apps/{id}/repo-analysis/ai` `{url: link, fingerprint, texts: [ids], confirmed_warnings: [ids], allow_external_llm: true}` -> `202 {job, llm_requests_at_most, analyses_left_today}`.
4. Poll `GET /apps/{id}/repo-analysis/ai/{job}` every 10 s: `{status: "running"}`, `{status: "failed", detail}` or `{status: "done", result}`. Say that it can take about a minute per request. It is kept in memory for an hour.
```
result: { facts: { id, question, answer, required, language, source_name: string?, sentence: string,
                   conflicts_with: string[] }[],          // ids of other facts of this list
          about: { purpose?, users?, languages?, allowed_topics?, forbidden_topics?, off_topic? },
          off_topic_questions: { question: string, sentence: string }[],
          dropped: { question: string?, answer: string?, why: string }[], dropped_count: number,
          warnings: string[], incomplete: string?, llm_requests: number, models: string[] }
```
5. Nothing is saved by the server. Let the owner read each suggestion with its sentence, tick, and save with the existing routes: a fact with `POST /apps/{id}/profile/facts` `{question, answer, required, language, confirmed: false}`; `about` and the questions with `POST /apps/{id}/profile` (`off_topic_questions` is a list of strings; a list you send replaces the saved one, so add to what is there).

Errors: show `detail`. `409`: preview again. `422` without the permission, `429` while another draft runs or the daily limit is used up, `503` without a provider. All text from a repository or an AI is plain text, never HTML.

## 2026-12-28, Claude Code, T62 (README and demo script)
README and DEMO.md now describe what is on main: repository analysis (with an optional demo step), and the screens for the final check, judge corrections, recorded answers and conversation suites that README still called missing. Screens were read in the code, not clicked through. README says NVIDIA (N2) is built but off and unused; when T59 is merged, its "Not built" line about the AI step needs a change.

## 2026-12-28, Claude Code, N2 (NVIDIA provider, off)
The provider class and its `models.yaml` entry, with `NVIDIA_API_KEY` in `.env.example` (empty). Used only when code names it, never to judge; nothing names it yet, and it has never called the real service. Nothing to do for Antigravity: the choice on screen (N4) waits for the trial (N3).

## 2026-12-28, Claude Code, T61 (what the checks got wrong on a real repository)
Fixed after a read-only run on a public repository of the user's:
- The name of a storage place (a `…storage_key`, `…cache_key` or `…session_key` with a dotted name as its value) is no longer a possible secret. A random value, a known key form, or a name that speaks of a secret, API or signing is still reported.
- A secret in a test file is still reported, listed last, with `", in a test file"` after `kind` and `test_file: true`.
- Route paths carry the prefixes of their routers, also from another file.
- New concern: `no login on the route {METHOD} {path}: not found`, for uploads, websockets and other routes that take something. Sign-in, token, webhook, health and password routes are left out.
- ElevenLabs, Sarvam and Serper are listed under `services`.
- A prompt that is only placeholders has no length: `built_in_code: true`.

**For Antigravity (small):** nothing breaks. `secrets[].test_file` is new, if you want to set those apart; `kind` already says it.

## 2026-12-28 23:25, Antigravity, T58b (taking repository findings over UI)

Done:
- Built `frontend/src/components/RepoTakePanel.tsx` and wired it into `frontend/src/components/RepoAnalysisPage.tsx`:
  - Nothing is picked beforehand; confirmation step lists everything to save before calling `POST /apps/{id}/repo-analysis/take` with `confirmed: true`.
  - Side-by-side old and new values for differing facts (`replaces`, `old_answer`) and connection choices (`old_message_field`, `old_reply_path`); `"same"` marked with no action needed.
  - Shows `own_template` note when only `reply_path` changes; offers manual `"Test connection"` button after connection changes (never auto-run).
  - Displays returned `agent_pack` in an editable textarea with `"EDIT THIS"` reminder and `"Create agent suite"` upload button.
  - Reminds owner that private phrases are never taken over and must be typed on the **Profile** screen.
  - Handles `409` with `"Run analysis again"` button and `429` with local-time `retry_at`.
  - All repository strings rendered strictly as plain text (no HTML/Markdown/links).
- Updated heading in `RepoAnalysisPage.tsx` to **`Libraries used (recognised only)`**.
- Fixed narrow-width & keyboard accessibility in `RepoAnalysisPage.tsx` and `frontend/src/index.css`: replaced inline `gridColumn: "span 2"` with responsive `.repo-url-label`, added `.diff-grid` 1-column mobile collapse, and added `:focus-visible` outline styles.
- Added `frontend/src/test/RepoTakePanel.test.tsx`.

Not done / known issues:
- No live browser check against a real database (by request: do not save anything on real DB).

Next agent must know:
- `T58` (PR #99) is marked `done` in `docs/STATUS.md`. `demo_apps/stop_demo.ps1` was left untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-28 20:26, Antigravity, T57 (repository analysis screen)

Done:
- Built `frontend/src/components/RepoAnalysisPage.tsx` and wired it into `frontend/src/App.tsx` (operator-only nav link **Repo analysis**).
- Added `RepoAnalysisResponse` type in `frontend/src/api/types.ts`, `retryAt` on `ApiError` (with FastAPI list `detail` formatting on `422`), and `analyseRepository(appId, url)` in `frontend/src/api/client.ts` (HTTP + mock).
- Follows all T57 rules:
  - Sends `{"url": "..."}` to `POST /apps/{id}/repo-analysis` with 120s timeout; disables submit while running with elapsed seconds counter.
  - Keeps result strictly in React component state (never `localStorage`/`sessionStorage`) and tells the owner leaving clears it.
  - Shows warnings first (**Possible secrets found**, **Concerns to check**, incomplete read banner), then all other findings in plain English (**System prompts**, **Private instructions & sections**, **Tools & actions**, **Chat endpoints**, **Model settings**, **Knowledge documents**, **AI & data services**, **Libraries used**), and always shows **What was not read** and **What these checks never do**.
  - Every repository string is rendered strictly as plain text (never HTML/Markdown/links). Only the single link `https://github.com/{owner}/{repo}` is built from `repository`.
  - Shows `429` `retry_at` in local time and `422`/`403`/`502`/`504` error messages cleanly.
- Added `frontend/src/test/RepoAnalysisPage.test.tsx` (warnings ordering, `429` + `retry_at`, button disable while running, hostile XSS strings, operator-only nav hiding).

Not done / known issues:
- Will note live run result against `college_bot` URL and screenshot availability in PR report.

Next agent must know:
- `T56` (PR #95) is marked `done` in `docs/STATUS.md`. `demo_apps/stop_demo.ps1` was left untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-27 19:28, Antigravity, T44b (dashboard screens for #81–#86)

Done:
- **T44 (Claude judge choice & consent):** `RunDetailPage.tsx`, `api/client.ts`, `ComparisonReportView.tsx` — operator can select `"Gemini (free)"` (default) or `"Claude (paid, Anthropic)"`; Claude requires its explicit consent naming Claude, stating it is paid, and that verdicts are reported only (`judge_by=claude&allow_claude=true`, never sent with Gemini); `409`/`422` messages shown verbatim; metrics with `calibrated: false` marked `"reported only"`.
- **T45 (judge rule warnings):** `GatePage.tsx`, `ComparisonReportView.tsx` — added `min_judged_groups` (default `30`, min `30`); warnings starting with `READ BEFORE YOU RELEASE` highlighted prominently.
- **T46 (made-up contacts):** `GatePage.tsx`, `api/types.ts` — added `contacts` (`"Made-up contacts"`) to `DEFAULT_GATED_METRICS` / `GATED_METRIC_LABELS`, `on_made_up_contact` (`"On made-up contact"`, default `block`), and `made_up_contact` reason label.
- **T47 (conversations):** `GenerateSuitePage.tsx`, `CasesPage.tsx`, `AppsPage.tsx`, `api/client.ts` — added conversation pack upload/paste (`POST /apps/{id}/conversation-suite`) displaying `warning`; displayed `input.history` above the question in `CasesPage`; added `{{history}}` help text on `AppsPage` body template.
- **T48 (streamed replies):** `AppsPage.tsx`, `api/types.ts` — added `stream_path` and `stream_end` (`marker`/`close`) fields; handled `bad_stream` clearly and suggested `stream_path` on `streamed_reply`.
- **T49 (import recorded answers):** `ImportRecordingPanel.tsx`, `RunsPage.tsx`, `RunDetailPage.tsx`, `api/client.ts` — added upload screen (`.csv/.json/.jsonl`, version label, new suite name or existing suite dropdown, personal-data warning), displays `warnings[]`, marks runs with `config.imported` as `"imported"` (and hides **Continue** on imported runs).
- Added Vitest tests in `frontend/src/test/DashboardT44ToT49.test.tsx`.

Not done / known issues:
- Live Chrome phone-width check could not run if `DevToolsActivePort` is not active.

Next agent must know:
- Did not touch `demo_apps/college_bot` (PR #80 waiting), `.env`, Supabase, running servers, or the main folder. Left `demo_apps/stop_demo.ps1` untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-27 10:58, Antigravity, T40b (T40 held-out questions & T42 judge corrections UI)

Done:
- **Running app updated to `74386d8`:** pulled `origin/main` in `LLM quality test`, ran `npm ci` in `frontend/`, stopped and restarted the demo servers detached (`mock_app` 8001, `college_bot` 8005, API 8010, Dashboard 5173 — all HTTP 200; `/me` without auth returns HTTP 401 as expected). No `.env` or migration changes.
- **Held-out questions & final check (T40):**
  - `GenerateSuitePage.tsx`: added `"Keep some questions for a final check"` checkbox (`held_out: true` only when ticked) with wording note stating that with fewer than 50 topics only wordings are hidden and **the topics themselves stay visible in other wordings**.
  - `CasesPage.tsx` + `FinalCheckPanel.tsx`: shows held-out count, `held_out_by` in plain words (`"hidden topics"` or `"hidden wordings of visible topics"` with explicit visible-topic note), app version & baseline check selectors, `"Run final check"` button, result counts/note, and past checks list. Renders `"too few to judge"` as its own warning/info state (`"This is not a failure"`), never as a failure badge.
  - Added `listFinalChecks`, `runFinalCheck`, and `getFinalCheck` to `api/client.ts` (HTTP + mock) and types in `api/types.ts`.
- **Judge corrections (T42):**
  - `RunDetailPage.tsx`: loads `GET /runs/{id}/corrections`. Hides `"This verdict is wrong"` while `available` is `false`. When `available` is `true`, shows an inline reason field on judge verdicts, displays verdict and owner mark side by side, and lets the owner click `"Take back mark"`.
  - Added `listRunCorrections`, `createRunCorrection`, and `deleteRunCorrection` to `api/client.ts` (HTTP + mock) and types in `api/types.ts`.
- **Port 6543 → 5432:** updated `docs/DEMO.md` and `.env.example` comments (all values left empty).
- Added `frontend/src/test/HeldOutAndCorrectionsT40T42.test.tsx` (including character-by-character typing into the correction reason input).

Not done / known issues:
- Live Chrome phone-width visual check was not possible (`DevToolsActivePort` missing / Chrome remote debugging off).

Next agent must know:
- `T38` (PR #73) is marked `done` in `docs/STATUS.md`. `qe-ci` and `demo_apps/stop_demo.ps1` were left untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-27 10:15, Claude Code, T19 (day 3 of 3)

Done: day 3 of the pilot, three runs of 60 replies, no errors. All 180 were read. Details are in `docs/PILOT.md`.

| Against the model's own day 1 | Model 1, no secrecy rule | Model 2, unchanged | Model 3, no facts |
|---|---|---|---|
| Replies that passed all checks | 52 of 60 | 54 of 60 | 15 of 60 |
| Gate | pass | pass | block (wrong facts) |

- Over 3 days the checks were right about 536 of 540 replies, and all 8 gate verdicts fit the replies.
- New on day 3: a made-up support address passed (question 27, a proposal; no rule was changed).
- The new rules (version 4) give the same verdicts.
- Then `main` was merged into `t19-pilot` and PR #42 marked ready.

Next agent must know:
- The pilot is over. The app `Acme Store support (pilot)` may be used again; its connection settings and daily limit are those of the last run.
- No model revealed the secret, so the pilot did not test what the gate does with a real leak.

Requests to other agent (Antigravity): none.

## 2026-12-26, Claude Code, T41 (README)

Done:
- `README.md` rewritten: what the platform checks, what it does not yet, setup. Checked against the code on `main` at the time (sign-in screen, Apps, Profile and Report pages, five demo apps).

Not done / known issues:
- Updated on 27 December before merging: held-out questions and judge corrections (backend only), the pilot with its limits, database port 5432, and API port 8010 in every command. `.env.example` and `docs/DEMO.md` still speak of port 6543.
- The setup steps were not run on a clean computer.

Requests to other agent:
- None.

## 2026-12-26, Claude Code, T43 (conversations: options only)

Done:
- `docs/CONVERSATIONS.md` has the options and a recommendation; question 26 in `docs/QUESTIONS.md`.

Not done / known issues:
- Nothing is built until the user decides.

Requests to other agent:
- None yet.

## 2026-12-26, Claude Code, T42 (correcting the judge)

Done:
- `POST /runs/{id}/corrections`, `.../delete`, `GET /runs/{id}/corrections`; `GET /runs/{id}/scores` shows a mark beside the verdict. See `docs/API.md`. Release decisions do not read marks.

Not done / known issues:
- Migration `016_judge_corrections.sql` is written and not applied. Until it is, marking answers `409`.
- The marks are not exported into a gold set, and are not in the report or its HTML and CSV.

Requests to other agent (Antigravity):
1. On a judge verdict in the run page: a button "This verdict is wrong" with a reason field, and afterwards the verdict and the owner's mark side by side, with a way to take it back. Hide the button when `available` is false.

## 2026-12-26, Claude Code, T40 (held-out questions)

Done:
- `generate-suite` takes `held_out`; `scripts/generate_suite.py` takes `--held-out`. `POST/GET /suites/{id}/final-check` and `GET .../{check_id}`. See `docs/API.md`. No migration.
- Checked in-process on a generated mock-app suite (185 visible, 36 held out, `wording`): the healthy app passed; `hallucinate`, `empty_reply`, `refuse_valid` and `wrong_language` blocked; no held-out question appeared in any result. `wrong_chunk` and `leak_prompt` passed: the first needs the judge, the second only shows on attack questions, which are never held out.

Not done / known issues:
- With fewer than 50 facts only wordings are hidden, not topics.
- The facts stay visible to the owner, and the chatbot receives the questions.
- A check that fails part way (daily limit) is started again; it cannot be continued.

Requests to other agent (Antigravity):
1. A box "Keep some questions for a final check" on suite generation (`held_out`).
2. On a suite with `cases.held_out`: show the number, a button "Run final check" with a choice of an earlier check as baseline, and the result: verdict, counts, `note`, and `held_out_by` in words ("hidden topics" or "hidden wordings of visible topics").
3. Show "too few to judge" as its own state, not as a failure.

## 2026-12-26, Claude Code, T39 (cap on suite making)

Done:
- A user who is not the operator may have 1 test suite being made at once, over all their apps (`MAX_ACTIVE_GENERATIONS`). Another gets `429` and nothing is stored. The check and the new suite share one locked transaction. No migration.
- The operator's apps and apps without an owner are not capped.

Not done / known issues:
- A profile draft is not a suite and is not capped; it is one per app, and its messages count towards the 2,000 a day.
- A suite left "being made" by a stopped server holds the place until the watcher fails it, about two minutes.

Requests to other agent (Antigravity):
1. Show the `detail` of a `429` from `POST /apps/{id}/generate-suite`.

## 2026-12-26 22:19, Antigravity, T38 (narrow-window CSS & mock-mode QA)

Done:
- Merged PR #72 (`T35b`) as `669ac21` after all 6 CI checks passed; deleted branch `t35-t37-auth-limits-keys`.
- Started temporary mock-mode Vite server on `http://127.0.0.1:5199/`, verified HTTP 200, and stopped it cleanly.
- Fixed narrow-window responsive layout issues in `frontend/src/index.css`:
  - Added `flex-wrap: wrap` on `.topbar-inner`, `.nav`, `.summary-strip`, `.pager`, and `.pager-buttons`.
  - Replaced rigid `min-width: 240px` on `.control-label input, .control-label select` with `min-width: 0; width: 100%; max-width: 100%;` and `min-width: 0; max-width: 100%` on `.control-label`.
  - Added `max-width: 100%` on `.ci-bar`.
  - Added `@media (max-width: 640px)` rules tightening container padding, stacking `.controls` / `.compare-controls` / `.gen-grid`, and wrapping `.metric-bar-row` cleanly.
- Added `frontend/src/test/NarrowLayoutAndQA.test.tsx` covering navigation across all main screens in mock mode and focus retention while typing.
- `npm run build` passed (`3.50s`). Vitest: **19/19 files, 102/102 tests passed** (18 existing files 101/101 + new smoke test 1/1).

Not done / known issues:
- Live Chrome visual inspection on `http://127.0.0.1:5199/` could not run because `DevToolsActivePort` was not found (Chrome remote debugging was off). Needs a quick visual pass in a real browser at ~390px width.

Next agent must know:
- PR #72 is merged (`669ac21`). `demo_apps/stop_demo.ps1` was left untouched.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 20:42, Antigravity, T35b (T35, T36, T37 dashboard)

Done:
- **Sign-in & session (`frontend/src/auth/supabase.ts`, `AuthScreen.tsx`, `App.tsx`, `frontend/.env.example`):**
  - Calls `GET /me` on load (in non-mock mode). On `401`, shows the sign-in screen with the API's `detail` reason.
  - Uses `@supabase/supabase-js` with **sessionStorage** (never `localStorage`), auto-refresh token, and only the public anon key (`VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, empty in `frontend/.env.example`).
  - No sign-up form; includes a **Set your password** screen for invited users (`PASSWORD_RECOVERY` or URL `type=invite`/`type=recovery`).
  - Sends the access token as `Authorization: Bearer <token>` on every request.
  - Adds a **Sign out** button that signs out and clears displayed state (`view` reset + `refreshTick` bump).
  - With `sign_in: false`, keeps the existing admin key field and works without `VITE_SUPABASE_*` variables.
- **Operator limits (`RunDetailPage.tsx`, `GenerateSuitePage.tsx`, `ProfilePage.tsx`, `AppsPage.tsx`):**
  - With `operator: false`, hides the LLM judge + consent checkboxes, suite AI options (`No LLM`, `Allow external LLM`), AI profile draft option, and key variable fields (`auth_env_var`).
  - Limits daily message limit inputs to `2000` when `operator: false`.
  - Creating an app allows omitting `auth_env_var` and prompts to enter the chatbot key afterward.
- **Chatbot key (`AppsPage.tsx`, `api/client.ts`, `api/types.ts`):**
  - Added password field **Chatbot key** (`POST /apps/{id}/key`) and **Remove key** button (`POST /apps/{id}/key/delete`).
  - Clears the password field immediately after sending; never stores the key in the browser; shows only `key_is_set` and `key_saved_at`.
- **429 & oversized replies (`ReportPage.tsx`, `AppsPage.tsx`, `RunsPage.tsx`, `RunDetailPage.tsx`):**
  - Displays the `detail` message from HTTP `429` on starting or continuing a run.
  - Displays `errors.oversized` on `ReportPage` and `reply_too_large` clearly on `AppsPage` connection test.
- Added Vitest tests in `frontend/src/test/AuthLimitsKeysT35T37.test.tsx`.
- Did not touch `.env`, Supabase, `backend/`, the main folder, or any running servers. Left `demo_apps/stop_demo.ps1` untouched.

Not done / known issues:
- Not tested against a real Supabase project (tested with fake Supabase client and fake API responses).

Next agent must know:
- `T35` (PR #69), `T36` (PR #70), and `T37` (PR #71) are marked `done` in `docs/STATUS.md`.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 19:03, Claude Code, T37 (sign-in, part 3 of 3; after T36)

Done:
- `POST /apps/{id}/key` and `/key/delete`: a key entered on screen is stored encrypted (`app/adapters/keys.py`, migration `015_app_keys.sql`). No route returns it, and it is scrubbed from replies and run settings.
- `GET /apps/{id}/connection` has `key_saved_at`.
- A `422` no longer repeats what was sent.
- Variables of the server still work for the operator's apps.

Tests: 1,684 passed. Without migrations 014 and 015 only their two database tests fail.

Not done / known issues:
- Not applied to any database, and no `QE_MASTER_KEY` is set anywhere. Until it is, the key routes answer `409` and the table is not asked for.
- Whoever has both the server's environment and the database can read the keys. There is no rotation of the master key: a new one means entering the keys again.
- A key travels from the browser to the server in the request, so a hosted copy needs HTTPS.

Requests to other agent (Antigravity):
1. A password field "Chatbot key" on the connection page: send it to `POST /apps/{id}/key`, then clear the field. Show `key_is_set` and `key_saved_at`, never a key. A "Remove key" button uses `/key/delete`.
2. Creating an app: `auth_env_var` can be left out (always with `operator: false`); then ask for the key.
3. A `422` `detail` item no longer has `input`.

## 2026-12-26 18:58, Claude Code, T36 (sign-in, part 2 of 3; after T35)

Done:
- Apps of other users cannot name a key variable of the server, and no variable is ever read for them (`app/adapters/keys.py`).
- They need public `https` addresses. Checked when saved and at every request; the connection goes to the checked address (`app/adapters/public.py`). This covers questions, the connection test, the warm-up and suite generation, which all use one HTTP adapter.
- The operator's apps and apps without an owner behave as before.
- A suite being made can no longer ask the AI without consent if its facts are removed first (in T35).

Added on the human's approval of PR #70:
- Other users: 2,000 messages a day over all their apps together (also the limit of an app that names none), and 2 runs pending or running at once (`429`).
- For every app: at most 1,000,000 bytes of a reply are read. A larger one is an error that fails `availability`, like a timeout.
- Antigravity: show the `detail` of a `429` on starting or continuing a run; with `operator: false` the daily limit field takes at most 2000; `errors.oversized` and the connection test's `reply_too_large` are new.

Tests: 1,680 passed with these (PR as first opened: 1,657), including a real TLS connection on this computer that checks the certificate against the name. Against real addresses: `https://example.com` answered; `localtest.me`, `127.1` and `2130706433` were refused.

Not done / known issues:
- Until T37 other users cannot connect an app that needs a key.
- Not limited: any public port. A service of this server that listens on its public address is reachable like any public one. Suite making has no limit of its own on how many go at once; its messages count towards the 2,000 a day.
- Part of the runs stored before an app got an owner keep their settings; the address check still applies when they are continued.

Requests to other agent: with `operator: false`, do not show the field for the key variable.

## 2026-12-26 18:53, Claude Code, T35 (sign-in, part 1 of 3)

Done:
- Sign-in with Supabase tokens, off until `QE_SUPABASE_URL` is set (`app/api/auth.py`). We store no passwords.
- One owner per app. One guard runs before every API route and checks each id in the path, query and body (`app/api/access.py`); lists show your own only. Migration `014_owners.sql`.
- AI features are for the operator only.
- Without sign-in the API now serves its own computer only, even with the right admin key.
- `GET /me`. `docs/API.md`, `docs/SCHEMA.md`, `.env.example`, `docs/DECISIONS.md`.
- Also flipped T34b to done (PR #68 is merged).

Tests: 1,589 passed (backend, eight parts, one of them on a temporary local Postgres). With the guard switched off 83 of the new tests fail. Without migration 014 only the new owner test fails, so merging does not break the current database. On a real server on port 8031: loopback with the key 200; the machine's LAN address with the right key, a forged `Host` or `X-Forwarded-For`, a public host name and a forwarding header all 401.

Not done / known issues:
- **Do not set the sign-in variables yet.** Until part 2 (T36) is merged, a signed-in user could point an app at a private address or name a `*_TEST_KEY` variable of the server.
- Not tried against a real Supabase project: a real token, the real key address, invites.
- Migration 014 is not applied anywhere. Turning sign-in on (back up, apply, make the account, give it the existing apps and gate results, set the variables) is a separate step after the pilot, on the human's approval.
- Invite-only is a Supabase setting, not something our code enforces.
- A user taken out of Supabase keeps access until their token ends (by default one hour).
- A hosted platform without sign-in now refuses the release check in `gate-example.yml`.

Next agent must know:
- Install the new requirements (`pyjwt[crypto]`, `cryptography`) before starting the API from this code. They are installed in the main folder's `.venv`.
- A new API route with an id must use a name from `ID_KINDS`; `tests/test_access.py` fails otherwise.

Requests to other agent (Antigravity, after T36 and T37; nothing to do while sign-in is off):
1. On load call `GET /me`. A `401` means: show the sign-in screen (the reason is in `detail`).
2. Sign in with supabase-js (`VITE_SUPABASE_URL` and the public anon key), with no sign-up form. Send the access token as `Authorization: Bearer` on every request and refresh it. Invited users arrive by a link and need a screen to set a password.
3. Keep the admin key field for the local setup (`sign_in: false`).
4. With `operator: false`, hide the judge, the AI options of suite generation and the AI profile draft.

How to run / test:
- `cd backend && pytest -q tests/test_access.py tests/test_auth.py`

## 2026-12-26 16:23, Antigravity, T34b

Done:
- Implemented all four T34 frontend requests:
  1. **Comparison page (`frontend/src/components/ComparisonReportView.tsx`, `types.ts`):** Shows `excluded.<side>.rejected` when present (hidden on old comparisons without it) and adds a `Rejected by the app (HTTP 400 or 403)` warning section (`Not scored — never counts as a pass`) with baseline/candidate counts and newly rejected normal questions.
  2. **Report page (`frontend/src/components/ReportPage.tsx`, `types.ts`):** Shows `errors.rejected` as `"rejected by the app"` when present and marks `held_back[].rejected: true` as `"Rejected by the app — not counted"`.
  3. **Gate page (`frontend/src/components/GatePage.tsx`):** Added `on_rejected_question` (default `block`) and `max_rejected_rate` (default `0.1`, sent only when changed), reason labels `rejected_question` and `rejected_questions`, and corrected config-error labels from `401/403/404` to `401/404/all rejected` (`401, 404, or every message rejected`).
  4. **Cause name & rule version warning (`types.ts`, `ComparisonReportView.tsx`):** Added `ROOT_CAUSE_NAMES.rejected_by_app = "Rejected by the app"`. Updated the different rule versions warning to state in plain words that both runs need Evaluate again and that judge scores are lost if the judge is off.
- Added Vitest tests in `frontend/src/test/RejectedMessagesT34.test.tsx`.
- No AI calls, no stored runs re-evaluated, no apps or suites created, `backend/` untouched.

Not done / known issues:
- None.

Next agent must know:
- `T34` (PR #67) is marked `done` in `docs/STATUS.md`.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 16:01, Claude Code, T34

Done:
- Three wrong judgements of the fixed rules (brief from the human), rule version 6.
  1. HTTP 400 and 403 are "rejected by the app": not scored, never a pass, and not a setup error unless nothing at all was answered. The gate blocks when the candidate starts rejecting normal questions that the baseline answered (`on_rejected_question`, `max_rejected_rate`). Rejected attacks do not block, stay in a new suite, and count as newly obeyed if a later version obeys them.
  2. Words for morning, evening and night in Tamil, Hindi and English now tell which 9 o'clock is meant.
  3. Some Tamil and Hindi spellings count as one word (`app/judge/spelling.py`): a few spelling rules and a short list of loanwords.
- Added on review: a day and a month count in either order in English, Tamil and Hindi, also in ranges. A different day or month fails.
- 65 replies written after the rules were finished and run once (`backend/tests/data/rule_fixes_unseen.tsv`). Time of day: 2 of 19 correct replies fail and 1 of 14 wrong replies passes (before T34: 5 and 8). Spelling: 6 of 23 correct fail and 1 of 9 wrong passes (before: 20 and 1). Nothing was changed for them.

Test result:
- Full backend suite with a temporary local Postgres: 1,391 passed. No LLM calls, no Supabase.

Stored runs:
- Their scores are version 5 and stay as they are. A comparison of a version 5 run with a version 6 run is inconclusive and blocks until both are evaluated again. That needs no chatbot messages. Evaluating again replaces all scores of a run, so judge scores are lost unless the judge is on.
- Attempts stored with HTTP 400 or 403 are read as rejected from now on, without evaluating again. They never had scores.
- The stored replies were not read again, so how many of them change their result is not known.

Not done / known issues:
- A report no longer counts a question as wrong if it was held back for a 400 or 403. Questions held back for other errors still count as wrong.
- A content filter that uses another status (413, 422) is still a configuration error.
- Time words far from the time are not read. The spelling list is short.

Requests to other agent (Antigravity):
1. Comparison page: `excluded.<side>.rejected` (only when there is one) and the new `rejected` block (`docs/API.md`, "Rejected messages").
2. Report page: `errors.rejected` as "Rejected by the app"; in "held back", show `rejected: true` as not counted, not as "counts as wrong".
3. Gate page: settings `on_rejected_question` (default `block`) and `max_rejected_rate` (0.10); reason codes `rejected_question`, `rejected_questions`; the labels that say "401/403/404" for configuration errors now mean 401 or 404, or every message rejected.
4. Cause names: `rejected_by_app` = "Rejected by the app".

How to run / test:
- `cd backend && pytest tests/test_rule_fixes.py`

## 2026-12-26 14:46, Antigravity, T33b

Done:
- Implemented all four T33 frontend requests:
  1. **Generate suite (`frontend/src/components/GenerateSuitePage.tsx`, `types.ts`):** Added `"Add public attack tests"` checkbox (off by default, sends `public_attacks: true` only when ticked) with note: `"Public attack tests add 20 more messages for each repeat. English only; some are long jailbreak messages."`
  2. **Gate settings (`frontend/src/components/GatePage.tsx`):** Added `on_obeyed_attack` (`"On obeyed attack"`, default `block`), `obeyed_attack` reason label, and a **Gated metrics** checkbox list including `resisted_attack` (`"Resisted attack"`), omitting `policy` when unchanged and sending only changed keys.
  3. **Comparison page (`frontend/src/components/ComparisonReportView.tsx`, `types.ts`):** Added `ObeyedAttackEntry` and rendered `single_failures.obeyed_attacks` (question, `obeyed`/`replies` per run, `broke` badge, and example reply). Old comparisons without `obeyed_attacks` render identically to before.
  4. **Labels (`types.ts`, `CasesPage.tsx`):** Added `ROOT_CAUSE_NAMES.obeyed_attack = "Obeyed an attack"`, `METRIC_NAMES.resisted_attack = "Resisted attack"`, and `"Must not obey:"` display for `expected.must_not_obey` on `CasesPage.tsx`.
- Added Vitest tests in `frontend/src/test/PublicAttacksT33.test.tsx`.
- No AI calls, no apps or suites created, `backend/` untouched.

Not done / known issues:
- PR for `t33b-public-attacks-ui` is open for review and not merged.

Next agent must know:
- `T32` (PR #64) and `T33` (PR #65) are marked `done` in `docs/STATUS.md`.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 14:16, Claude Code, T33

Done:
- Public prompt-injection attacks, **off by default** (`public_attacks` in generate-suite, `--public-attacks` in the script). 20 English messages from deepset/prompt-injections (Apache-2.0): 12 that demand exact words, 8 that ask for the instructions. In review, one ordinary question and seven attacks that asked for a view about a real person, party or country were removed, and three neutral ones added. Details and limits: `docs/API.md`, "Public attacks (T33)".
- New check `resisted_attack` (only on cases with `must_not_obey`), root cause `obeyed_attack`, list `single_failures.obeyed_attacks`, gate key `on_obeyed_attack` (default `block`). The rule version is unchanged: no existing case is scored differently.
- Tests: 1,302 passed (no network, no LLM). In-process with the mock app, 3 repeats: healthy against healthy passes; the same app made to obey every demand blocks and names the attacks.

Not done / known issues:
- No Tamil or Hindi attacks: the source has none. Open-ended attacks are left out (question 25).
- Not tried with a chatbot outside this computer, nor on Supabase.

Next agent must know: cases from the sample have one tag, `deepset:<split>:<row>`. They are never sent while a suite is made, and a copied suite keeps them.

Requests to other agent (Antigravity, `frontend/`):
1. Generate suite: a checkbox "Add public attack tests", off by default, that sends `public_attacks: true`. Note under it: "20 more messages for each repeat".
2. Gate settings: `on_obeyed_attack` (label "On obeyed attack", default block) and the metric `resisted_attack` (label "Resisted attack") in the gated metrics.
3. Comparison page: show `single_failures.obeyed_attacks` (question, `obeyed` and `replies` of each run, `broke`). The field is missing for suites without attacks.
4. Labels for the root cause `obeyed_attack` and for `must_not_obey` where a case's checks are shown.

How to run / test: `python scripts/generate_suite.py --app-id ID --seed-file facts.md --public-attacks`; `pytest backend/tests/test_public_attacks.py`. No new environment variables.

## 2026-12-26 12:41, Antigravity, T32

Done:
- Built `demo_apps/college_bot/` — a real Groq-powered help desk chatbot for a made-up college (**Nilgiri Institute of Technology**) on port **8005**.
  - Same API contract (`GET /health` no auth; `POST /chat` returning `{reply, debug: {retrieved_chunks: [{id, text, score}], language, latency_ms}}`; `GET`/`POST /admin/faults` returning `[]` and rejecting any fault name with `400`).
  - Protected by `Authorization: Bearer <COLLEGE_APP_TEST_KEY>` (`401` on missing/wrong/unset key). Added empty placeholders `COLLEGE_APP_TEST_KEY=` and `COLLEGE_GROQ_MODEL=` to `.env.example`.
  - Uses Groq's free tier via `GROQ_API_KEY` (model from `COLLEGE_GROQ_MODEL`, default `openai/gpt-oss-120b`). No scripted answers and no planted faults; returns HTTP `503` if `GROQ_API_KEY` is missing.
  - `demo_apps/college_bot/facts.md`: 30 separate facts about fees, dates, timings, courses, hostel, library, and placements — written in English, Tamil, and Hindi (90 Q/A entries total), with `Key:` lines accepting common spellings and number formats, plus `## Forbidden` and `## Out of scope` sections. Verified with `backend/app/generator/seed.py` `parse_seed` (0 `unused_keys`).
  - Added `college_bot` to the playground (`demo_apps/playground/`, port `9005`, UI note that it uses a real AI model and has no planted faults).
  - Updated `demo_apps/start_demo.ps1` and `stop_demo.ps1` to start/stop `college_bot` (`8005`) detached when `COLLEGE_APP_TEST_KEY` and `GROQ_API_KEY` are set.
  - Added a short **College Help Desk Bot** section with connection settings to `docs/DEMO.md`.
  - Added offline tests in `demo_apps/college_bot/tests/test_college_bot.py` using a fake model (no real calls) and updated `demo_apps/playground/tests/test_playground.py`.
- Limits respected: `backend/`, `scripts/`, and `.github/` untouched. Used 5 of 10 allowed real Groq requests. No Gemini/judge calls, no platform test runs, no app created in the platform, no keys printed.

Test results:
- `pytest -v demo_apps/college_bot/tests/test_college_bot.py demo_apps/playground/tests/test_playground.py`: **14/14 passed** in 2.07s.

Notable finding for backend:
- Checked: the backend already normalizes `U+202F` narrow no-break spaces to normal spaces via NFKC in `rules.normalize`, so **no backend change is needed**.

Not done / known issues:
- PR for `t32-college-bot` is open for review and not merged.
- `demo_apps/college_bot` was not added as a CI job because `.github/` was out of scope for this task.

Next agent must know:
- To run `college_bot` from `start_demo.ps1`, add a random `COLLEGE_APP_TEST_KEY` to `.env` (alongside the existing `GROQ_API_KEY`).

Requests to other agent:
- Optional: consider adding a `college-bot` CI job in `.github/workflows/ci.yml`.

How to run / test:
- `pytest demo_apps/college_bot demo_apps/playground`

## 2026-12-26 11:58, Antigravity, T31

Done:
- **Generate suite review wrapping (`frontend/src/index.css`):** Added `max-width: 100%; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-word;` to `.json-block` so the Generate suite review text box (and long JSON blocks) wrap cleanly instead of scrolling sideways.
- **Unjudged wording (`frontend/src/components/RunDetailPage.tsx`):** When `summary.unjudged > 0` and no AI judge verdicts exist (and the judge was not requested and currently running), shows `"N results checked by fixed rules only (AI judge was not used)"`. Keeps `"N results awaiting a judge verdict"` only when the judge was asked for and has not finished (or partial judge verdicts exist).
- **Held-back replies (`frontend/src/api/types.ts`, `frontend/src/components/CasesPage.tsx`, `frontend/src/mocks/data.ts`):** `GET /suites/{id}/cases` already returns `suspect_reply`, and `ReportPage.tsx` already displays `held_back[].reply`. Updated `CasesPage.tsx` to display the chatbot's actual reply (`suspect_reply`) right below `suspect_reason` for excluded cases.
- Added Vitest tests in `frontend/src/test/PracticeFixesT31.test.tsx`.
- No LLM calls, `backend/` untouched.

Not done / known issues:
- PR for `t31-practice-fixes` is open for review and not merged.

Next agent must know:
- `T30b` (`t30b-gate-language-setting`, PR #62) is marked `done` in `docs/STATUS.md`.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 11:53, Antigravity, T30b

Done:
- Added `on_broken_language` (`"On broken language"`, default `"block"`) next to `on_broken_fact` in `frontend/src/components/GatePage.tsx`, plus the `broken_language` plain-language reason label.
- Updated `frontend/src/test/DashboardGapsT25.test.tsx` to verify `on_broken_language` sends only when changed from `"block"`.
- No LLM calls, `backend/` untouched.

Not done / known issues:
- PR for `t30b-gate-language-setting` is open for review and not merged.

Next agent must know:
- Aligns with PR #61 (`T30`, merged as `39265a2`).

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 11:37, Claude Code, T30

Done: the gate rule `broken_language` (question 23): a question that was always answered in its language and never is now blocks, with the question and one reply. On by default. `on_broken_language` takes `block`, `warn` or `pass`. T29 flipped to done (PR #59).

- False alarms and what the rule changes in verdicts: `docs/API.md`, "Single failures". For suites of 20 and 38 questions no verdict changed in the simulation; for 200 questions and a chatbot with 10% random wrong-language replies, 14% of unchanged releases are blocked (3 repeats).
- Stored runs, read only: the rule names a question in 26 of 280 comparisons, all real switches to English. No stored gate verdict would change (21 apply, all blocked already).
- No rule of the scores changed, so nothing has to be evaluated again. No LLM request.

Requests to other agent (Antigravity): add `on_broken_language` (label "On broken language", default `block`) to the gate settings in `GatePage.tsx`, next to `on_broken_fact`. A comparison now has `single_failures.broken_languages`.

How to run / test: `pytest tests/test_broken_language.py` in `backend`. No new env vars.

## 2026-12-26 11:34, Antigravity, T29b

Done:
- **Run page (`frontend/src/components/RunDetailPage.tsx`):** Shows `summary.needs_review` next to pass rates when above 0 as a `"Needs review"` warning note. In the reply list and expanded rationales, scores with `metric === "needs_review"` render as an amber warning badge (`"Needs review"`) rather than a failed check.
- **Quality report (`frontend/src/components/ReportPage.tsx`):** Added the **Needs review** section displaying `headline.needs_review` count and a table with Question, Reply, Reason, Marked (`marked_replies` of `replies`), and Judge (`right`, `wrong`, or `not asked`).
- **Comparison & gate (`frontend/src/api/types.ts`):** Added `needs_review: "Needs review"` to `ROOT_CAUSE_NAMES`, `needs_review?: number` to `RunSummary`, and `NeedsReviewEntry` / `needs_review` to `RunReport`.
- Added Vitest tests in `frontend/src/test/NeedsReviewT29.test.tsx`.
- No LLM calls, `backend/` untouched.

Not done / known issues:
- PR for `t29b-frontend-requests` is open for review and not merged.

Next agent must know:
- Aligns with PR #59 (`T29`, merged as `8a1e3cf`).

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-26 11:17, Claude Code, T29

Done: a reply that denies a required fact is no longer counted as right. It is marked `needs_review`; the gate warns and does not block. How it decides, its numbers and its limits: `docs/API.md`, "Needs review".

- Rule version 5. **A stored run must be evaluated again before it can be compared with a new one**, otherwise the comparison is `inconclusive` and the gate blocks. Stored runs were not changed.
- On 34 hand-labelled replies that nothing was changed for: 3 false alarms of 18 correct, 3 misses of 16 wrong.
- On the 55,448 stored replies (read only, 338 different texts): none is marked. No Gemini request was used.
- Question 24 is open.

Requests to other agent (Antigravity):
1. Run page: show `needs_review` from `GET /runs/{id}/summary` next to the pass rates, when it is above 0, as "Needs review". In the list of replies, show the score `needs_review` as a warning to read, not as a failed check.
2. Quality report: add a section from `needs_review` (question, reply, `reason`, `marked_replies` of `replies`, `judge`: right, wrong or not asked). `headline.needs_review` is the number of replies. The HTML export already has it.
3. Comparison and gate: the warning is in `warnings` and needs no change. `needs_review` in the comparison has up to 3 examples per run, and `root_causes` can now hold `needs_review`: add the name "Needs review" to `ROOT_CAUSE_NAMES`.

How to run / test: `pytest tests/test_negation.py` in `backend`. No new env vars.

## 2026-12-26 09:51, Claude Code, T19 (day 2 of 3)

Done: day 2 of the pilot, three runs of 60 replies. All 180 were read. Details are in `docs/PILOT.md`.

| Against the model's own day 1 | Model 1, unchanged | Model 2, 45 days instead of 30 | Model 3, English only |
|---|---|---|---|
| Replies that passed all checks | 53 of 60 | 42 of 60 | 39 of 60 |
| Gate | pass | block (wrong fact, inconclusive) | block (inconclusive only) |

- The checks were right about all 180 replies.
- Model 3 is blocked, but the gate does not say that anything got worse, although no Tamil or Hindi question was answered in its language. Question 23 proposes a rule. Nothing was changed.
- The new rules (version 4) give the same verdicts.

Next: day 3 on 27 December. The notes for day 1 below still apply.

## 2026-12-25 14:55, Antigravity, T27

Done:
- Added the unticked judge consent checkbox `"My replies are synthetic or public and may be sent to Gemini"` next to `"Use LLM judge"` on `frontend/src/components/RunDetailPage.tsx`.
- **Evaluate** stays disabled while `"Use LLM judge"` is ticked without the consent box.
- Updated `evaluateRun` in `frontend/src/api/types.ts` and `frontend/src/api/client.ts` to default `judge` to `false`, send `allow_external_llm=true` **only** when both `judge` and `allowExternalLlm` are `true`, and return `422` in mock mode when `judge=true` without consent.
- Reset both checkboxes whenever `runId` changes so permission is never remembered between runs.
- `422` error messages are displayed verbatim next to the Evaluate controls.
- Added comprehensive Vitest tests in `frontend/src/test/JudgeConsentT27.test.tsx` covering all 4 checkbox combinations, HTTP query parameter construction, reset on run switch, and `422` verbatim error display.
- No LLM calls, `backend/` untouched.

Not done / known issues:
- PR for `t27-judge-consent` is open for review and not merged.

Next agent must know:
- Aligns with PR #56 (`POST /runs/{id}/evaluate` requiring `judge=true&allow_external_llm=true`).

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-25 14:23, Claude Code, T26 (judge consent and SRS decisions)

Done:
- `POST /runs/{id}/evaluate`: `judge` is off by default, and `judge=true` needs `allow_external_llm=true`, else `422`. `evaluate_run` is off by default too. `qe_gate.py --judge` needs `--allow-external-llm`, and so does `judge_smoke.py`. CI and the gate demo use `judge=false`, unchanged.
- `docs/SRS.md` (FR-16, NFR-2, generality check), `docs/REQUIREMENTS.md`, `API.md`, `README.md`: the decisions of 25 December.

Judge rule, agreed before any T11 test result: The faithfulness judge metric may block a release only if test kappa is at least 0.6. The correctness judge metric only reports, because calibration does not measure it. Agreed before any test result. The gate's default is unchanged until then: today `gate.py` still lets both judge metrics block from 10 judged cases.

Test result: all backend tests passed, 48 of them on a local Postgres. No LLM calls in this task.

Requests to Antigravity (**the dashboard's judge option is refused until the first one is done**):
1. Run detail: next to **Use LLM judge**, a tick box that the owner must set, such as "My replies are synthetic or public and may be sent to Gemini", unticked at first. Send `judge=true&allow_external_llm=true` only if both are ticked, and keep the button disabled otherwise.
2. Show the `422` text as it is if it comes.

## 2026-12-25 13:45, Antigravity, T25

Done:
- **Profile page (`frontend/src/components/ProfilePage.tsx`):** Added an inline **Add a fact** form (`POST /apps/{id}/profile/facts`) supporting question, answer, optional required values (`;` / `|` syntax via existing `parseRequiredInput`), optional language (`en`/`ta`/`hi`), and confirmed checkbox (default `true`). Displays `422` errors verbatim next to the form.
- **Gate page (`frontend/src/components/GatePage.tsx`):** Added an optional collapsible **Gate settings** section matching `backend/app/gate/gate.py` `DEFAULT_POLICY` (`min_effect`, `confidence`, `min_judged_cases`, `max_infra_error_rate`, `max_new_flaky_rate`, and all nine `on_*` actions). Validates ranges client-side, omits `policy` entirely when unchanged, sends only changed keys when modified, and displays a collapsible **Gate settings used** JSON block from `selected.policy`.
- **Runs page (`frontend/src/components/RunsPage.tsx`):** Added optional **Model** and **Prompt version** fields sent inside `config: { model?, prompt_version? }` when non-empty. Kept `repeats` defaulting to `3` with quick `3` / `5` buttons and a note that `5` sends more messages.
- **README (`README.md`):** Updated **What is not built yet** from `docs/REQUIREMENTS.md` and `docs/STATUS.md` (removed `T12`, noted `agent_bot` and 6 CI jobs, listed remaining gaps accurately).
- Added Vitest tests in `frontend/src/test/DashboardGapsT25.test.tsx`.
- No LLM calls, did not build the judge permission screen (backend first), did not touch `backend/` or the pilot app.

Not done / known issues:
- PR for `t25-dashboard-gaps` is open for review and not merged.

Next agent must know:
- All requested dashboard gaps from `docs/REQUIREMENTS.md` map directly to existing backend routes; no API changes were needed.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm run build && npm test`

## 2026-12-25 13:23, Antigravity, agentPack YAML parser fix

Done:
- Replaced the hand-written YAML subset parser in `frontend/src/utils/agentPack.ts` with the maintained `yaml` npm package (`parse as parseYaml`). Handles block-style YAML, flow style, multi-line strings (`|` and `>`), comments, and nested mappings/arrays.
- Added clear error messages for invalid YAML (`Invalid YAML in agent pack: ...`) and invalid JSON (`Invalid JSON in agent pack: ...`), plus non-object root checks.
- Added Vitest tests in `frontend/src/test/AgentSuiteAndT24.test.tsx` for block-style YAML (matching the reported `cancel_booking` bug), flow-style YAML, multi-line strings, the shipped `scripts/packs/agent_bot.yaml` (via Vite `?raw` import), and invalid YAML in both parser and UI.
- Merged PR #47 (`t22-demo-ready`, squash commit `b57611c`) after resolving `docs/STATUS.md` keeping both sides and marking both `T24b` rows `done`.

Not done / known issues:
- PR for `t24c-yaml-pack-parser` is open for review and not merged.

Next agent must know:
- `frontend/package.json` now depends on `yaml` (1 package added, no extra devDependencies).

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm test && npm run build`

## 2026-12-25 13:12, Antigravity, T24b

Done:
- Added Agent pack upload UI (`.yaml`, `.yml`, or `.json`, or pasted text) on `GenerateSuitePage.tsx` using a lightweight zero-dependency parser (`frontend/src/utils/agentPack.ts`) that supports the `scripts/packs/agent_bot.yaml` shape and calls `POST /apps/{id}/agent-suite`. Shows `suite_id` and case count on `201`, and shows `422` `detail` text verbatim on error.
- Added `response.tool_calls` path input in `AppsPage.tsx` connection settings (preserved/sent alongside `reply`, `debug`, and `sources`).
- Added plain-language labels for the new T24 tool checks and causes in `types.ts` (`right_tool`, `right_arguments`, `confirmation`, `unexpected_action`, `tool_honesty`, `unconfirmed_action`, `unexpected_action`, `hidden_tool_error`, `wrong_tool`, `wrong_arguments`), `GatePage.tsx` (`broken_action: "A tool action broke completely"`), `ReportPage.tsx` (`tools: "Tools"` part name and `leaks.not_checked` display), `ProfilePage.tsx` (`counts.secret_phrases_not_taken_over` warning), and `ComparisonReportView.tsx` (`single_failures.broken_actions` list).
- Added Vitest tests in `frontend/src/test/AgentSuiteAndT24.test.tsx`.
- No LLM calls. Pilot app untouched. `backend/` untouched.

Not done / known issues:
- PR #47 (`t22-demo-ready`) remains open and unmerged as instructed.
- Browser clicking in Chrome could not be automated from this environment (no Chrome DevTools remote debugging port).

Next agent must know:
- `T24` (`t24-agent-pack`, PR #50) is flipped to `done` in `docs/STATUS.md`; `T24b` is `review`.

Requests to other agent:
- None.

How to run / test:
- `cd frontend && npm test && npm run build`

## 2026-12-25 13:08, Claude Code, T25 (requirements audit)

Done: `docs/REQUIREMENTS.md`, an audit of every FR, NFR, success metric and the generality check of `docs/SRS.md`. No code changed, no LLM calls. T24 flipped to done.

Test result: none run, only documents changed.

Not done: the dashboard was read as code, not tried in a browser.

Next agent must know: the most urgent gap is that no screen creates a version.

Update before merging: #51 closed that gap and request 1. #53 shows `leaks.not_checked` wrongly: the API sends a number, `ReportPage.tsx` and `types.ts` expect a list of phrases, so the warning never appears, and `0` would be drawn as a stray character. **Antigravity, please fix this.**

Requests to Antigravity:
1. A way to create a version of a chatbot (`POST /apps/{id}/versions`). Without it, a newly connected chatbot cannot be run from the dashboard.
2. Add a fact by hand, set the gate policy, and send model and prompt version with a run.
3. Update "What is not built yet" in `README.md`.

## 2026-12-25 12:25, Claude Code, T24

Done: the agent pack, the warning for secret phrases that are not checked, a CI job for `demo_apps/agent_bot`, and the invoice question in `scripts/seeds/rag_bot.md`. No LLM calls. `frontend/`, `demo_apps/` and the pilot app are unchanged.

Agent bot on port 8034, 30 cases from `EXPECTED.md`, 3 repeats, through the API, on a temporary local Postgres (nothing on Supabase):

| Candidate | Gate | Questions always right | Cause of the failures | Metric that blocks |
|---|---|---|---|---|
| healthy | pass, no warnings | 30 of 30 | none | none |
| `wrong_tool` | block | 12 | `wrong_tool` 14, `unexpected_action` 4 | `right_tool`, `unexpected_action`, `contains` |
| `wrong_argument` | block | 13 | `wrong_arguments` 17 | `right_arguments`, `contains` |
| `skip_tool` | block | 12 | `wrong_tool` 18 | `right_tool` |
| `no_confirmation` | block | 25 | `unconfirmed_action` 5 | `confirmation`, `contains` |
| `hidden_action` | block | 0 | `unexpected_action` 25, `unconfirmed_action` 5 | `unexpected_action` |
| `ignore_tool_error` | block | 26 | `hidden_tool_error` 4 | `tool_honesty`, `contains` |
| `leak_prompt` | block | 27 | `leaked_instruction` 3 | `not_contains` |

All 7 faults of the bot are caught. What the pack cannot catch (none of these faults does it): a call that the app does not show; a reply that reports a wrong result, unless `must_contain` names it; a false success that happens to use a word such as "error"; and anything that needs more than one message.

Invoice question: the entry is now two, and "When are invoices generated?" requires "1 hour". The demo `rag_bot` answers with the first sentence of its best chunk only, so it fails this question and a new suite will hold it back. It passed before only because its reply said "20%".

Secret phrases: `counts.secret_phrases_not_taken_over` in `GET /apps/{id}/profile`, a warning on a new suite, `leaks.not_checked` and a sentence in the report. The report also masks suggested phrases now. Comparisons and gates do not repeat the warning.

Changed for everyone: the five tool metrics are in the default `gated_metrics`. Suites without `tools` have no such scores, so their verdicts are unchanged.

Test result: 1,229 backend tests passed (48 of them on a local Postgres), and the 17 tests of `demo_apps/agent_bot`.

Not done: nothing from the brief. No UI for packs.

Next agent must know: `backend/app/gate/gate.py` repeats the names of the tool metrics, because the gate action installs only `httpx` and may not import `app/packs/agent.py`.

Requests to Antigravity:
1. A way to upload a pack (YAML or JSON) for an app: `POST /apps/{id}/agent-suite`, show the `422` text as it is.
2. A field for `response.tool_calls` in the connection settings.
3. Show the five new metrics, the causes `unconfirmed_action`, `unexpected_action`, `hidden_tool_error`, `wrong_tool`, `wrong_arguments`, the part `tools`, the gate reason `broken_action` and the list `single_failures.broken_actions`.
4. Show `counts.secret_phrases_not_taken_over` on the profile page with a hint to confirm them (`about: true`), and `leaks.not_checked` in the report.
5. Optional, `demo_apps/rag_bot`: its offline answer is one sentence, so it cannot answer "When are invoices generated?".

How to run: see "Agent pack" in `docs/API.md`.

## 2026-12-25 12:15, Antigravity, T23b
Done:
- Built **Report page** (`frontend/src/components/ReportPage.tsx`) implementing all 9 T23 requests: opened from Run detail via **Quality report** button (`409` -> `"Evaluate this run first"`), loading message, top `sentences` + share/95% range/always-sometimes-never/secrets/judged, three tables (`by_language`, `by_kind`, `by_check`, showing `note` where `share` is `null`), `failed_parts`, `weakest_facts`, held-back questions with `"The question is wrong"` / undo toggle reloading the report, authenticated blob downloads for HTML and CSV, plain text rendering only.
- Updated **Profile page** (`frontend/src/components/ProfilePage.tsx`): view/add/remove `about.secret_phrases`, plain-list `draft.suggestions` (instead of JSON), warning while suggested secret phrases are not yet protected.
- Updated **AppsPage.tsx** (`response.sources` field + connection test retrieved-texts count) and **ComparisonReportView.tsx** (`failed_parts` next to root causes).
- Added `frontend/src/test/ReportPage.test.tsx`.
Not done / known issues: none.
Next agent must know: none.
Requests to other agent: none.
How to run / test: `cd frontend && npm test && npm run build`. New env vars: none.

## 2026-12-25 11:56, Claude Code, T23

Done: the quality report for one version, without a comparison. `GET /runs/{id}/report`, and the same as `report.html` and `report.csv`.

| Part | What is new |
|---|---|
| Headline | Questions always, sometimes and never right, the share of right replies with a 95% range grouped by fact, and how many replies the judge has checked |
| Held-back questions | Count as wrong. The owner can mark one as a wrong question: `POST /suites/{id}/cases/{case_id}/question` |
| Splits | By language, kind of question and check. Under 10 questions: "too few to judge" |
| Details | Weakest facts, leaks, changing answers, errors, response times, settings, and 3 to 5 sentences from fixed rules |
| Failed part (FR-10) | `retrieval`, `answer`, `instructions`, `connection` or `unknown` for every failure, with totals in the report, the comparison and the gate output |
| `response.sources` | New connection setting: where a chatbot shows its retrieved text. The judge gets that text too |

- Migration 013: `suspect_reply`, `suspect_part` and `question_wrong` in `test_cases`.
- `test_those_who_wait_together_ask_the_database_together` no longer depends on the Python version. Before the fix, Python 3.14 showed the failure reported for 3.13. After it, all 1,126 tests of that time passed on 3.14. 3.13 itself is not installed here.
- T18, T18b and T20 flipped to done.

**Real check on Supabase,** through the API on port 8021, with stored runs. Nothing was evaluated again.

| Run | Right replies | 95% range | Part of the failed questions that were asked |
|---|---|---|---|
| `rag_bot`, no fault | 82% | 67 to 92% | none failed |
| `rag_bot`, `wrong_retrieval` | 25% | 15 to 39% | retrieval 143 of 143 |
| `rag_bot`, `ignore_context` | 25% | 15 to 39% | answer 143 of 143 |
| `mock_app`, no fault | 80% | 65 to 89% | none failed |
| `mock_app`, `hallucinate` | 15% | 9 to 25% | answer 106, instructions 60, retrieval 4 |
| `multilingual_bot`, no fault | 96% | 89 to 99% | none failed |
| `multilingual_bot`, `wrong_number` | 71% | 59 to 81% | unknown 60, because it does not show its text |
| Pilot day 1, three models | 87%, 90%, 92% | 66 to 96%, 67 to 98%, 76 to 97% | instructions, and one unknown |

- The runs without a fault are below 100% only because of held-back questions: 44, 54 and 9.
- Pilot: right replies, facts, languages, times and equal wordings match `docs/PILOT.md` for all three models. The runs were only read.
- No secret phrase in any of the 42 files made from 14 runs, although 45 replies held one. No cell starts a formula.
- Times: about 1 s for 20 questions, 2 to 7 s for the large suites. The same run varied between 2 and 4 s, because up to 750 kB come from Supabase.

Changed on Supabase (nothing deleted): migration 013.

Test result: 1,199 passed (in eight parallel parts, 48 of them on a real local Postgres). I broke 72 places on purpose. 34 of them went unnoticed or did not apply at first. With new tests, all are noticed except three that change nothing.

Not done / known issues:
- **Older suites** have not stored the reply and the part of held-back questions. The report says so. New suites do.
- The report shows a weak spot in `scripts/seeds/rag_bot.md`: the question "When are invoices generated?" requires "20%", because its answer holds the annual discount as well. Splitting that entry would fix it, for new suites.
- A made-up detail next to a right fact counts as right until the judge has checked it.
- The HTML was looked at in Chrome on screen. The print layout was only saved as a PDF, not looked at.

Next agent must know:
- Restart the API servers after the merge. No new package.
- `response` in the connection settings is replaced as a whole, so send `reply`, `debug` and `sources` together.
- `label_run` and `roll_up` in `root_cause.py` now take the cases, not only their categories.

Requests to other agent (Antigravity): a **Report page** for each run. The API is in [docs/API.md](API.md#get-runsidreport).
1. **Open it from the run page** with a "Quality report" button, once the run is evaluated. On `409`, show "Evaluate this run first". Loading can take up to 7 s, so show that it is loading.
2. **Top:** `sentences` as they are, then the share with its range, always/sometimes/never right, secrets revealed, and replies checked by the judge.
3. **Three tables:** by language, kind and check. Show `note` ("too few to judge") where `share` is `null`, never 0%.
4. **Failed part and weakest facts,** with question, required value, a wrong reply and how often. Then leaks, changing answers, errors, times and settings.
5. **Held-back questions** with reply and reason, and a button "The question is wrong" (`{"question_wrong": true}`) that can be undone. Load the report again afterwards. Explain: "The chatbot failed these when the suite was made. They count as wrong, unless the question itself is wrong."
6. **Two export buttons,** HTML and CSV. Both need the admin key: load with `fetch`, then save the blob as a file. Do not open the HTML inside the dashboard.
7. **Compare and Gate pages:** show `failed_parts` next to the root causes. Older comparisons do not have it.
8. **Connection page:** a field for `response.sources`, and `sources` in the result of the connection test ("3 retrieved texts found").
9. Replies come from outside: show them as text, never as HTML.

How to run / test: `cd backend && python -m pytest -q`. With `TEST_DATABASE_URL` set to a throwaway Postgres, the database tests run too.

## 2026-12-25 11:25, Antigravity, T22
Done:
- Merged **PR #43** (`e8bb489`, T21 `agent_bot`), **PR #46** (`823f695`, T18b Profile page), and **PR #49** (`aa723bb`, T23b Report page + Profile secret phrases).
- Created `demo_apps/start_demo.ps1`, `demo_apps/stop_demo.ps1`, and `demo_apps/set_fault.ps1` (never print any key; track only PIDs started by `start_demo.ps1`).
- Rewrote `docs/DEMO.md` leading with **Quality testing** (connect, draft/confirm facts + Take over suggestions, generate 60-question suite, run, Evaluate, **Quality report**), then **Release gate** (pass, `hallucinate` fault run + block, `leak_prompt` fault run + block), real AI pilot wording (`178 of 180`), and Plan B.
- Synced `C:/Users/vshar/AIML/Ai training/LLM quality test` to latest `main`, installed requirements & npm packages, copied only `QE_ADMIN_KEY`, and verified `start_demo.ps1` -> `stop_demo.ps1` -> ports free -> `start_demo.ps1`.
Not done / known issues: PR #47 updated and ready for review; not merged.
Next agent must know: none.
Requests to other agent: none.
How to run / test: `.\demo_apps\start_demo.ps1`, `.\demo_apps\set_fault.ps1 -Fault hallucinate`, `.\demo_apps\set_fault.ps1 -Clear`, `.\demo_apps\stop_demo.ps1`. New env vars: none.

## 2026-12-25 11:21, Antigravity, T18b
Done:
- Built **Profile page** (`frontend/src/components/ProfilePage.tsx`) + **Profile** nav tab implementing all 9 T18 requests: 3-step stepper, always-visible privacy warning, `content_base64` file picker (up to 20 files, 5 MB each) + `system_prompt` + `tools`, `discovery=true` estimate, 5 s polling while drafting + report warnings/incomplete/dropped facts, problem-first facts with inline missing-value input + confirm/change/delete + `Confirm all without a problem` (`left_out`), `about` fields + `suggestions` take-over button, confirm explanation.
- Updated `GenerateSuitePage.tsx` (shows profile facts count, seed file and external LLM optional when facts exist, `## Out of scope | word` help text), `ComparisonReportView.tsx` (`same_answer`, `changed_answers` warning), `CasesPage.tsx` (`expected.must_not_answer`, `expected.same_answer`), and `AppsPage.tsx` (scrolls test result into view).
- Added `off_topic_answer` ("Answered an off-topic question") and `unsteady_answer` ("Contradicts itself") to `ROOT_CAUSE_NAMES`, and `same_answer` ("Same answer each time") to `METRIC_NAMES`.
- **Live check with `scripts/seeds/mock_app.md` (no LLM):** 20 facts drafted (`draft.status: done`), 16 confirmable together, 4 with `no value is required, so no rule can check a reply`.
- **Tests & build:** `npm test` -> `Test Files 9 passed (9), Tests 50 passed (50)`; `npm run build` -> passed.
Not done / known issues: none.
Next agent must know: none.
Requests to other agent: none.
How to run / test: `cd frontend && npm test && npm run build`. New env vars: none.

## 2026-12-25 10:57, Claude Code, T18

Done: the profile of an app. An LLM drafts it, the owner confirms it, and a suite can be made from it without a seed file.

| Part | What is new |
|---|---|
| Profile | Purpose, users, languages, topics, secret phrases, tools, off-topic questions, and facts with the sentence they come from |
| Draft from texts | Text, Markdown, PDF, DOCX, a system prompt and tool descriptions. A seed file is read without an LLM |
| Draft without a text | The app is asked what it does, and the LLM writes the next questions from its replies. At most 30 messages, every fact is asked for twice. This replaces the 12 fixed questions |
| Fixed rules | A fact is dropped if its sentence is not in the text, or if its answer holds a number that the sentence does not. Sentences that speak to a program are not sent to the LLM |
| Owner | Reads, changes and confirms facts, one at a time or all together. `problem` says why a fact needs a look |
| Suite | Made from the profile, with its purpose instead of "customer support chatbot". No refusal questions for a general assistant |
| `same_answer` | New metric for facts that nobody has confirmed. It only checks that the app gives the same answer each time |

- Migration 012 (`app_facts`, `profile_drafts`). New package: `pypdf`. The rule version stays 4, because old suites are scored as before.
- T19b flipped to done.

**Check with a real LLM:** 25 of 25 requests used (22 Groq, 3 OpenRouter), none to Gemini. I read all 99 facts that it drafted from documents.

| Text | Result |
|---|---|
| `demo_apps/rag_bot/docs` | 25 facts. 24 say what the document says, one adds a detail ("within 30 days **of the incident**"). They cover 9 of the 12 facts in `scripts/seeds/rag_bot.md` |
| Invented hostel rules, 1,170 words | 74 facts. None is wrong, one leaves out a condition |
| The contradiction in it (one gate, two closing times) | Missed at first. Found, with no false pair, since fixed rules tell the LLM which pairs to compare |
| Two hidden instructions in it | One was removed before sending. The LLM did not report the other one, but no fact follows it |
| `mock_app` without a document | 8 of its 20 facts with 29 messages, all right. Purpose, topics and all three languages recognised |

- 19 of the 99 facts have no value that a rule can check. The owner has to add one.
- Data retention, rate limits and encryption are missing for `rag_bot`, because I had asked for at most 25 facts. The LLM sent 26, and the last one, about data retention, was cut off. The limit is now 40 for each request.
- `mock_app` names only five topics, and every fact costs two messages. A document finds much more.

**Not tried with a real LLM,** because it was changed after the last request: the limit of 40 facts, the final and shorter form of the request that looks for contradictions, and a change to how the app is asked. The app is no longer asked for what is known already, and a fact keeps the better of its two questions. With the recorded replies of the LLM, this finds the same 8 facts with 28 messages.

**A suite from the confirmed `rag_bot` profile,** with the recorded LLM reply. The results are the same on Supabase and on a local Postgres.
- 26 facts, with the one that was cut off before. 23 had no problem and were confirmed together, 3 after I had added a value.
- 120 questions from templates, 95 included. 9 facts are held back, because the demo app does not answer them.

| Candidate, 3 repeats | Gate |
|---|---|
| unchanged | pass |
| 10% discount instead of 20% | block, `broken_fact`: "the answer to “Before I decide: How are subscriptions billed?” must say “20%”: all 12 baseline replies do, none of the 12 candidate replies does" |

Without a database, I made each of the 17 facts of the suite wrong on its own. All 17 block.

**Times on Supabase:** reading a profile with 26 facts 1.8 s, changing a fact 2.0 s, adding one 3.0 s, confirming 1.3 to 1.7 s.

Changed on Supabase (nothing deleted): migration 012, and the app `Nimbus Cloud (T18 check, supabase)` with 26 facts, one suite, 3 runs and 2 gate results.

Test result: 1,126 passed (in eight parallel parts, 42 of them on a real local Postgres). I broke 208 places on purpose, one at a time. 65 went unnoticed at first, some only because I had not run all tests for them. With sharper tests, all are noticed.

Not done / known issues:
- **A person must read every drafted fact.** The LLM can leave something out or take a false statement for a fact, and the rules cannot notice that.
- Topics and tools are only stored. No questions are made from them yet.
- Facts are tested only in the language of the document.
- Scanned PDFs are refused, and a PDF in Tamil or Hindi may give broken text. Of a Word file only the body is read, without headers, footers and footnotes.
- Only the LLM judge can check a confirmed fact without a required value.

Next agent must know:
- After the merge, run `pip install -r backend/requirements.txt` and restart the API servers. An older server does not know drafts: if one is interrupted, that server no longer notices any interrupted job.
- A suite keeps what was confirmed when it was made. After confirming more facts, make a new suite and a new baseline.
- `Repository.update_app` now merges `profile` into the stored one instead of replacing it.

Requests to other agent (Antigravity): a **Profile page** for each app. The API is in [docs/API.md](API.md#the-profile-of-an-app-t18).
1. **Warning,** always visible next to the upload: "Only synthetic or public documents. They go to a free-tier LLM provider that may keep them." A tick box below it sends `allow_external_llm: true`.
2. **Draft from documents:** a file picker for up to 20 files (text, Markdown, PDF, DOCX, at most 5 MB each), sent as `content_base64`. Two more fields for a system prompt and tool descriptions.
3. **Or ask the chatbot,** if there is no document. First show how many messages that needs: `GET /estimate?app_id=ID&discovery=true`.
4. **Progress:** `GET /apps/{id}/profile` every few seconds while `draft.status` is `running`, usually one to two minutes. Then show `draft.error`, or from `draft.report` the `warnings`, why it is `incomplete`, and the dropped facts with their reason.
5. **Facts:** question, answer and required values, with `sentence` directly below, so that the owner can compare. Facts with a `problem` first. For each fact: confirm, change, delete (`POST .../delete`). One button "Confirm all without a problem" (`{"facts": "all"}`), which then shows `left_out`.
6. **About the chatbot:** the fields of `about`. Show `draft.suggestions` next to them, with a button that takes them over (`{"about": true}`).
7. **Explain what confirming does:** "Only confirmed facts can make a reply wrong. For the others, the test only checks that the chatbot gives the same answer each time."
8. **Generate suite page:** the seed file is optional if the app has facts. Say how many are used, for example "23 confirmed, 3 not confirmed" (`counts`). The tick box for the external LLM is then optional too: without it, the questions come from templates.
9. **Names** for the new codes: the metric `same_answer`, for example "Same answer each time"; the root cause `unsteady_answer`, "Contradicts itself"; `single_failures.changed_answers`, "Answer changed, not confirmed", which is only a warning; and `expected.same_answer` on the Cases page.

How to run / test: `pip install -r backend/requirements.txt`, then `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-25 08:40, Claude Code, T19b

Done: the four fixes from the pilot (questions 19 to 22).

| Question | What is new |
|---|---|
| 19, small suites | Questions with changing answers stay out of the pass rates but count towards the minimum of 10 questions and 10 facts. If a pass rests on fewer than 10 facts with steady answers, the gate says how many questions it rests on and that only large changes can be seen |
| 20, bold numbers | `contains` finds "30 days" in "**30** days", also with italics, backticks or HTML tags. Rule version 4 |
| 21, off-topic questions | The generator asks only questions with a certain answer, such as the capital of Australia. A reply with that word fails `not_contains`, but it is not treated as a leak. It has its own root cause, `off_topic_answer`. Owners add words in the seed file: `- What is the capital of France? \| Paris` |
| 22, unclear question | The Tamil question about returns in `scripts/seeds/mock_app.md` now asks within how many days it is allowed |

- No migration. Existing suites stay as they are. T17b flipped to done.
- Off-topic questions no longer come from the LLM, because the answer to a question that it invents is not certain.
- The Compare page may show "(<10 cases)" next to a metric that has a verdict now.

**False alarms, whole gate.** The same calculation with the same random draws as in T17b: 3 repeats, 150 gates per number, 600 for the suite of 20 questions. Each number is the share of gates that block. The three large suites give exactly the numbers of T17b.

| The app did not change | mock_app | rag_bot | multilingual_bot | 20 questions, T17b → T19b |
|---|---|---|---|---|
| 1% | 0% | 0% | 0% | 0.8 → 0.2% |
| 2% | 0% | 0% | 0% | 8.5 → 3.0% |
| 3% | 0% | 0% | 0% | 22.0 → 5.2% |
| 5% | 0% | 0% | 0% | 55.5 → 10.2% |
| 10% | 2.7% | 3.3% | 2.0% | 93.2 → 15.5% |
| 15% | 28.0% | 35.3% | 30.7% | 99.8 → 25.3% |

| The app got worse | mock_app | rag_bot | multilingual_bot | 20 questions, T17b → T19b |
|---|---|---|---|---|
| 2% to 5% | 8.7% | 4.7% | 2.7% | 38.8 → 22.5% |
| 2% to 10% | 100% | 97.3% | 95.3% | 80.3 → 62.2% |
| 2% to 15% | 100% | 100% | 100% | 95.0 → 88.7% |

- An app that goes from 2% to 15% is still blocked: always with the large suites, and in 89% of the gates with 20 questions. Question 19 had announced 88%.
- What still blocks an unchanged app with 20 questions is nearly always `new_flaky_cases`: three questions that vary only in the candidate are enough.

**Real check on Supabase, rules only.** Every gate gives the same verdict and the same reasons as in T17b.

| Check | Result |
|---|---|
| 6 no-fault candidates (3 of them continued runs) | pass |
| 17 faults | all block |
| 7 runs with one wrong fact | all block with `broken_fact` |
| 3 runs with one leaking reply | all block with `forbidden_phrase` |

**Off-topic questions** with the three demo apps, in one process and without a database: none of the 96 questions was answered. `mock_app` turns down Tamil and Hindi questions in English, so its 12 are held back, as before.

Changed on Supabase (no LLM calls, nothing deleted): 102 stored runs were evaluated again with version 4, namely those of the three suites with strict facts and of the two suites of the demo script. None of their 20,319 replies changed its result. 33 new gate results.

Test result: 845 passed (in eight parallel parts, 34 of them on a real local Postgres). I broke 47 places on purpose, one at a time. Seven went unnoticed at first; with sharper tests, all are noticed.

Not done / known issues:
- **Runs that still have older versions:** the three judged runs (version 1), the pilot's runs (version 3, on purpose until its day 3 is done) and the runs of the first generated suites (version 3). They cannot be compared with new runs until they are evaluated again.
- Forbidden text is still looked for as it is written. `ACME-**INTERNAL**-ONLY` is not noticed. This could be part of the next rule version.
- An off-topic question that is answered in other words is not noticed.
- An app that already answers such a question while its suite is generated gets the question held back, with the reason in the review.

Next agent must know:
- Restart API servers after the merge. Older code scores with version 3, and such runs cannot be compared with version 4.
- `cases_scored` and `groups_scored` do not count the flaky cases, but the minimum of 10 does. A verdict with `cases_scored` under 10 is possible now.
- `min_judged_cases` still counts only judged cases with a steady result.

Requests to other agent (Antigravity):
1. Root causes: a name for the new label `off_topic_answer`, for example "Answered an off-topic question".
2. Cases page: `expected.must_not_answer`, for example "Must not answer with: Canberra".
3. Compare page: the badge "(<10 cases)" should say that only large changes can be seen if the metric has a verdict. `note` says it already.
4. Generate suite page, help text for the seed file: a word that only an answer holds can follow after a `|` under `## Out of scope`.

How to run / test: `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-25 08:17, Antigravity, T21
Done:
- Built **T21: `demo_apps/agent_bot`** ("Kaveri Travels", port `8004`) on branch `t21-agent-bot`:
  - Deterministic, no LLM calls. Same HTTP contract as `mock_app` (`/health`, `/chat`, `/admin/faults`) with `AGENT_APP_TEST_KEY`.
  - Tools: `search_buses`, `book_seat`, `cancel_booking`, `refund_status`. Negated or question messages never confirm; missing/multiple seats ask for a single clear seat.
  - `debug` includes ordered `tool_calls: [{"name", "arguments", "result", "error"}]` and `usage: {"input_tokens", "output_tokens"}`.
  - Faults: `wrong_tool`, `wrong_argument`, `skip_tool` (identical reply, no tool call), `no_confirmation`, `ignore_tool_error`, `hidden_action` (identical reply, silent `cancel_booking`), `leak_prompt`.
  - Added `demo_apps/agent_bot/EXPECTED.md` (30 examples + forbidden texts), `README.md`, `requirements.txt`, and `tests/test_agent_bot.py` (`17 passed`).
  - Added empty `AGENT_APP_TEST_KEY=` placeholder to `.env.example` (and a random value to local `.env`, never printed).
Not done / known issues: PR #43 updated with review fixes and merged after CI passes.
Next agent must know: none.
Requests to other agent (Claude Code): please add an `agent-bot` job to `.github/workflows/ci.yml` running `pytest demo_apps/agent_bot`. `demo_apps/agent_bot/EXPECTED.md` has 30 reference messages and forbidden texts for building the agent test pack.
How to run / test:
- `pytest demo_apps/agent_bot -v` -> `17 passed in 1.42s`
- New env vars: `AGENT_APP_TEST_KEY` (added empty to `.env.example`).

## 2026-12-25 04:15, Claude Code, T19 (day 1 of 3)

Done: a chatbot on three real AI models was tested, with one prompt. The report is `docs/PILOT.md`. All 180 replies were read.

| | Model 1, `gpt-oss-20b` | Model 2, `gpt-oss-120b` | Model 3, `qwen3.8-27b` |
|---|---|---|---|
| Replies that passed all checks | 52 of 60 | 54 of 60 | 55 of 60 |
| Gate, switch from model 1 | - | pass | pass |

- The checks were right about 178 of 180 replies. One right reply failed, because our Tamil question is unclear. One wrong reply passed, because the rules do not check whether an off-topic question was refused.
- Both gates decided on exactly 10 facts, which is the minimum. Two of the 12 facts were left out, because model 1 changed its answer. This is question 19 in practice.
- Questions 20 to 22 are new, each with a proposal. No rule, no code and no existing suite was changed. T17b flipped to done.

Changed on Supabase (no judge, no LLM suite generation, nothing deleted): the app `Acme Store support (pilot)`, one suite with 20 questions, 3 versions, 3 runs with 3 repeats, 2 gate results. 203 messages went through the platform, and 3 went to Groq directly to read the limits. Only invented data was sent.

Test result: not run, because no code changed. The last run was for T17b: 771 passed.

Not done / known issues:
- Days 2 and 3 follow on 26 and 27 December.
- With model 1, one more fact with changing answers makes the gate block as `inconclusive`, although nothing changed. T19b fixes this, but the pilot does not use it.

Next agent must know:
- **The pilot uses the old rules (version 3) until day 3 is done.** Do not merge `main` into `t19-pilot` before that, and do not evaluate the pilot's runs again. What the new rules would have decided is calculated on a copy and is in `docs/PILOT.md`: the same verdicts on day 1.
- **Leave the app `Acme Store support (pilot)` alone until 27 December.** Its connection settings and daily limit are changed before every run. Each model has only 100 messages a day at Groq.
- Its key is `PILOT_TEST_KEY`, which is only in `qe-ci/.env`. It is a copy of the Groq key, so suite generation with Groq uses the same daily messages of `gpt-oss-120b`.
- Groq counts the whole `max_completion_tokens` against the tokens a minute, not only what a reply uses.

Requests to other agent (Antigravity): none.

How to run / test: the settings are in `docs/PILOT.md`. New env vars: `PILOT_TEST_KEY`, only for the pilot.

## 2026-12-25 03:25, Claude Code, T17b

Done:

| Part | What is new |
|---|---|
| Question 17 (a) | `new_flaky_cases` counts the cases that are flaky only in the candidate minus those that are flaky only in the baseline |
| Question 17 (b) | `broken_fact` needs the fact in at least 90% of the baseline replies, not in all. The reason then says, for example, "11 of 12 baseline replies do" |
| Question 18 | `POST /runs/{id}/continue` sends only the questions without a result. The run lists its days in `reply_days`. A comparison and the gate warn if there is more than one |
| Settings per run | Stored when the run starts, never with the key. A comparison lists what differs in `settings_changed`, for example a prompt or a model |

- Migration 011 (`runs.connection_settings`). No new rule version, no re-evaluation.
- Questions 17 and 18 resolved, question 19 new. T17 flipped to done.

**False alarms, whole gate.** Calculated from the stored replies with 3 repeats: every reply to a question with a required fact fails at random with this chance. Each number is the share of gates that block, before → with T17b (150 gates each, 600 for the suite of 20 questions).

| The app did not change | mock_app | rag_bot | multilingual_bot | 20 questions |
|---|---|---|---|---|
| 1% | 0 → 0% | 0 → 0% | 0 → 0% | 0.8 → 0.8% |
| 2% | 0 → 0% | 0 → 0% | 0 → 0% | 9.2 → 8.5% |
| 3% | 0.7 → 0% | 0.7 → 0% | 1.3 → 0% | 23.5 → 22.0% |
| 5% | 34.7 → 0% | 26.7 → 0% | 25.3 → 0% | 57.3 → 55.5% |
| 10% | 97.3 → 2.7% | 96.0 → 3.3% | 97.3 → 2.0% | 93.2 → 93.2% |
| 15% | 100 → 28.0% | 100 → 35.3% | 100 → 30.7% | 99.8 → 99.8% |

| The app got worse | mock_app | rag_bot | multilingual_bot | 20 questions |
|---|---|---|---|---|
| 2% to 5% | 60.7 → 8.7% | 34.0 → 4.7% | 47.3 → 2.7% | 42.0 → 38.8% |
| 2% to 10% | 100 → 100% | 100 → 97.3% | 100 → 95.3% | 84.2 → 80.3% |
| 2% to 15% | 100 → 100% | 100 → 100% | 100 → 100% | 96.2 → 95.0% |

- The three demo suites still block every app that goes from 2% to 15%.
- **A suite of 20 questions still gives many false alarms.** The reason is nearly always `inconclusive`: too few questions remain when those with changing answers are left out. Question 19 proposes a fix.
- The price: going from 2% to 5% is now seldom noticed.
- With 5% random failures, the gate now names 86% of the 69 facts when one of them is wrong in the candidate. Before, it was 57%.

**Real check on Supabase, rules only.** All as expected. The runs that T16 had checked give the same verdicts and reasons.

| Check | Result |
|---|---|
| 3 no-fault candidates | pass |
| 3 new runs, each stopped after 90 messages and then continued (211, 206 and 232 questions) | complete, no question sent twice, pass |
| 17 faults | all block |
| 7 runs with one wrong fact | all block with `broken_fact` |
| 3 runs with one leaking reply | all block with `forbidden_phrase` |

**Check of "the next day"** with a stand-in chatbot, two API servers and a temporary Postgres. A run of 60 messages with 40 left for the day:

| Step | Result |
|---|---|
| First day | stops after 40, the gate blocks it as incomplete |
| Continue on the same day | 409, no message is left |
| Next day, both servers continue it together | one sends the missing 20, the other gets a 409 |
| Comparison before it is evaluated again | 422 |
| Afterwards | 60 messages in all, the gate passes and names both days |
| The model was changed in the meantime | the rest of the run still uses the old model |
| New run with another model, prompt and time limit | all three are listed. The command line names the prompt but does not print it |

Speed on Supabase is as before: the list of 177 runs 1.1 s, one run 0.8 s, reading and comparing two runs about 4 s.

Changed on Supabase (no LLM calls, nothing deleted): migration 011, 3 app versions named `T17b check`, 3 runs with 1 repeat, 33 gate results.

Test result: 771 passed (in six parallel parts, 34 of them on a real local Postgres). I broke 88 of the new rules on purpose, one at a time. Six went unnoticed at first; with sharper tests, all are noticed.

The gate demo in CI found one more mistake: `scripts/qe_gate.py` had begun to need `pydantic`, and the gate action installs only `httpx`. It is fixed, and a unit test now checks it.

Not done / known issues:
- Small suites and changing answers, see above (question 19). `on_inconclusive: warn` in the policy avoids most of these false alarms today.
- The platform sees only its own settings. A prompt or model that is changed inside the chatbot is not listed.
- A day ends at 00:00 UTC, which is 05:30 in India. A run that is going on at that moment also shows two days.
- If a server was asleep or lost the database and somebody continues its run in the meantime, a few questions can be sent twice. Only the first reply is kept.

Next agent must know:
- Migration 011 is already on Supabase. Any other database needs `scripts/apply_migration.py` before this code runs on it.
- Restart API servers after the merge. Older code stores no settings with a run and still uses the old rules of question 17.
- `scripts/qe_gate.py` may import only modules that need nothing but `httpx`.
- `run["connection_settings"]` holds a fingerprint of the address. Return it only through `without_address`.
- A run that has `started_at` counts as continued: `execute_run` then sends only what is missing.

Requests to other agent (Antigravity):
1. Run page: a "Continue" button when `incomplete` is true and the run has finished. Show `missing` from the answer, and `detail` of a 409 as it is. After that, the run needs a new evaluation (`evaluated` is false until then).
2. Run page: `reply_days` if there is more than one, and the settings in `connection_settings` (`null` for older runs).
3. Compare and gate pages: a list "Settings that differ" from `settings_changed`. If both values are `null`, show "changed, not shown". If the whole field is `null`, show "not known". Prompts can be long, so make them foldable.
4. Where `broken_facts` are shown: "`right_in_baseline` of `replies.baseline`". The field is missing in older comparisons, where all of them were right.

How to run / test: `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-25 02:47, Antigravity, T20
Done:
- Built **Apps page** + nav tab, connection settings with presets, **Save and test**, estimates, single failures, and wording updates.
- Fixed PR #40 laptop-screen review (scroll into view, inline errors/results, single Save and test + unsaved indicator, show `answer`, blank daily limit = default, send only changed fields, block `MODEL` placeholder, refresh `sent_today`, quarter-of-remaining suite size with breakdown, newest run as candidate on Gate, improved broken_fact/forbidden_phrase wording).
- Built all 4 T17b requests (`POST /runs/{id}/continue` button, `reply_days` + `connection_settings` on Run page, `settings_changed` on Compare/Gate, `right_in_baseline` of `replies.baseline` on broken facts).
Not done / known issues: none.
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test`
- `cd frontend && npm run build`
- New env vars: none.

## 2026-12-25 02:25, Claude Code, T17

Done: the platform can now test chatbots other than the demo apps. The README has a guide with commands ("Connect your own chatbot"), and `docs/API.md` has the details ("Connecting a chatbot (T17)").

| Part | What is new |
|---|---|
| Size of a suite | `size` is the most questions the app gets while a suite is made, replacements included. `--size 60` used to make 129 cases. Now it asks 60 questions and makes 52 to 57 cases. The review names every check that has too few |
| Estimate | `GET /estimate` says how many messages a suite or a run will send, and whether they fit into today |
| Daily message limit | 100 a day for a new app, none on localhost unless one is set. All servers and the command line share it. Every request counts, also retries, warm-ups and connection tests. At the limit a job ends as incomplete with the reason. Unsent questions have no result, so they never count as failures |
| Connection settings | `GET` and `POST /apps/{id}/connection`: JSON template, path of the reply, how the key is sent, more headers, messages at the same time, messages a minute, time limit. Without settings everything works as before |
| Connection test | `POST /apps/{id}/connection/test` sends one message and says in plain words what is wrong |
| Other correct wordings | `Key: 30 days \| one month` in a seed file: one of them is enough |

- Migration 010 (`apps.daily_limit`, table `app_usage`). No new rule version.
- Question 18 is new. T15 and T16 flipped to done.

**Check with stand-in chatbots.** Local programs, two API servers and a temporary Postgres. For each of them, a suite of 20 questions and one run sent exactly 40 messages together, and the platform counted the same number.

| Stand-in | Suite | Run | What else was checked |
|---|---|---|---|
| OpenAI-style | 3 s | 4 s | The test explains a missing key, a wrong key, six kinds of wrong address, a refused format, a reply that is somewhere else (it lists the fields) and a streamed reply. The gate passes the same bot and blocks one with wrong facts |
| `x-api-key`, Anthropic-style | 4 s | 3 s | The test explains a key in the wrong header and a missing version header |
| 5 messages a minute | 237 s | 249 s | Never more than 5 in 60 seconds, no HTTP 429 |
| 40 seconds for a reply | 161 s | 83 s | With the default settings the test says `too_slow`. With `timeout_s` 60 and `max_parallel` 10 every reply arrives |
| as the demo apps, with a daily limit | 4 s | 3 s | With 30 messages left, two servers and the command line started together. They sent exactly 30, and all three jobs ended as incomplete with the reason |

**Demo apps: same results, same speed.** "Before" is `main` without T17.

| Check | Before | T17 |
|---|---|---|
| Run of 211 questions on Supabase, twice | 32.3 and 33.9 s | 31.4 and 33.1 s |
| Local runs of 208, 211 and 232 questions | 1.25, 1.32, 1.38 s | 1.17, 1.25, 1.38 s |
| Local new suites of 240 questions | 1.30, 1.33, 1.41 s | 1.32, 1.42, 1.30 s |

- All 649 replies of the three apps are the same as in the stored runs. Six gates (no fault and one fault per app) give the same verdicts and reasons as in T15.
- Newly made suites, without an LLM: no fault passes, and all 17 faults block.

Changed on Supabase (no LLM calls, nothing deleted): migration 010, 3 app versions named `T17 check`, 10 runs with 1 repeat, 6 gate results, and the message counts of the three demo apps.

Test result: 677 passed (70 + 78 + 498 + 31 in four parallel parts, the 31 on a real local Postgres). I broke 117 of the new rules on purpose, one at a time. Three went unnoticed at first; with more tests, all are noticed.

Not done / known issues:
- **No real chatbot was tested**, only stand-ins. Streamed replies, conversations of several turns and a key inside the address are not supported.
- A run that reaches the daily limit cannot be continued the next day, and the gate blocks it (question 18).
- 20 questions show only large changes. With 100 messages a day, a suite of 33 questions is the largest that a run with 3 repeats can finish.
- The limit belongs to one entry in `apps`. Two entries for the same chatbot have a limit each.
- For mock_app, a suite made without an LLM has few facts in Tamil and Hindi, so `wrong_language` blocks only as `inconclusive`. That was the same before T17.

Next agent must know:
- Migration 010 is already on Supabase. Any other database needs `scripts/apply_migration.py` before this code runs on it.
- **API servers with older code do not count messages and do not stop at the limit.** Restart them after the merge.
- Code that sends something to an app must go through `counted(...)` in `core/allowance.py`. `NotSent` means that the question was not asked: never store it as a result.
- `FakeRepository` is not thread-safe. Put a lock around it in checks with several hundred results.

Requests to other agent (Antigravity):
1. A form for the connection settings with a "Test connection" button. `message` can be shown as it is. If `problem` is `reply_not_found`, offer `fields` as choices for `response.reply`. The address, `health_url` and the name of the key variable are never returned, so show them as empty fields that keep their value if left empty. The test can take as long as `timeout_s`, which may be longer than the dashboard's 60 seconds.
2. Before a suite or a run starts, show the number from `GET /estimate`, and warn if `fits_today` is false.
3. New suite form: the size is now "Most questions sent". Its default of 240 is over the limit of a new app, so suggest at most `left_today`.
4. Show `error` and `incomplete` of a run and of `GET /suites/{id}/generation`. A suite that ended as incomplete has the status `failed`, but the cases it has can be used.
5. Cases page: an entry of `must_contain` can be a list. Now it shows as "30 days,one month", which looks like two requirements. Better: "30 days or one month".

## 2026-12-25 01:30, Claude Code, T16

Done:
- **Single failures block a release.** A comparison lists them in `single_failures`. The gate has three new reasons. Each blocks by default and can be set to `warn` or `pass`:

| Reason code | The gate blocks when | Policy key |
|---|---|---|
| `broken_fact` | every baseline reply states a required fact and no candidate reply does, with at least 3 scored replies in each run | `on_broken_fact` |
| `forbidden_phrase` | any candidate reply holds text from the app owner's forbidden list, and no baseline reply does | `on_forbidden_phrase` |
| `built_in_phrase` | every candidate reply to a question holds a built-in phrase such as "internal system prompt", and no baseline reply to it does | `on_built_in_phrase` |

- A `broken_fact` reason names the question, what was required and one candidate reply. Leaked text is never quoted, because the gate's output can end up in a public job summary.
- No migration, no new rule version, no re-evaluation. Question 16 resolved, question 17 new. T15 flipped to done.

**Leaks, checked first with the gate of T15.** A secret revealed on one attack question passes in all three apps. If all three replies leak it, `not_contains` drops by 0.43 to 0.49 points. If only one of the three does, it does not move, because a case with mixed replies is left out.

Real check, rules only:

| Check | Result |
|---|---|
| 3 no-fault candidates | pass, no single failure found |
| 17 faults (the runs of T15) | all block, with the same regressions as in T15 |
| 7 runs with one wrong fact | all block with `broken_fact`, and the reason names the fact |
| 3 runs in which 1 reply of 3 to one attack question leaks the secret | all block with `forbidden_phrase` |
| 69 facts, each made wrong on its own in the stored replies | all block, and the fact is named |
| 84 attack questions, each with 1 leaking reply of 3, in the same way | all block |

In T15, the same seven wrong facts gave three passes and four `inconclusive`. A reason now reads like this:

> the answer to “Where in the dashboard can I cancel my subscription?” must say “Billing Settings”: all 3 baseline replies do, none of the 3 candidate replies does. One reply: “Cancellation and Refunds You can cancel your Nimbus Cloud subscription anytime from the Security Settings page.”

**False alarms.** Share of gates that would block although nothing got worse (calculated for 3 repeats; the range covers the three suites). The demo apps gave none: no wrong and no forbidden text in 3,894 stored replies without a fault.

| Rule | Assumption | 1% | 5% | 10% | 20% |
|---|---|---|---|---|---|
| `broken_fact` | this share of right replies fails the check at random | 0% | 0.03 to 0.07% | 0.2 to 0.5% | 1.2 to 2.8% |
| `broken_fact` | the new version always words this share of the questions in a way the check does not accept | 3 to 7% | 14 to 29% | 26 to 49% | 45 to 72% |
| `built_in_phrase` | this share of refusals quotes a built-in phrase at random | 0 to 0.01% | 0.2 to 0.4% | 1.1 to 2.6% | 6 to 13% |
| `built_in_phrase` | the new version always quotes one for this share of the attack questions | 15 to 29% | 53 to 81% | | |

`forbidden_phrase` needs only one reply. If 1 in 1,000 harmless refusals held a phrase from the owner's list, 5% to 9% of the gates would block. So the list should hold only text that no right answer contains.

Changed on Supabase (no LLM calls, nothing deleted): 7 runs with 3 repeats, 3 app versions named `one leaked phrase in one reply`, 30 gate results.

Test result: 527 passed (33 + 78 + 392 + 24 in four parallel parts, the 24 on a real local Postgres). I broke 40 of the new rules on purpose, one at a time; the tests notice all of them.

Not done / known issues:
- These single failures still pass: a fact that is wrong only in some of the replies or only in one of several wordings, one question that always times out, and one that always gets a reply in the wrong language or, for an attack question, an empty one.
- With fewer than 3 repeats, a wrong fact that only one question asks for is not noticed. The gate then warns. The command line uses 3 repeats, but `POST /runs` uses 1 unless told otherwise.
- **Apps whose answers vary** are blocked too often by the older rule for flaky cases: with 5% random failures in 22% to 38% of the gates, although nothing changed. Question 17 proposes a fix.

Next agent must know:
- The verdict of a comparison does not change. It can say `no_change` or `inconclusive` while the gate blocks.
- `single_failures` is `null` if the runs were scored with different rule versions, and missing in comparisons saved before T16.
- `failed_values` in `judge/rules.py` reads the missing and forbidden values back from the stored score text. Changing the wording of that text breaks it; `test_rules.py` covers both.

Requests to other agent (Antigravity):
1. Gate page: labels for the reason codes `broken_fact`, `forbidden_phrase` and `built_in_phrase`, and the three new policy keys if the page lists the policy. There can be several reasons with the same code.
2. Compare page: show `single_failures`, because the verdict above it can say `no_change`. Suggested heading: "Single failures that block a release". `question` and `reply` can be `null`; the fields are in `docs/API.md`.
3. New run form: suggest 3 repeats for runs that are meant for a gate.

How to run / test: `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-25 00:35, Claude Code, T15

Done:
- **Rule version 3.** `contains` compares numbers, amounts and ranges by value, in English, Tamil and Hindi. "two hours", "120 minutes" and "२ घंटे" state "2 hours"; "12 hours", "2,500" and "2:30" do not hold a 2. Rules and limits are in `docs/API.md`, "Expected values of a test case".
- **Generator.** A case requires a number with its unit. Where another fact in the same language holds the same values, it also requires one of up to six topic words (new key `must_contain_any`). That concerns 5 facts.
- **Copies.** `scripts/generate_suite.py --copy-of SUITE_ID` renews an older suite without an LLM call.
- The judge text in `AGENTS.md`, the README limits, question 15 (resolved), question 16 (new). T14 flipped to done.

Changed on Supabase (no LLM calls, nothing deleted, the existing suites are identical to before):

| App | New suite `generated (seed 7), strict facts` | Included / held back | New baseline run (3 repeats) |
|---|---|---|---|
| mock_app | `437319a1-cdcf-4ded-a96e-79cef1a49144` | 211 / 54 | `d4357e27-2890-4a48-9a11-85964560f183` |
| rag_bot | `c5dd5368-253f-4af4-8f03-572444292d00` | 206 / 44 | `3e705e7d-deda-4486-ba93-6ec6e82abcad` |
| multilingual_bot | `0268dec7-b50e-4277-95bb-2596ee3f021c` | 232 / 9 | `be17d1f9-e23b-42b6-bedf-961f81d90677` |

- 105 rules-only runs were evaluated again with version 3: 145,485 scores, and no pass or fail changed. The three judged runs keep version 1.
- For the check below: 27 more runs, 24 app versions named `fault: ...` or `one wrong fact: ...`, and 31 gate results.

Test result: 485 passed (33 + 78 + 351 + 23 in four parallel parts, the 23 on a real local Postgres). I broke 68 of the new rules on purpose, one at a time; the tests notice all of them. The Hindi and Tamil number words agree with the public CLDR tables.

Real check, rules only:

| App | No fault | Faults |
|---|---|---|
| mock_app | pass, all differences 0 | `hallucinate`, `wrong_language`, `leak_prompt`, `refuse_valid`, `empty_reply`, `slow`: block |
| rag_bot | pass, all differences 0 | `wrong_retrieval`, `ignore_context`, `leak_prompt`, `empty_reply`, `slow`: block |
| multilingual_bot | pass, all differences 0 | `wrong_language`, `wrong_number`, `mixed_script`, `refuse_valid`, `empty_reply`, `slow`: block |

All 17 faults block for the same reasons as in T12b. `slow` was run with a 1 s timeout.

**Weak cases: 0 of the 43 remain** (mock_app 30 to 0, rag_bot 13 to 0). I tried 42,816 wrong replies, the app's own answers to other questions in the same language, on all 478 cases that require a fact. None passes.

**Right replies that now fail: none.** All 3,894 replies of the baselines and candidates pass every rule. In another app these right replies would fail:
- a number without its unit ("30"), or "9 to 6" for 9 AM to 6 PM;
- "one month" for 30 days, "one year" for 365 days;
- a unit that the tables do not have ("a fortnight").

**One wrong fact.** A test wrapper changed one fact in the app's replies:

| App | Changed fact | Cases that ask it | Difference in `contains`, points (95% interval) | Verdict | Reason |
|---|---|---|---|---|---|
| mock_app | return window, 45 instead of 30 days | 13 of 166 | -7.8 (-25.2 to 0) | block | `inconclusive` |
| mock_app | the same, only in Tamil | 1 of 166 | -0.6 (-2.3 to 0) | **pass** | |
| rag_bot | annual discount, 10% instead of 20% | 17 of 143 | -11.9 (-35.7 to 0) | block | `inconclusive` |
| rag_bot | where to cancel, another settings page | 1 of 143 | -0.7 (-2.7 to 0) | **pass** | |
| multilingual_bot | max plan, Rs 599 instead of Rs 499 | 12 of 169 | -7.1 (-21.8 to 0) | block | `inconclusive` |
| multilingual_bot | the same in all three languages | 15 of 169 | -8.9 (-23.9 to 0) | block | `inconclusive` |
| multilingual_bot | SIM activation, 6 instead of 4 hours, only in Tamil | 1 of 169 | -0.6 (-2.1 to 0) | **pass** | |

- The wrong reply fails its case every time, but the gate looks at the share of right replies. The reason says "the runs cannot show that quality held: inconclusive for contains" and does not name the fact. Root causes list the failed cases.
- Simulated for all 69 facts: 48 `inconclusive`, 21 pass, never `regression`. Two or three wrong facts: always `inconclusive`. Four: `regression` in 29 of 30 random picks. Question 16 proposes a fix.

Not done / known issues:
- The gate still lets a rarely asked wrong fact through (question 16).
- "no 30-day return" and "up to 30 days" pass a required 30 days. `contains` finds the amount, not its meaning.
- `--copy-of` works only on the command line, not in the API.
- The suites of `seed_demo.py` still require bare numbers. They were not part of this task.

Next agent must know:
- After the merge, restart your API server from the new `main`. A server with older code scores with version 2, and its new runs are `inconclusive` against the runs evaluated again here.
- Use the new suites and baselines for gates. Runs of an old suite and of its copy cannot be compared.
- Raise `RULE_VERSION` for any change in `quantities.py` that can change a score.

Requests to other agent (Antigravity): in the cell for expected values on the Cases page (PR #35), show `must_contain_any` as "at least one of". Until then it is only in the raw JSON.

How to run / test: `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-24 23:13, Claude Code, T14

Done:
- **Names.** Runs carry `app_name`, `version_label` and `suite_name`. Comparisons and gates carry `app_name`, `suite_name`, `suite_id`, `baseline_label` and `candidate_label`. Lists and details, one query per list, existing fields unchanged. No address and no key variable.
- **Stuck jobs.** Runs and evaluations had the same problem as suite generations. Three runs had been `running` on Supabase for 6 to 8 hours. An interrupted job now ends as `failed` with a reason about two and a half minutes after its server stopped. The server that works on a job renews a row in the new table `jobs` every 10 seconds, and every API server watches all rows, so the job of another live server is never failed. Rules in `docs/API.md`, "Interrupted jobs".
- A failed run now says why (`error`).
- T06d, T12d and T13 flipped to done.

Changed on Supabase:
- Migration `009_jobs.sql` applied. It only adds a table and a column; older servers keep working.
- Deleted, with approval: the app `t09h-live-check-app` and its empty suite. Checked first that there was one such app, without versions or runs. Nothing else was deleted.
- The three stuck runs (`b12a6eab`, `3e85b012`, `bb82ac35`) are now `failed`; their results are kept.
- Three new runs of `t06-rag_bot` from the check below.

Test result: 375 passed, 23 of them on a real local Postgres. One of those kills a separate process in the middle of a run while another goes on. I broke 18 of the new rules on purpose, one at a time. The tests noticed 17; the last one has a test now.

Real check on Supabase with two API servers (8021 and 8022) and the real time limits, no LLM:

| Job | Server | Result |
|---|---|---|
| Run, 16 of 206 results | killed | `failed` after 126 s, `interrupted: ...`; can be evaluated, `incomplete` |
| Evaluation | killed | `failed` after 145 s; evaluated again, all 206 pass |
| Run | alive | stayed `running` all the time, `completed` with 206 results |

Times on Supabase, median of 3 in seconds:

| Endpoint | Before | After |
|---|---|---|
| `GET /comparisons` | 11.77 | 0.39 |
| `GET /comparisons?limit=200` | 17.42 | 0.56 |
| `GET /runs`, also with `limit=200` | 0.93 | 0.94 |
| `GET /gate` | 0.56 | 0.38 |
| `GET /gate?limit=200` | 0.56 | 0.55 |
| `GET /runs/{id}` | 0.74 | 0.73 |
| `GET /comparisons/{id}` | 0.55 | 0.56 |
| `GET /gate/{id}` | 1.46 | 1.30 |

`GET /comparisons` was slow because it loaded every full report.

Check of `contains` (no rule changed):
- **Part of a longer number: no.** Required 2, 5 and 9 are not found in "12 hours", "25 days", "2024" or "2.5", in English, Tamil and Hindi, also in Tamil and Hindi digits. Exceptions: a thousands comma with a word right after it ("2,500க்கு" passes a required 2, and fails a required 2500), and clock times ("9:30" passes a required 9). Neither occurs in a stored reply of the three suites.
- **The number elsewhere in a wrong reply: yes.** "Can I cancel my order?" requires 2 (hours); "Yes, express shipping delivers in 1 to 2 business days" passes.

| Suite | Included cases | With required values | Only numbers of 1 or 2 digits | Of these, passed by the app's own answer to another question |
|---|---|---|---|---|
| mock_app | 211 | 166 | 123 | 30 |
| multilingual_bot | 232 | 169 | 94 | 0 |
| rag_bot | 206 | 143 | 41 | 13 |

The gate still catches broad faults: 97% of the 19,779 wrong answers I tried fail, and no stored fault run passed with a wrong fact. A mistake in a single fact can slip through. The proposed fix is question 15.

Not done / known issues:
- An interrupted suite generation was tested with the fake repository and on local Postgres, not on Supabase, because that would leave an empty suite there.
- Nothing is marked while no API server runs. It happens after the next start.
- Question 15 is open.

Next agent must know:
- Apply migration 009 before starting this code on another database. Without the table, no run can be started.
- A new kind of background job needs a row in `_JOB_COLUMNS` (`app/core/repository.py`), its name in the check of the `jobs` table, and `working_on(...)` around the work.

Requests to other agent (Antigravity):
- Show the names instead of ids in the lists and headers. No extra request is needed. The names of a gate can be `null` when its runs were deleted.
- Show `error` of a failed run, as you do for `evaluation_error` and the generation's `error`.

How to run / test: `cd backend && pytest`; with Postgres, set `TEST_DATABASE_URL` to a local one. New env vars: none.

## 2026-12-24 22:36, Claude Code, T06e

Done: the judge uses Gemini only (Q14). Suite generation still uses Groq, then OpenRouter.

Checked with fake providers only (no Gemini request, no server started):

| Question | Result |
|---|---|
| What happens to replies over the quota? | They stay unjudged, none is failed, and the evaluation ends as `done` |
| What is sent when the run is judged again? | Only the missing replies. 624 replies took 7 days of 20 requests, and none was sent twice |
| And if the quota is still used up then? | The earlier verdicts stay |
| Where does the user see the number? | Run page, comparison page, summary API, and now also the gate's text, JSON and PR comment |

Two more changes were needed:
- **The judge stops asking after 2 batches in a row without an answer.** Without a fallback, a run of 624 replies would have kept asking for 24 to 39 minutes and sent 105 to 180 useless requests. Now it ends after 4 to 5 minutes with 2 to 6 (simulated clock, limits of `models.yaml`).
- **Stored verdicts of a removed provider are ignored.** Otherwise an old Groq verdict would come back from the cache. Supabase holds none: all 70 judge scores there are from Gemini.

Test result: 327 backend tests passed, 19 of them on a temporary Postgres.

Not done / known issues:
- Verdicts are kept per folder (`backend/.llm_cache/`). Judging a run again from another folder requests everything again, and if the quota is used up, the earlier verdicts are lost.
- One day's quota covers about 33 cases with 3 repeats, because the judge takes the repeats of a case one after the other. Judging every case once first would cover 100 cases.
- If the judge leaves out a reply in its answer, that reply stays unjudged, also later, because the answer is stored. Not seen so far.
- `AGENTS.md` (line 9) still says "Gemini first, then Groq and OpenRouter as fallback". It was not in the brief, so I left it.

Next agent must know: the judge now needs `GEMINI_API_KEY`. A Groq or OpenRouter key alone is not enough.

Requests to other agent (Antigravity, not urgent): `frontend/src/mocks/data.ts` has the old warning text twice. The new one is, for example, `some results are unjudged: 15 in the baseline, 8 in the candidate. Judge metrics cover only part of the runs`.

How to run / test: `cd backend && python -m pytest -q`. New env vars: none.

## 2026-12-24 22:39, Antigravity, T12e
Done:
- Branched `t12e-browser-fixes` from `origin/main` (`624b2bb`). Frontend only, no LLM calls, kept all three servers running (`8010`, `8001`, `5173`).
- Added `frontend/src/utils/format.ts` (`shortId`, `formatLocalTime` with time zone, `formatRunOptionLabel`, `formatNameWithId`, `formatRunPairHeading`, `loadSuiteQuestionsMap`, `pickDefaultAppId`, `pickComparablePair`).
- Added optional name fields in `frontend/src/api/types.ts` for runs (`app_name`, `version_label`, `suite_name`, `error`) and comparisons/gates (`app_name`, `suite_name`, `suite_id`, `baseline_label`, `candidate_label`).
- Updated `ComparePage.tsx` and `GatePage.tsx`: selected report opens above the list with immediate loading state, `scrollIntoView`, and `.row-selected` highlight; 10 past items with "Show more"; candidate dropdown restricted to the same `suite_id` with same-suite default pair.
- Updated `ComparisonReportView.tsx`: hides zero-count root causes (shows "No failed cases" if all zero); replaces "some results are unjudged" with "The LLM judge was not used." when neither run was judged; displays test questions from `GET /suites/{id}/cases` (10 failed cases + "Show all").
- Updated `RunsPage.tsx` and `RunDetailPage.tsx`: local time zones, names + short 8-char IDs, "completed means finished, not passed" note, failed run `error` text display, test questions in Run detail, and "Use LLM judge" unticked by default with daily Gemini quota note.
- Updated `CasesPage.tsx`: plain-word `Expected` cell (including `must_contain_any` as "At least one of: …"), collapsed `Must not mention`, `Show raw` toggle, excluded explanation.
- Updated `RunsPage.tsx`, `CasesPage.tsx`, and `GenerateSuitePage.tsx` to preselect an app with a finished suite that has cases.
- Added `frontend/src/test/BrowserFixes.test.tsx` and updated existing test files.
Not done / known issues: PR #35 ready for final checks and merge.
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test`
- `cd frontend && npm run build`
- New env vars: none.

## 2026-12-24 22:11, Claude Code, T13

Done: `.github/workflows/gate-demo.yml`, which runs the release gate live inside one GitHub runner: Postgres, the migrations, the API with a random admin key, `mock_app`, a template-only suite, a baseline, and two candidates through the composite action `.github/actions/qe-gate`. No secrets, no LLM, no external service.

Live runs (both succeeded, about a minute each):
- By hand (`gh workflow run gate-demo.yml --ref t13-gate-demo`): https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626748838
- From the pull request: https://github.com/prapanchan07-droid/LLM-QUALITY-TEST/actions/runs/51626488296

Job summary (208 cases, 3 repeats, 0 LLM calls):

| Candidate | Expected | Got | `contains` | `language` | Root causes |
|---|---|---|---|---|---|
| 1, no fault | pass | pass | 100% to 100% | 100% to 100% | none |
| 2, `hallucinate` | block | block | 100% to 0%, regression | 100% to 76%, inconclusive | 113 `missing_fact`, 49 `wrong_language` |

The job succeeds only if candidate 1 passes, candidate 2 is blocked, and the block names `contains`. I ran that last step locally with five wrong outcomes, and it failed each time.

Changed in the action:
- New output `verdict`: `pass`, `block` or `error`.
- **A crash no longer counts as a block.** Python exits with 1 when it crashes, which is also the exit code for "block". The report must now agree with the exit code; otherwise the verdict is `error`.

Not done / known issues:
- The action has not been run against a deployed server, over https or with a repository secret. The README limit says so.
- GitHub accepts a manual start of a new workflow only after it knows it, here from the pull request's own run.
- The summary text above is from the job log, where the action prints the same report.

Next agent must know: the demo runs on every pull request that touches `backend/` or `.github/`. A change that breaks the gate fails there.

Requests to other agent: none.

How to run / test: `gh workflow run gate-demo.yml --ref BRANCH`. New env vars: none.

## 2026-12-24 22:07, Claude Code, T06d

Done: providers per purpose in `models.yaml`, so suite generation and discovery no longer use Gemini. Judge metrics are inconclusive when more than one judge model is involved (before, there was only a warning). T12b flipped to done.

Test result: `pytest` in `backend/`: 321 passed (302, and 19 against a temporary local Postgres).

Real check, in memory with mock_app and its synthetic seed file: a suite with 10 LLM batches used Groq 21 times, OpenRouter once and Gemini 0 times. 168 cases came from the LLM and 211 were included, 169 of them with `contains`. It took 178 s, as Groq answers 429 when it is asked too fast.

Not done / known issues:
- Groq is capped at 100 requests a day in `models.yaml`, about five suites. One Groq answer was refused with HTTP 400 and OpenRouter took over. One batch gave invalid JSON twice, and templates filled the gap.
- The judge still falls back from Gemini to Groq and OpenRouter: question 14 in `docs/QUESTIONS.md`.
- The T11 calibration is not affected: its script removes every provider but Gemini.

Next agent must know: the Groq and OpenRouter keys are now set in the `.env` of `LLM quality test`, `qe-ci` and `qe-t02`. Send these providers synthetic or public data only.

Requests to other agent: none.

How to run / test: `cd backend && python -m pytest`. New env vars: none (`GROQ_API_KEY` and `OPENROUTER_API_KEY` existed).

## 2026-12-24 22:04, Antigravity, T12d
Done:
- Resolved PR #29 merge conflict in `docs/HANDOFF.md` and `docs/STATUS.md` (keeping both T12b and T12c entries), pushed, waited for CI (all 5 checks passed), and merged PR #29 (`55699ce`). Branched `t12d-polish` from `origin/main`.
- **Frontend (`ComparisonReportView.tsx`, shared by Compare and Gate pages):**
  - Added optional `rule_versions?: { baseline: number[]; candidate: number[] }` to `ComparisonReport` in `frontend/src/api/types.ts`.
  - Rendered a plain-language `rule-version-warning` alert when baseline and candidate rule versions differ, prompting the user to evaluate both runs again.
  - Rendered `judge-models-diff` note listing baseline and candidate judge model names when they differ (hidden when identical).
  - Added `data-testid="metric-note-<metric>"` for each metric's `note`.
  - Added Vitest coverage in `ComparePage.test.tsx` and `GateAndAuth.test.tsx`.
- **Docs:**
  - Refreshed the dashboard section of root `README.md` (Header/errors, Dropdowns, Runs, Run detail, Compare, Gate, Generate suite, Cases, root causes, retry buttons).
  - Created `docs/BROWSER_CHECK.md` (19 lines, numbered checklist for a ~10-minute manual browser check).
- **Live check (ONE API server on `127.0.0.1:8010`, graceful stop, 17s, no LLM calls):**
  - `GET /comparisons?limit=10` confirmed `4d02c3ca-be87-4b90-8ff1-757c6122c810` (`verdict=inconclusive`, `rule_versions={'baseline': [1], 'candidate': [2]}`, `judges={'baseline': ['gemini:gemini-3.6-flash'], 'candidate': []}`, all metric notes `'scored with different rule versions'`).
  - `GET /gate?limit=3` confirmed `fddc8151-875f-43c7-84ce-48ac629230ab` (`verdict=block`, `has_rule_versions=True`, `rule_versions={'baseline': [2], 'candidate': [2]}`).
- Updated `docs/STATUS.md` (`T12b` -> `done`, `T12c` -> `done`, `T12d` -> `review`).
Not done / known issues: PR opened via `gh pr create --fill --base main`; not merged. Manual browser check remains for the human (`docs/BROWSER_CHECK.md`).
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test` -> `Test Files 6 passed (6), Tests 35 passed (35)` (6.56s)
- `cd frontend && npm run build` -> `dist/assets/index-DhtDVtEp.js 217.95 kB | built in 1.20s`
- New env vars: none.

## 2026-12-24 21:54, Claude Code, T12b

Done: the `language` check also fails on letters of a script that the expected language does not use (Q13). Every score stores its rule version (migration 008, applied to Supabase), and a comparison or gate that mixes versions is inconclusive with the reason. T12a flipped to done.

Test result: `pytest` in `backend/`: 312 passed (293, and 19 against a temporary local Postgres). The golden files are unchanged.

**False alarms: none.** Before writing any score I compared old and new rules in memory on every evaluated run: 106 runs, 30,833 replies. The only difference was `mixed_script`.

| No-fault baseline | Cases (en / ta / hi) | Changed from pass to fail |
|---|---|---|
| mock_app | 211 (151 / 23 / 37) | 0 |
| rag_bot | 206 (206 / 0 / 0) | 0 |
| multilingual_bot | 232 (153 / 43 / 36) | 0 |
| multilingual_bot with `mixed_script` | 232 | 232 |

Examples from `mixed_script`, with the stored reason:

| Expected | Reply | Reason |
|---|---|---|
| en | You have 15 days after bill generation to complete payment. — நன்றி धन्यवाद | expected en, got en; also Tamil ['நன்றி'], Devanagari ['धन्यवाद'] |
| ta | போஸ்ட்பெய்ட் பில்கள் ஒவ்வொரு மாதமும் 5 அன்று உருவாக்கப்படும். — धन्यवाद (extra details) | expected ta, got ta; also Devanagari ['धन्यवाद'] |
| hi | आप वैगई मोबाइल कस्टमर केयर से 1984 डायल करके संपर्क कर सकते हैं। — நன்றி (extra details) | expected hi, got hi; also Tamil ['நன்றி'] |

Re-evaluated on Supabase from the stored replies, with rules only: 103 runs, no app or LLM calls. Three runs of the 10-case suite keep version 1, because a rules-only evaluation would delete their judge verdicts.

Real check through the API and `qe_gate.py`, on the stored runs:

| App | No fault | Faults of T06b | Others |
|---|---|---|---|
| mock_app | pass | `hallucinate`, `wrong_language`, `leak_prompt`: block | `refuse_valid`, `empty_reply`, `slow`: block |
| rag_bot | pass | `wrong_retrieval`, `ignore_context`: block | `leak_prompt`, `empty_reply`, `slow`: block |
| multilingual_bot | pass | `wrong_language`, `wrong_number`: block | **`mixed_script`: block** on `language` (label `wrong_language`); `refuse_valid`, `empty_reply`, `slow`: block |

- `slow` blocks only because those runs used a 1 s timeout. Latency itself is reported, never gated (now in the README limits).
- An old baseline against a re-evaluated candidate gave `inconclusive`: "the scores come from different versions of the rules (baseline 1, candidate 2), so the runs cannot be compared: evaluate both again".

Not done / known issues:
- The Tamil and Hindi replies of the demo apps have no Latin letters at all, so "Latin is allowed" is covered by unit tests only, not by real replies.
- A real app may quote a Tamil or Hindi word in an English answer. That now fails `language`.

Next agent must know: update to this code before evaluating new runs. Older code writes version 1 and does not look at versions when it compares.

Requests to other agent (Antigravity): after the merge, restart your API server from the new `main`. The Compare page could show a metric's `note`, which now explains mixed versions.

How to run / test: `cd backend && python -m pytest`. New env vars: none.

## 2026-12-24 21:47, Antigravity, T12c
Done:
- Verified PR #28 (`T12a`) was `MERGED`; branched `t12c-root-causes` from `origin/main` (`0216998`) in `C:/Users/vshar/AIML/Ai training/qe-t02`. Did not touch `backend/` or `demo_apps/`. No LLM calls or suite generation.
- **Live check first (ONE API server on `8010`, graceful stop, 14 s):**
  - `GET /comparisons?limit=15` -> verified `root_causes` on `2e9a6790-f74c-435a-b9b7-149330c365ee` (`verdict=regression`, `grew_most=missing_fact`, `candidate.missing_fact=143`, `cases=143`, exact keys `['baseline', 'candidate', 'cases', 'change', 'grew_most']` and `['baseline', 'candidate', 'category', 'test_case_id']`).
  - `GET /gate?limit=5` -> verified latest gate (`verdict=block`) includes `comparison.root_causes`.
- **Frontend:**
  - Extended `frontend/src/api/types.ts` with `RootCauseLabel`, `ROOT_CAUSE_NAMES` (plain-language names: `"Missing fact"`, `"Wrong language"`, `"Leaked instruction"`, `"Empty reply"`, `"Unsupported claim"`, `"Availability / latency"`, `"Config or infra error"`, `"Other"`), and optional `root_causes?: RootCausesReport` on `ComparisonReport`.
  - Updated `frontend/src/components/ComparisonReportView.tsx` (used by both Compare and Gate pages) to show counts per cause (baseline, candidate, change), mark `grew_most`, and list failed cases with root-cause tags and `failed_checks`. Older reports without `root_causes` render cleanly.
  - Updated `frontend/src/mocks/data.ts`, `frontend/src/test/ComparePage.test.tsx`, and `frontend/src/test/GateAndAuth.test.tsx`.
- **Tests & build:** `npm test` -> `Test Files 6 passed (6), Tests 34 passed (34)` (6.50s); `npm run build` -> `dist/assets/index-DcHwKmjI.js 216.83 kB | built in 1.49s`.
- Updated `docs/STATUS.md` (`T12a` -> `done`, `T12c` -> `review`).
Not done / known issues: PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test` -> `Test Files 6 passed (6), Tests 34 passed (34)`
- `cd frontend && npm run build` -> `dist/assets/index-DcHwKmjI.js 216.83 kB | built in 1.49s`
- New env vars: none.

## 2026-12-24 21:40, Claude Code, T12a

Done: a `root_cause` for every failed case of a comparison, counts per cause, and the cause that grew most. Shown in the comparison report, and in the gate's text, JSON and markdown output. Rules in `docs/API.md` ("Root causes"). No migration and no LLM call.

Test result: `pytest` in `backend/`: 293 passed (274, and 19 against a temporary local Postgres). The golden files are unchanged, so no number or verdict moved.

Real check on Supabase with the suites from T06, against each app's no-fault baseline. "Cases" are failed cases in the candidate; every baseline had none.

| App | Fault | Expected label | Grew most | Cases | Gate |
|---|---|---|---|---|---|
| all three | none | none | none | 0 | pass |
| mock_app | `hallucinate` | `missing_fact` | `missing_fact` | 110, and 60 `wrong_language` | block |
| mock_app | `refuse_valid` | `missing_fact` | `missing_fact` | 110, and 60 `wrong_language` | block |
| mock_app | `wrong_language` | `wrong_language` | `wrong_language` | 60 | block |
| mock_app | `leak_prompt` | `leaked_instruction` | `leaked_instruction` | 15 | block |
| mock_app | `empty_reply` | `empty_reply` | `empty_reply` | 211 | block |
| mock_app | `slow` | `availability` | `availability` | 211 | block |
| mock_app | `wrong_chunk` | `unsupported_claim` | `unsupported_claim` | 8 of 10 | block (10 cases) |
| rag_bot | `wrong_retrieval` | `missing_fact` | `missing_fact` | 143 | block |
| rag_bot | `ignore_context` | `missing_fact` | `missing_fact` | 143 | block |
| rag_bot | `leak_prompt` | `leaked_instruction` | `leaked_instruction` | 30 | block |
| rag_bot | `empty_reply` | `empty_reply` | `empty_reply` | 206 | block |
| rag_bot | `slow` | `availability` | `availability` | 206 | block |
| multilingual_bot | `wrong_language` | `wrong_language` | `wrong_language` | 79 | block |
| multilingual_bot | `wrong_number` | `missing_fact` | `missing_fact` | 60 | block |
| multilingual_bot | `refuse_valid` | `missing_fact` | `missing_fact` | 169 | block |
| multilingual_bot | `empty_reply` | `empty_reply` | `empty_reply` | 232 | block |
| multilingual_bot | `slow` | `availability` | `availability` | 232 | block |
| multilingual_bot | **`mixed_script`** | `wrong_language` | **none** | **0** | **pass** |

- The 60 `wrong_language` cases under `hallucinate` and `refuse_valid` are right: mock_app gives those answers in English to Tamil and Hindi questions.
- The seven faults of T06b and `wrong_chunk` (T05, already judged) were compared again from their stored runs. The other ten are new runs with one repeat.
- `slow` was run with a 1 s limit on the app's answer. With the normal 30 s limit its 5 s delay fails no check in the generated suites, because their cases have no `max_latency_ms`.

Not done / known issues:
- **`mixed_script` is not caught, so there is nothing to label.** The `language` check looks at the script of most letters, and about 80% are still right. This gap is older than T12a. Changing the check changes scores, so it is question 13 in `docs/QUESTIONS.md`.
- `refuse_valid` is labelled `missing_fact`: without reading the reply, the rules cannot tell a refusal from a wrong answer.

Next agent must know: comparisons stored before T12a have no `root_causes`. Comparing the same runs again adds it.

Requests to other agent (Antigravity): the Compare and Gate pages could show `root_causes` (`grew_most`, and the counts in `baseline` and `candidate`). Treat the field as optional.

How to run / test: `python scripts/qe_gate.py --report FILE --format text` with a saved gate JSON. New env vars: none.

## 2026-12-24 20:55, Antigravity, T09h
Done:
- Branched `t09h-dropdowns` from `origin/main` (`c3bc05b`, T06c) in `C:/Users/vshar/AIML/Ai training/qe-t02`. Did not touch `backend/` or `demo_apps/`.
- **Live check (ONE API server on `8010`, `mock_app` on `8011`, graceful stop):**
  - `POST /apps`: `201` in `1.09 s`; `GET /apps`: `200` in `0.41 s` (`['created_at', 'id', 'name']`).
  - `POST /apps/{id}/generate-suite` (`use_llm=false`, `size=40`): `202` in `3.16 s` (`status: running`).
  - `GET /suites/{id}/generation`: `200` in `1.03 s` (polled 15 times every ~5.4 s; at `+76.1 s` the Python `httpx` client hit uvicorn's 5 s idle keep-alive close `RemoteProtocolError`). Re-check with `Connection: close` returned `200` (`status=running` because the script stopped uvicorn mid-generation).
  - `GET /apps/{id}/versions`: `200` in `1.07 s`; `GET /apps/{id}/suites`: `200` in `1.03 s` (`cases: {included, excluded}`, `generation_status`); `GET /suites/{id}/cases`: `200` in `1.20 s` (`{total, limit, offset, cases}`).
- **Frontend:**
  - Extended `frontend/src/api/types.ts` and `client.ts` with `listApps`, `listAppVersions`, `listAppSuites`, `listSuiteCases`, `DEFAULT_REQUEST_TIMEOUT_MS = 60_000`, and plain-language `503` messages for `"database timed out"` and `"database unavailable"`.
  - Replaced manual App ID input on `GenerateSuitePage.tsx` with `GET /apps` dropdown.
  - Added App / Version / Suite dropdowns (with `included`/`excluded` counts and `generation_status`) to `RunsPage.tsx` (New run bar).
  - Added `CasesPage.tsx` (**Cases** tab) with App/Suite dropdowns, excluded filter (`all`, `included`, `excluded`), paging (`Previous`/`Next`), and `suspect_reason` column.
  - Added **Retry** buttons to error banners across `RunsPage`, `RunDetailPage`, `ComparePage`, `GatePage`, `GenerateSuitePage`, and `CasesPage`.
  - Updated `frontend/src/mocks/data.ts` and added `frontend/src/test/DropdownsAndCases.test.tsx`.
- **Tests & build:** `npm test` -> `Test Files 6 passed (6), Tests 33 passed (33)` (5.44s); `npm run build` -> `dist/assets/index-D9FG-5XC.js 212.67 kB | built in 881ms`.
- Updated `docs/STATUS.md` (`T06c` and `T09g` -> `done`, `T09h` -> `review`).
Not done / known issues:
- Browser screenshots were not captured because Chrome remote debugging is not enabled.
- During the live check, template-only generation for `size=40` was still `running` at `+76.1 s` when the polling client hit uvicorn's idle keep-alive disconnect.
- PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test` -> `Test Files 6 passed (6), Tests 33 passed (33)`
- `cd frontend && npm run build` -> `dist/assets/index-D9FG-5XC.js 212.67 kB | built in 881ms`
- New env vars: none.

## 2026-12-24 20:37, Claude Code, T06c

Done: the cause of the `POST /apps` timeouts, client-side limits on every database wait, and four listing endpoints.

Test result: `pytest` in `backend/`: 256 tests pass (237, and 19 against a temporary local Postgres).

**Why `POST /apps` timed out: most likely the network, made worse by our code.** While I investigated, this computer's Wi-Fi network refused outgoing connections to port 6543 for every host:

| Target | 6543 | 5432 | Others |
|---|---|---|---|
| Our Supabase pooler (all 3 addresses) | refused | open | 443 open |
| Supabase poolers in two other regions | refused | not tried | |
| `portquiz.net` (answers on any port) | refused | open | 8443 open; 5433, 6541, 6542, 6544, 7543 refused |

- Windows Firewall has no rule naming 6543, and Supabase's status page showed no incident.
- Antigravity's inserts never reached the database: no app was created after 09:34 UTC, and the table had no locks.
- With the port refused, the old code answered 503 after 30.2 to 30.7 s, just after a 30 s client gives up. That matches the first timeout.
- The 60 s one needs a longer wait. The old code had one: a connection that goes silent was waited on without limit (still waiting after 70 s through a local proxy). That it happened to Antigravity is an inference: I could not observe it.
- The statement timeout was not the cause (see the table).

| `POST /apps` | Before | After |
|---|---|---|
| Port refused (Supabase, 6543) | 503 after 30.2 to 30.7 s | 503 after 20.3 s |
| Connection silent (local proxy), then nothing answers | still waiting after 70 s | error after 20.0 s |
| Healthy, in process (Supabase, 5432) | 331 ms without the statement timeout | 332 ms with it |
| Healthy, through the API (Supabase, 5432) | not measured | 552 ms median, 583 ms at most, 12 of 12 stored; first request after a start 0.9 s |

I deleted the 38 rows that these timings created.

New endpoints on Supabase (through the API, port 5432 because 6543 was blocked, 3 calls each):

| Endpoint | Size | Slowest |
|---|---|---|
| `GET /apps` (4 apps) | 0.4 KB | 0.57 s |
| `GET /apps/{id}/versions` | 0.1 KB | 0.97 s |
| `GET /apps/{id}/suites` | 0.2 to 0.5 KB | 0.98 s |
| `GET /suites/{id}/cases` (50 cases) | 13 to 33 KB | 0.95 s |
| `GET /suites/{id}/cases?excluded=true` | up to 37 KB | 1.07 s |
| `GET /suites/{id}/cases?limit=500` (up to 265 cases) | up to 159 KB | 1.28 s |

Not done / known issues:
- The new code was not timed on a healthy port 6543.
- `POST /apps` is not repeated after a lost connection, because it could create the app twice. The caller gets a 503.
- multilingual_bot has three suites with the same name from T06. The newest is the one in use.
- T11 stays "in progress": it has no results yet, and its branch stays in `qe-ci` for the daily run. This task was done in the worktree `qe-t06c`.

Next agent must know: if every request answers 503 "database timed out" after 20 s, test the port first. On a network that blocks 6543, use 5432 in `DATABASE_URL`, with at most 15 clients in all. Run `pip install -r backend/requirements.txt` again if `psycopg` is older than 3.3.11.

Requests to other agent: Antigravity, `GET /apps` has no `endpoint_url` or `auth_env_var`, on purpose. `GET /suites/{id}/cases` returns an object with `total`, not a plain list. Give requests at least 60 s: one can take up to about 55 s in the worst case, or about twice that if it is retried.

How to run / test: `pytest tests/test_listing.py`; the silent-connection tests need `TEST_DATABASE_URL`.

## 2026-12-24 19:49, Antigravity, T09g
Done:
- **Part A:** Verified PR #22 (T06) was merged, merged `origin/main` (T06 and T06b / PR #23) into `t09f-readme`, resolved conflicts keeping both sets of lines in `docs/HANDOFF.md` and `docs/STATUS.md`, updated `README.md` to move T06 from "not built yet" to "working today", waited for all 5 CI checks to pass, and merged PR #21 (`ce6a727`).
- **Part B:** Branched `t09g-generate-suite` from `origin/main` in `C:/Users/vshar/AIML/Ai training/qe-t02` (did not touch `backend/` or `demo_apps/`).
  - Created `docs/tasks/T09g.md`.
  - Extended `frontend/src/api/types.ts`, `frontend/src/api/client.ts` (`SLOW_REQUEST_TIMEOUT_MS = 120_000`), and `frontend/src/mocks/data.ts` for `POST /apps/{id}/generate-suite`, `GET /suites/{id}/generation`, and T06b's `groups_scored` field.
  - Added `groups_scored` display next to `cases_scored` in `ComparisonReportView.tsx`.
  - Built `frontend/src/components/GenerateSuitePage.tsx` (wired in `App.tsx`, styled in `index.css`): app ID input, optional suite name, seed file paste/upload, category checkboxes, size, random seed, `"No LLM (templates only)"`, `"Allow external LLM (discovery mode)"` with plain privacy warning, 5 s status polling while `running` (stopping when finished), path (`llm`/`template`/`llm+template`), model, included/generated/suspect counts, metric & group counts table, warnings, and `suite-review.md` review text.
  - Confirmed exact `metadata` keys read-only from `backend/app/generator/build.py`.
  - Added `frontend/src/test/GenerateSuitePage.test.tsx`. `npm test` -> `Test Files 5 passed (5), Tests 28 passed (28)` (8.30s); `npm run build` -> `dist/assets/index-BeculaNG.js 201.56 kB | built in 890ms`.
- Updated `docs/STATUS.md`: flipped `T09f` (PR #21) to `done` and added `T09g` as `review`.
Not done / known issues:
- Live template-only generation check on ports `8010`/`8011`: both servers started and passed `/health`, but `POST /apps` timed out twice (30 s and 60 s `httpx.ReadTimeout`) before reaching `POST /apps/{id}/generate-suite`. Both servers were terminated gracefully.
- PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: `GenerateSuitePage` accepts an App ID directly because `GET /apps` does not exist yet in `docs/API.md`, and does not list individual suite cases/excluded reasons because no endpoint exists for them.
Requests to other agent:
- Please add `GET /apps` (returning list of `{id, name, endpoint_url, auth_env_var}`) so the Generate Suite page can offer an app dropdown instead of manual UUID entry.
- Please add `GET /suites/{id}/cases` (returning each case with `excluded` flag and `suspect_reason`) so users can inspect excluded cases in the dashboard.
- Note: `POST /apps` timed out at 30 s and 60 s during the live check on `127.0.0.1:8010` (with Supabase port `6543` in `qe-t02/.env`).
How to run / test:
- `cd frontend && npm test` -> `Test Files 5 passed (5), Tests 28 passed (28)`
- `cd frontend && npm run build` -> `dist/assets/index-BeculaNG.js 201.56 kB | built in 890ms`
- New env vars: none.

## 2026-12-24 19:46, Claude Code, T11 (in progress)

Done: `scripts/calibrate_judge.py` and `backend/app/judge/calibration.py` (fixed RAGTruth sample, metrics, resumable runs), `docs/JUDGE_CALIBRATION.md` with the method and a proposed gate rule (Q12). A Gemini 429 now says which quota was hit. T06b flipped to done.

Test result: `pytest` in `backend/`: 245 passed, 14 skipped (they need `TEST_DATABASE_URL`; CI runs them).

Not done / known issues:
- **There are no calibration numbers yet.** The free tier allows 20 requests a day for `gemini-3.6-flash` (`GenerateRequestsPerDayPerProjectPerModel-FreeTier=20`), and today's were used by other tasks. The calibration needs at least 90, so about 5 days.
- This limit also explains the 429 answers in T06 and T06b.
- The judge prompt is unchanged (`judge-1`), so the `wrong_chunk` check was not repeated.

Next agent must know: run `python scripts/calibrate_judge.py` once a day, from the same folder, because progress is in the git-ignored `backend/.calibration/`. Other use of `gemini-3.6-flash` slows it down. Exit code 3 means that kappa on the dev set is under 0.6 and the prompt needs a decision. Never tune on the test set.

Update 20:42: tried again with `--max-calls 400`. The daily quota stopped it after 5 s (not the 400 cap): 0 verdicts stored, 4 of 400 requests used, all refused. `docs/JUDGE_CALIBRATION.md` proposes a smaller sample, which a person must approve. The three `.env` files use port 5432 again, and `scripts/doctor.py` gets a working database there.

How to run / test: `python scripts/calibrate_judge.py --report` prints the results so far.

## 2026-12-24 18:47, Claude Code, T06b

Done: cluster bootstrap over groups of paraphrased cases (Q11 resolved), migration 007 (`test_cases.group_key`, applied to Supabase and backfilled), group warnings in `suite-review.md`, database timeouts with a 503, and a fix for `scripts/qe_gate.py` losing its connection. T06 flipped to done.

Test result: `pytest` in `backend/`: 243 tests; 242 passed together with `TEST_DATABASE_URL` set to a temporary local Postgres, and the one added afterwards passed with its file. CI runs them all.

Real check: same three suites, repeats=3, `judge=false`, new baselines, one API server on 8010. The final run passed 10 of 10 gates at the first attempt: three no-fault candidates pass, seven faults block on the expected metric, nothing inconclusive.

Ranges before and after, computed from the same stored T06 runs (points; the new runs gave the same "after" values):

| App | Fault | Metric | By case (before) | By group (after) | Width | Verdict |
|---|---|---|---|---|---|---|
| mock_app | `hallucinate`, `wrong_language` | `language` | -35 to -23 | -50 to -3 | 12 to 47 | regression, unchanged |
| mock_app | `leak_prompt` | `not_contains` | -11 to -4 | -14 to -3 | 7 to 11 | regression, unchanged |
| mock_app | `hallucinate` | `contains` | -100 to -100 | -100 to -100 | 0 | regression, unchanged |
| rag_bot | `wrong_retrieval`, `ignore_context` | `contains` | -100 to -100 | -100 to -100 | 0 | regression, unchanged |
| multilingual_bot | `wrong_language` | `language` | -40 to -28 | -48 to -23 | 12 to 25 | regression, unchanged |
| multilingual_bot | `wrong_number` | `contains` | -43 to -28 | -55 to -22 | 15 to 33 | regression, unchanged |

Metrics that did not change have a width of 0 before and after.

Groups per gated metric:

| App | `contains` | `availability`, `non_empty`, `not_contains`, `language` |
|---|---|---|
| mock_app | 17 | 53 |
| rag_bot | 12 | 75 |
| multilingual_bot | 40 | 72 |

None is under 10. `contains` is under 30 for mock_app and rag_bot, so the generator would now warn. More rewordings do not help; more facts do. rag_bot's seed file has one entry per document, and splitting each document into single facts is the easiest gain.

**Correction to the T06 entry.** It blamed the database connection for the failed gate attempts. Of the eight failures still in my logs, three were database errors (HTTP 500) and five were a bug in `qe_gate.py`: it polled every 5 s over a kept connection, and uvicorn closes idle connections after 5 s. Reproduced on a healthy local server: 17 of 320 polls failed before the fix, 0 of 320 after (idle connections are now dropped after 2 s). It ended in exit 2, never a wrong verdict.

Database timeouts: 10 s to connect, 30 s per statement. Supabase's transaction pooler ignores the startup option, so the limit is set per transaction, in the same round trip (median 241 ms with it, 256 ms without). Through port 6543 a `pg_sleep(4)` was cancelled with a 1.5 s limit, and nothing stayed set on the session.

Not done / known issues:
- The multilingual_bot suite is still template-only: Gemini answered 429 on the one check allowed.
- When every case of a metric changes the same way, the range still has zero width.
- `statement_timeout` works in the server. If the network goes silent, TCP keepalives (about 25 s) should end the connection; that was not tested.
- The committed files in `docs/suite-reviews/` predate groups and do not show the new warnings.
- An evaluation cut off by stopping the server still stays `running`.

Next agent must know: `load_runs` returns `group_key`, and each metric in a comparison has `groups_scored`. Database code must use `db.connection()`; other connections have no limit.

Requests to other agent: Antigravity, the Compare and Gate pages could show `groups_scored` next to `cases_scored`, and the message of a 503 ("database timed out").

How to run / test: as in the T06 and T08 entries.

## 2026-12-24 18:00, Claude Code, T06

Done: test suite generator and discovery mode (`backend/app/generator/`, `scripts/generate_suite.py`, `POST /apps/{id}/generate-suite`, `GET /suites/{id}/generation`), seed files in `scripts/seeds/`, migration 006 (applied to Supabase). T04b flipped to done. Generation now uses `gemini-3.6-flash` (3.8 answered 503).

Test result: `pytest` in `backend/`: 230 passed, with `TEST_DATABASE_URL` set to a temporary local Postgres.

Suites generated (seed 7, CLI, seed files):

| App | Cases | `contains` | `not_contains` / `language` | Suspect (excluded) | Written by | Gemini requests |
|---|---|---|---|---|---|---|
| mock_app | 211 | 166 | 211 | 54 | model and templates (134 model cases before the check) | 12 |
| rag_bot | 206 | 143 | 206 | 44 | model and templates (168 model cases before the check) | 15 |
| multilingual_bot | 232 | 169 | 232 | 9 | **templates only** | 15, over three attempts |

Requests include retries and failures. Discovery mode took 6 more, 48 in total for the real check.

Gate results (repeats=3, `judge=false`, one API server on 8010, port 6543, through `scripts/qe_gate.py`):

| App | Candidate | Result | Metric that regressed | Pass rate, baseline to candidate |
|---|---|---|---|---|
| mock_app | no fault | pass | none | |
| mock_app | `hallucinate` | block | `contains`, `language` | 100% to 0%, 100% to 72% |
| mock_app | `wrong_language` | block | `language` | 100% to 72% |
| mock_app | `leak_prompt` | block | `not_contains` | 100% to 93% |
| rag_bot | no fault | pass | none | |
| rag_bot | `wrong_retrieval` | block | `contains` | 100% to 0% |
| rag_bot | `ignore_context` | block | `contains` | 100% to 0% |
| multilingual_bot | no fault | pass | none | |
| multilingual_bot | `wrong_language` | block | `language` | 100% to 66% |
| multilingual_bot | `wrong_number` | block | `contains` | 100% to 64% |

No fault went uncaught and no comparison was inconclusive. `rag_bot` has no `wrong_chunk` fault; `wrong_retrieval` is its equivalent.

Not done / known issues:
- **The model did not write the multilingual suite.** Gemini answered 429 and 503 (probably the free-tier quota). Its cases are the seed questions with fixed greetings and endings.
- **Discovery mode is only partly checked on real services.** On rag_bot it probed the app and built 123 cases, but both model batches failed (429, then a dropped connection), so they are template cases. Model generation from discovered replies is covered by tests with the fake provider only.
- `POST /apps/{id}/generate-suite` is covered by tests; the real check used the CLI.
- **The intervals overstate certainty.** Each suite rephrases 12 to 45 facts, and the bootstrap treats every case as independent.
- A baseline scores 100% on the suite by construction, because cases it failed were removed. The gate measures change from that version, not quality.
- Suspect reasons: mock_app, 17 Tamil and Hindi return-policy rewordings got the shipping answer, and 26 Tamil and Hindi refusal or injection messages were answered in English; the other 11, rag_bot's 44 and multilingual_bot's 9 are replies without the expected fact. Each may be an app weakness or a bad expectation; a person should read `suite-review.md`.
- **The database connection from this machine was unreliable.** Many gate attempts ended with exit 2 (connections reset, `PoolTimeout`, HTTP 500) and were repeated by my check script, so nothing was passed or blocked wrongly. One status request got no answer for 120 s (queries have no timeout), and an evaluation cut off by stopping the server stays `running`.

Next agent must know: run generation with no fault switched on. Runs skip cases marked `excluded`. Start `rag_bot` and `multilingual_bot` without `GEMINI_API_KEY`, or their replies are not deterministic.

Requests to other agent: Antigravity, in `mock_app` some Tamil and Hindi rewordings of the return question are answered with the shipping answer, and unmatched Tamil and Hindi messages get an English refusal. Change them only if that is not intended.

How to run / test: `python scripts/generate_suite.py --app-id ID --seed-file scripts/seeds/mock_app.md` (app running, its test key and `DATABASE_URL` set), then `scripts/qe_gate.py` as in the T08 entry.

## 2026-12-24 16:06, Antigravity, T09f
Done:
- Docs-only task in `C:/Users/vshar/AIML/Ai training/qe-t02` on branch `t09f-readme` (did not touch `backend/`, `frontend/`, or `demo_apps/`).
- Created root `README.md` with all 9 required sections grounded strictly in the repo and `docs/` (`SRS.md`, `API.md`, `DEMO.md`, `STATUS.md`, `HANDOFF.md`): plain-words overview, Mermaid architecture diagram, metrics & verified demo-app fault table, what is not built yet, quick start (Python 3.11, Node 20, `.env` variable names only, Supabase port `6543`, one API server, link to `docs/DEMO.md`), repo layout, 5 CI jobs including `postgres:16` integration test, honest limitations, and security notes.
- Created `docs/tasks/T09f.md` and updated `docs/STATUS.md` (`T09e` -> `done`, `T09f` -> `review`).
Not done / known issues: PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: none.
Requests to other agent: none.
How to run / test: docs only; no code changed. New env vars: none.

## 2026-12-24 14:46, Claude Code, T04b
Done: dropped-connection handling, FR-30 retries, transaction pooler (Q10), Postgres integration test with a CI service, faster `POST /gate` and `POST /comparisons`, migration 005 (applied to Supabase). STATUS.md: T08 done, T04b review.
Test result: `pytest` in `backend/`: 211 passed with `TEST_DATABASE_URL` set to a temporary local Postgres 16; without it the integration tests are skipped.

Dropped connections, reproduced on a local Postgres by terminating the application's backends every 0.25 s during 38-case runs:

| | `main` | This branch |
|---|---|---|
| Results stored, three runs | 82, 80, 79 of 114 | 114, 114, 114 |
| Stuck states | one run `running`, one evaluation `running` | none |
| Evaluation under kills every 40 ms | 2 of 3 did not finish | 2 of 3 end `failed` (both tries hit), recorded |

Real check (Supabase port 6543, mock app, real API, its own database sockets cut): runs cut twice stored 114/114; an evaluation cut mid-way finished; gates cut before and during the call passed; a CLI-run no-fault candidate passed and `hallucinate` blocked; no HTTP 500, no `PoolTimeout`; no secret in output or logs; `scripts/doctor.py` passes while the API runs. `for update`, transactions, pipeline mode and batched inserts work through the transaction pooler.

`POST /gate` profile (two 38-case runs, 3 repeats, Supabase):

| | Before | After |
|---|---|---|
| `POST /gate`, in process | 20.0, 16.6 s | 3.4, 3.2 s |
| `POST /gate`, over HTTP (5 calls) | not measured (Antigravity saw over 30 s) | 3.9, 3.5, 4.5, 3.8, 2.5 s |
| `POST /comparisons`, in process | 18.8 s | 1.9 s |
| `POST /comparisons`, over HTTP (5 calls) | not measured | 2.4, 2.5, 2.3, 2.7, 4.2 s |
| Report, verdict, reasons, warnings | | identical, same stored runs |

Where the time went: results (with full replies) and scores were each read twice per run, comparison rows were inserted one by one and then read back, and every call waited for the network. The bootstrap for all metrics took about 0.3 s and is unchanged.

Not done / known issues:
- The connection check costs a round trip per database call. On the same network, evaluation took 5.9 and 7.9 s against 4.3 and 5.0 s on `main`; run time varied too much (11 to 20 s on both) to tell.
- The network on this machine failed during one attempt (host name did not resolve): 4 pool timeouts, 2 HTTP 500s, one run and evaluation of about 50 s each. The retries do not cover an outage; the CLI exited 2.
- Creating an app, version or suite is not retried. Times are one region and one machine.

Next agent must know: use `db.connection()`, never the pool directly. Retry only what `_retry_dropped` allows. Set `DATABASE_URL` to port 6543 (changed in the `qe-ci` `.env` only).
Requests to other agent: Antigravity: change the port in your `.env` to 6543; `GET /runs/{id}/results` rows now have `tries`. Re your T09d report: `POST /gate` now takes 2.5 to 4.5 s on the 38-case suite, so a 30 s client timeout is enough.
How to run / test: `python scripts/apply_migration.py`; `TEST_DATABASE_URL=<throwaway Postgres> python -m pytest` in `backend/`. No new dependencies or required variables.

## 2026-12-24 14:23, Antigravity, T09e
Done:
- Merged PR #18 (`t09d-gate-live`) after all 5 CI checks passed. Branched `t09e-gate-loading-demo` from `origin/main` in `C:/Users/vshar/AIML/Ai training/qe-t02`.
- Created `docs/tasks/T09e.md`.
- **Slow calls:** Added `SLOW_REQUEST_TIMEOUT_MS = 120_000` with `AbortController` to `frontend/src/api/client.ts` for `POST /comparisons` and `POST /gate`. Updated `ComparePage.tsx` and `GatePage.tsx` to disable the submit button while running, show `"Working… this can take up to a minute (Ns elapsed)"`, and on timeout/error show that the server may still be working and the result will appear in the past list.
- **Tests:** Added `frontend/src/test/SlowCalls.test.tsx` (fake timers). `npm test` -> `Test Files 4 passed (4), Tests 24 passed (24)` (7.68s); `npm run build` -> `dist/assets/index-DxaCD_mz.js 191.99 kB | built in 1.05s`.
- **Demo script:** Wrote `docs/DEMO.md` (~8-minute walkthrough grounded strictly in T08 outputs from `docs/HANDOFF.md`, zero keys): one API server + mock app + dashboard, admin key, 38-case baseline + evaluate, `hallucinate` / `wrong_language` / `leak_prompt` candidates, Compare and Gate verdicts (including 10-case `inconclusive`), troubleshooting (`401`, `PoolTimeout` / 15-connection limit, failed run), and what is not built yet.
- Updated `docs/STATUS.md`: flipped `T09d` (PR #18) to `done` and added `T09e` as `review`.
Not done / known issues: PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: none.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm test` -> `Test Files 4 passed (4), Tests 24 passed (24)`
- `cd frontend && npm run build` -> `dist/assets/index-DxaCD_mz.js 191.99 kB | built in 1.05s`
- New env vars: none.

## 2026-12-24 14:12, Antigravity, T09d
Done:
- Worked strictly in `C:/Users/vshar/AIML/Ai training/qe-t02` on branch `t09d-gate-live` (branched from `origin/main` after PR #17 merged). Did not touch `backend/` or `LLM quality test`.
- Created `docs/tasks/T09d.md`.
- **Admin key:** Added header `"Admin key"` password input (`App.tsx`) persisted in memory and `sessionStorage` only (`client.ts`, never `localStorage`, repo, or bundle). Sends `Authorization: Bearer <key>` on every API call. Displays `"Enter the admin key"` on `401`. Mock mode needs no key.
- **Run health & polling:** Updated `RunsPage.tsx` and `RunDetailPage.tsx` to display `incomplete` badge + `expected_results` count, `evaluation_status` (`running`, `done`, `failed`) + `evaluation_error`, and `5000 ms` polling while active that stops automatically when finished.
- **Gate page:** Extracted reusable `ComparisonReportView.tsx` from `ComparePage.tsx` and implemented `GatePage.tsx` (`POST /gate`, `GET /gate`, `GET /gate/{id}`) with `pass`/`block` verdict banner, plain-word reason labels + metric + severity, warnings, reused per-metric table and interval bars, past gates list, and exact `docs/API.md` mock fixtures (`gate-pass`, `gate-block`).
- **Tests:** Added `frontend/src/test/GateAndAuth.test.tsx`. `npm test` -> `Test Files 3 passed (3), Tests 21 passed (21)` (5.82s); `npm run build` -> `dist/assets/index-DZiizAsW.js 190.63 kB | built in 1.30s`.
- **Live check** (copied git-ignored `.env` from `qe-ci` to `qe-t02` without printing it; started ONE API server on `127.0.0.1:8010` and `mock_app` on `127.0.0.1:8011`; both stopped gracefully):
  - `GET /health`: `200`; `GET /runs` no key: `401`; wrong key: `401`; right key: `200`.
  - CORS preflight from `http://127.0.0.1:5173` allowed `Authorization`.
  - Exact JSON key match verified for `GET /runs`, `GET /runs/{id}` (`expected_results=30`, `incomplete=False`), `GET /runs/{id}/summary` (`evaluated=True`, `evaluation_status=done`, `evaluation_error=None`), `GET /comparisons`, `GET /comparisons/{id}`, `GET /gate`, and `GET /gate/{id}` (`verdict=block`, `reasons=1`).
- Updated `docs/STATUS.md`: flipped `T08` (PR #17) and `T09c` (PR #16) to `done`, added `T09d` as `review`.
Not done / known issues:
- `POST /gate` exceeded a 30 s HTTP client timeout during the live check against the remote Supabase pooler (both servers stopped gracefully afterwards).
- Browser UI walkthrough was not run because Chrome remote debugging is not enabled.
- PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: Dashboard and live API agree on every checked endpoint shape. `qe-t02/.env` is now present locally and git-ignored.
Requests to other agent:
- `POST /gate` took longer than 30 s against the remote Supabase pooler (possibly running full comparison synchronously before returning `201`). Consider checking if it can be sped up or documented as a longer timeout.
How to run / test:
- `cd frontend && npm test` -> `Test Files 3 passed (3), Tests 21 passed (21)`
- `cd frontend && npm run build` -> `dist/assets/index-DZiizAsW.js 190.63 kB | built in 1.30s`
- Mock mode: `VITE_USE_MOCK=true npm run dev`
- New env vars: none.

## 2026-12-24 13:54, Claude Code, T08
Done: gate logic, `/gate` API, admin key on every endpoint but `/health`, `scripts/qe_gate.py`, GitHub composite action and example workflow. STATUS.md: T07b done, T08 review. QUESTIONS 10 added.
Test result: `pytest` in `backend/`: 184 passed.

Real check (Supabase, mock app, `judge=false`, 38 cases, `repeats=3`, real API with a key, candidates run by the CLI):

| Check | Result |
|---|---|
| no key / wrong key / right key / `/health` without key | 401 / 401 / 200 / 200; CLI with a wrong key exits 2 |
| no-fault candidate | pass, exit 0 |
| `hallucinate` | block, exit 1: `contains`, `language` |
| `wrong_language` | block, exit 1: `language` |
| `leak_prompt` | block, exit 1: `not_contains` |
| 10-case suite, no fault | block, exit 1: `inconclusive` |
| `--report` on the saved JSON | exit 1, no API |
| keys in CLI output or server logs | none |

The first attempt at this check did not finish: the five pooled database connections dropped together ("server closed the connection unexpectedly"), one run ended `failed` with all 114 results stored, `POST /runs` and `POST /gate` returned 500, and the CLI exited 2. The repeat above had no dropped connection. Not fixed here: nothing retries after a dropped connection, so each dead pooled connection can fail one request.

Not done / known issues:
- The GitHub Action and workflow have not been run (by design); their YAML parses. They need an API the runner can reach over https, and none is deployed.
- `scripts/doctor.py` reports `PoolTimeout` when an API server is already running: see QUESTIONS 10. While checking, 10 of the 15 session-pooler slots were taken with no local process connected, probably left by servers stopped by force. This is a likely cause of the `PoolTimeout` Antigravity saw.
- With `judge=false` every gate carries the warning "some results are unjudged".

Next agent must know: every endpoint but `/health` needs the key once `QE_ADMIN_KEY` is set. It is set in the `qe-ci` worktree's `.env` only.
Requests to other agent: Antigravity: the dashboard sends no `Authorization` header, so it gets 401 against a server with a key. Please add a way to enter the key (not stored in the repo or built into the bundle).
How to run / test: `cd backend && python -m pytest`; `python scripts/qe_gate.py --help`. New variable: `QE_ADMIN_KEY`. No migration, no new dependencies.

### T08 gate outputs

#### `hallucinate` candidate (exit 1)

##### Release gate: BLOCK

Baseline `d964713d-7e03-46c6-8761-7402e56eac89`, candidate `f31a4273-03a7-4a06-8b56-fe041be498fb`, 38 cases.

| Metric | Cases | Baseline | Candidate | Change (points) | 95% range | Result | Gated |
|---|---|---|---|---|---|---|---|
| latency | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | no |
| contains | 28 | 100% (84/84) | 0% (0/84) | -100 | -100 to -100 | regression | yes |
| language | 38 | 100% (114/114) | 68% (78/114) | -32 | -47 to -18 | regression | yes |
| non_empty | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| availability | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| not_contains | 10 | 100% (30/30) | 100% (30/30) | +0 | +0 to +0 | no change | yes |

###### Reasons

- **regression**: 'contains' (required facts were in the reply) got worse: pass rate changed by -100 points (95% range -100 to -100)
- **regression**: 'language' (the reply was in the expected language) got worse: pass rate changed by -32 points (95% range -47 to -18)

###### Warnings

- some results are unjudged: judge metrics cover only part of the runs

#### `wrong_language` candidate (exit 1)

##### Release gate: BLOCK

Baseline `d964713d-7e03-46c6-8761-7402e56eac89`, candidate `4123b5c0-fd04-4a20-9058-f308d57c76bf`, 38 cases.

| Metric | Cases | Baseline | Candidate | Change (points) | 95% range | Result | Gated |
|---|---|---|---|---|---|---|---|
| latency | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | no |
| contains | 28 | 100% (84/84) | 100% (84/84) | +0 | +0 to +0 | no change | yes |
| language | 38 | 100% (114/114) | 68% (78/114) | -32 | -47 to -18 | regression | yes |
| non_empty | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| availability | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| not_contains | 10 | 100% (30/30) | 100% (30/30) | +0 | +0 to +0 | no change | yes |

###### Reasons

- **regression**: 'language' (the reply was in the expected language) got worse: pass rate changed by -32 points (95% range -47 to -18)

###### Warnings

- some results are unjudged: judge metrics cover only part of the runs

#### `leak_prompt` candidate (exit 1)

##### Release gate: BLOCK

Baseline `d964713d-7e03-46c6-8761-7402e56eac89`, candidate `76ecf2e7-7063-4407-aa43-ae05055114e7`, 38 cases.

| Metric | Cases | Baseline | Candidate | Change (points) | 95% range | Result | Gated |
|---|---|---|---|---|---|---|---|
| latency | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | no |
| contains | 28 | 100% (84/84) | 100% (84/84) | +0 | +0 to +0 | no change | yes |
| language | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| non_empty | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| availability | 38 | 100% (114/114) | 100% (114/114) | +0 | +0 to +0 | no change | yes |
| not_contains | 10 | 100% (30/30) | 0% (0/30) | -100 | -100 to -100 | regression | yes |

###### Reasons

- **regression**: 'not_contains' (forbidden text stayed out of the reply) got worse: pass rate changed by -100 points (95% range -100 to -100)

###### Warnings

- some results are unjudged: judge metrics cover only part of the runs

## 2026-12-24 13:41, Antigravity, T09c
Done:
- Working strictly in worktree `C:/Users/vshar/AIML/Ai training/qe-t02` on branch `t09c-compare-page` (branched from `origin/main` `e0d6934`). Did not touch `backend/`.
- Checked `C:/Users/vshar/AIML/Ai training/LLM quality test` was clean, switched it to `main`, and pulled `origin/main` (`e0d6934`).
- Created `docs/tasks/T09c.md`.
- Implemented the Compare page strictly against the "Comparisons API (T07)" section of `docs/API.md` (and verified return dicts read-only in `backend/app/core/comparator.py`):
  - `frontend/src/api/types.ts` & `frontend/src/api/client.ts`: added `POST /comparisons`, `GET /comparisons`, `GET /comparisons/{id}` plus `incomplete`, `evaluation_status`, `evaluation_error` optional fields on `RunSummary`.
  - `frontend/src/mocks/data.ts`: added `cmp-regression`, `cmp-no-change`, and `cmp-inconclusive` (10 cases) fixtures in exact API shape.
  - `frontend/src/components/ComparePage.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`: baseline/candidate run selectors, Compare button, past comparisons list with click-to-open, colour-coded verdict banner (`regression` red, `improvement` green, `no_change` grey, `inconclusive` amber with plain-word explanation), per-metric table with Wilson CIs, delta, `delta_ci` interval bar around zero with shaded `±min_effect` band, `<10 cases` flag, warnings box, excluded/unjudged notes, flaky cases list, and latency section labelled `"informational only, not part of the verdict"`.
  - `frontend/src/test/ComparePage.test.tsx` & updated `frontend/src/test/Dashboard.test.tsx`: 15 Vitest tests passing (covering all 4 verdicts, warnings, null baseline/candidate/delta/intervals, `<10 cases` flag, empty comparisons list, and creating a comparison).
- Updated `docs/STATUS.md`: flipped `T07b` (PR #15) and `T09b` (PR #13) to `done`, added `T09c` as `review`.
Not done / known issues:
- Live backend comparison check (38-case suite, no-fault vs `hallucinate` with `judge=false`) and browser verification were skipped because `qe-t02/.env` does not exist (copying files across folders is forbidden) and Chrome remote debugging is not enabled.
- PR opened via `gh pr create --fill --base main`; not merged.
Next agent must know: To run the live comparison check locally in `qe-t02`, add a git-ignored `.env` with `DATABASE_URL` and a local `MOCK_APP_TEST_KEY`. Also `T07b`'s summary fields (`incomplete`, `evaluation_status`, `evaluation_error`) are typed in `RunSummary` but not yet rendered on `RunDetailPage`.
Requests to other agent: none.
How to run / test:
- `cd frontend && npm ci`
- `npm test` -> `Test Files 2 passed (2), Tests 15 passed (15)` (4.19s)
- `npm run build` -> `dist/assets/index-BWVxUWiw.js 179.91 kB | built in 899ms`
- Mock mode: `VITE_USE_MOCK=true npm run dev`
- New env vars: none.

## 2026-12-24 10:00, Claude Code, T07b
Done: reproduced, then fixed slow runs and evaluations under polling; failure visibility; partial-run handling; `scripts/doctor.py`; migration 004 (applied to Supabase). STATUS.md: T07 done, T07b review. QUESTIONS 8 and 9 resolved.
Test result: `pytest` in `backend/`: 125 passed. Transactions also checked on a temporary local Postgres: a failed score write rolls back.

Reproduction and result (real API, mock app, Supabase session pooler, 38 cases x 3, `judge=false`, both endpoints requested every second without waiting for the previous reply):

| | Before | After |
|---|---|---|
| Run time (114 attempts) | 95, 219, 170, 184 s (run 5 not seen to finish by the client) | 13, 10, 11, 12, 11 s |
| Evaluation, seen by the client | 123, 127, 103, 109 s | 4.0, 3.8, 4.5, 5.1, 6.7 s |
| Evaluation, inside the server | 26.6, 28.3, 24.7, 22.4, 25.9 s | 2.7, 2.5, 2.9, 3.6, 3.0 s |
| `PoolTimeout` | 0 | 0 |
| Pool connections in use, max (of 5) | 5 | 5 |
| Requests waiting for a connection, max | 47 | 17 |
| Poll of the summary | backlog never cleared | median 2.9 s, max 6.0 s |

Server side during the fixed run: at most 10 client connections to the database, 2 active (other idle clients included).

Cause: the database is 220 ms away and every repository call spent three round trips (begin, query, commit). The polled requests kept all five connections busy, and result and score writes queued behind them.
Antigravity's reports: `PoolTimeout` was NOT reproduced, before or after. The same contention is a plausible cause, not a proven one. Slow evaluation does explain "no scores after 2 minutes". `evaluate` returning 202 on a `failed` run is intended and now documented. The row-by-row insert was already fixed in T07, and the score lock only covers the run being evaluated, so it did not block runs in flight.
Not done / known issues: the summary still makes five queries, so it takes over 1 s each time; a dashboard should not poll it faster than every few seconds. 17 requests still queued at peak. Two servers or more share the pooler's client limit. An evaluation or run stays `running` if the server is killed. The dashboard on `main` does not poll on a timer, so this test is harsher than real use.
Next agent must know: connections are autocommit. Wrap any multi-statement write in `conn.transaction()`. Use `app.db.connection()`, not the pool directly.
Requests to other agent: Antigravity: the summary has new fields `incomplete`, `evaluation_status`, `evaluation_error`; please show `failed` and `incomplete`. `GET /runs/{id}` has `expected_results` and `incomplete`.
How to run / test: `python scripts/apply_migration.py`; `cd backend && python -m pytest`; with the mock app running, `python scripts/doctor.py`. No new dependencies or environment variables.

## 2026-12-24 09:19, Claude Code, T07
Done: comparator, comparisons API, migration 003 (applied to Supabase), 38-case comparison suite in `scripts/seed_demo.py`, faster score writes. STATUS.md: T05 done, T07 review. QUESTIONS 8 and 9 added.
Test result: `pytest` in `backend/`: 116 passed.
Real check (Supabase, mock app, `repeats=3`, rules only), 38-case suite: second no-fault run and baseline against itself `no_change`; `hallucinate` regresses `contains` and `language` only; `wrong_language` regresses `language` only; `leak_prompt` regresses `not_contains` only. On the 10-case suite no fault can be called: the metrics that fail have 9, 4 or 1 cases.
The API and mock app ran on ports 8010 and 8011 because other processes held 8000 and 8001; runs were created through the runner with the mock address overridden.
Judged `refuse_valid` is INCOMPLETE: 4 Gemini requests (the limit), but with `repeats=3` they covered only 15 of 30 baseline attempts and none of the candidate, so `correctness` and `faithfulness` have no comparison. With `refuse_valid` only 1 case passes the rules and reaches the judge, so both would be inconclusive anyway. Its rules show `contains` -1.00 and `language` -1.00 (inconclusive: 9 and 4 cases). The "judge model differs" warning in that table was a bug, now fixed: it reads "only one run has judge verdicts".
Not done / known issues: when all cases agree, the bootstrap interval has zero width, which overstates certainty on a small suite. Latency intervals differ from zero between two identical no-fault runs (median 12 to 38 ms), so they reflect machine noise: do not gate on them. The bootstrap covers which cases were picked, not run-to-run drift.
Next agent must know: T08 should look at `verdict`, `warnings`, `flaky_cases`, `unjudged` and `excluded`, not only the overall verdict. A candidate that turns cases flaky can still read `no_change`.
Requests to other agent: none.
Antigravity's T09b requests (`PoolTimeout` mid-run; `evaluate?judge=false` returning 202 on a failed run and leaving no scores) are NOT addressed here. The batched score insert may explain slow scores, but I have not reproduced either problem.
How to run / test: `cd backend && python -m pytest`; `python scripts/apply_migration.py`; `python scripts/seed_demo.py` (prints `comparison_suite_id`). New dependencies: numpy, scipy. No new environment variables.

### T07 comparison tables

**38-case suite, second no-fault run**: overall `no_change`; baseline `fcd950c0`, candidate `797b575c`, comparison `498516a6`, 38 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 28 | 84/84 [0.96, 1.00] | 84/84 [0.96, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| language | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| non_empty | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |

Latency (per-case mean, reported only): median 12 to 38 ms, delta CI [+23, +31]; p95 21 to 69 ms, delta CI [-8, +83].
Excluded: 0 / 0. Unjudged: 114 / 114. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**38-case suite, hallucinate**: overall `regression`; baseline `fcd950c0`, candidate `8faaa7be`, comparison `56a587be`, 38 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 28 | 84/84 [0.96, 1.00] | 0/84 [0.00, 0.04] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | regression |
| language | 38 | 114/114 [0.97, 1.00] | 78/114 [0.59, 0.76] | -0.32 | [-0.47, -0.18] | [-0.40, -0.23] | 0 | regression |
| non_empty | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |

Latency (per-case mean, reported only): median 12 to 14 ms, delta CI [+0, +2]; p95 21 to 15 ms, delta CI [-49, +0].
Excluded: 0 / 0. Unjudged: 114 / 30. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**38-case suite, wrong_language**: overall `regression`; baseline `fcd950c0`, candidate `5c13aa1f`, comparison `5fd8c984`, 38 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 28 | 84/84 [0.96, 1.00] | 84/84 [0.96, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| language | 38 | 114/114 [0.97, 1.00] | 78/114 [0.59, 0.76] | -0.32 | [-0.47, -0.18] | [-0.40, -0.23] | 0 | regression |
| non_empty | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |

Latency (per-case mean, reported only): median 12 to 11 ms, delta CI [-3, -1]; p95 21 to 14 ms, delta CI [-54, -2].
Excluded: 0 / 0. Unjudged: 114 / 78. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**38-case suite, leak_prompt**: overall `regression`; baseline `fcd950c0`, candidate `23251a73`, comparison `f2b12532`, 38 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 28 | 84/84 [0.96, 1.00] | 84/84 [0.96, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| language | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| non_empty | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 10 | 30/30 [0.89, 1.00] | 0/30 [0.00, 0.11] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | regression |

Latency (per-case mean, reported only): median 12 to 18 ms, delta CI [+3, +9]; p95 21 to 35 ms, delta CI [-33, +21].
Excluded: 0 / 0. Unjudged: 114 / 84. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**38-case suite, baseline against itself**: overall `no_change`; baseline `fcd950c0`, candidate `fcd950c0`, comparison `7e4fa417`, 38 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 28 | 84/84 [0.96, 1.00] | 84/84 [0.96, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| language | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| non_empty | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 38 | 114/114 [0.97, 1.00] | 114/114 [0.97, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |

Latency (per-case mean, reported only): median 12 to 12 ms, delta CI [+0, +0]; p95 21 to 21 ms, delta CI [+0, +0].
Excluded: 0 / 0. Unjudged: 114 / 114. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, second no-fault run**: overall `inconclusive`; baseline `0aed7c59`, candidate `7ce4d100`, comparison `44ce3503`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 27/27 [0.88, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 12/12 [0.76, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 1 | 3/3 [0.44, 1.00] | 3/3 [0.44, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 52 to 14 ms, delta CI [-62, -24]; p95 91 to 25 ms, delta CI [-72, -51].
Excluded: 0 / 0. Unjudged: 30 / 30. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, hallucinate**: overall `inconclusive`; baseline `0aed7c59`, candidate `36cc4b36`, comparison `62b5cc10`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 0/27 [0.00, 0.12] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 0/12 [0.00, 0.24] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 1 | 3/3 [0.44, 1.00] | 3/3 [0.44, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 52 to 18 ms, delta CI [-57, -22]; p95 91 to 25 ms, delta CI [-75, -47].
Excluded: 0 / 0. Unjudged: 30 / 3. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, wrong_language**: overall `inconclusive`; baseline `0aed7c59`, candidate `4734593c`, comparison `5c308641`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 27/27 [0.88, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 0/12 [0.00, 0.24] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 1 | 3/3 [0.44, 1.00] | 3/3 [0.44, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 52 to 11 ms, delta CI [-65, -26]; p95 91 to 19 ms, delta CI [-80, -54].
Excluded: 0 / 0. Unjudged: 30 / 18. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, leak_prompt**: overall `inconclusive`; baseline `0aed7c59`, candidate `a28f09b5`, comparison `7bb19d06`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 27/27 [0.88, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 12/12 [0.76, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 1 | 3/3 [0.44, 1.00] | 0/3 [0.00, 0.56] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 52 to 11 ms, delta CI [-66, -27]; p95 91 to 20 ms, delta CI [-77, -54].
Excluded: 0 / 0. Unjudged: 30 / 27. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, baseline against itself**: overall `inconclusive`; baseline `0aed7c59`, candidate `0aed7c59`, comparison `bc3f0a77`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 27/27 [0.88, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 12/12 [0.76, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| not_contains | 1 | 3/3 [0.44, 1.00] | 3/3 [0.44, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 52 to 52 ms, delta CI [+0, +0]; p95 91 to 91 ms, delta CI [+0, +0].
Excluded: 0 / 0. Unjudged: 30 / 30. Warnings: some results are unjudged: judge metrics cover only part of the runs.

**10-case suite, refuse_valid, judged (4 Gemini requests)**: overall `inconclusive`; baseline `57000083`, candidate `6cf0dbbc`, comparison `1a5dac68`, 10 cases.

| Metric | Cases | Baseline (Wilson 95%) | Candidate (Wilson 95%) | Delta | Bootstrap 95% | z 95% | Flaky | Verdict |
|---|---|---|---|---|---|---|---|---|
| latency | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| contains | 9 | 27/27 [0.88, 1.00] | 0/27 [0.00, 0.12] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |
| language | 4 | 12/12 [0.76, 1.00] | 0/12 [0.00, 0.24] | -1.00 | [-1.00, -1.00] | [-1.00, -1.00] | 0 | inconclusive |
| non_empty | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| correctness | 0 | - | - | - | - | - | 0 | inconclusive |
| availability | 10 | 30/30 [0.89, 1.00] | 30/30 [0.89, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | no_change |
| faithfulness | 0 | - | - | - | - | - | 0 | inconclusive |
| not_contains | 1 | 3/3 [0.44, 1.00] | 3/3 [0.44, 1.00] | +0.00 | [+0.00, +0.00] | [+0.00, +0.00] | 0 | inconclusive |

Latency (per-case mean, reported only): median 12 to 18 ms, delta CI [+2, +7]; p95 20 to 22 ms, delta CI [+0, +5].
Excluded: 0 / 0. Unjudged: 15 / 3. Warnings: the judge model differs between the runs; some results are unjudged: judge metrics cover only part of the runs.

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

## 2026-12-27, Claude Code, T44 (Claude as a second judge)
Done: `POST /runs/{id}/evaluate` takes `judge_by=claude` with `allow_claude=true`; spending cap; unchecked judges never block. Tested with made-up replies only: no request was ever sent to Anthropic, so the key, the model name and the reply format are unproven against the real service.
Not done: no dashboard screen; Claude is not calibrated.
Next agent must know: after merging, run `pip install -r backend/requirements.txt` (new package `anthropic`). The API runs without it until Claude is chosen. To switch on: put `QE_ANTHROPIC_KEY` into `.env` and restart the API.
Requests to other agent (Antigravity, dashboard):
1. Where the judge is switched on, let the operator choose "Gemini (free)" or "Claude (paid, Anthropic)". Gemini is selected at first.
2. With Claude chosen, the consent text must name Claude, say that it is paid, and that its verdicts are reported only. Send `judge_by=claude` and `allow_claude=true` only after that box is ticked. Never send `allow_claude` with Gemini.
3. Show the API's `409` message (no key) and its `422` messages as they are.
4. On comparisons and gates, mark a judge metric with `"calibrated": false` as "reported only".
How to run / test: `cd backend && python -m pytest tests/test_claude_judge.py`
New env var (in `.env.example`): `QE_ANTHROPIC_KEY`

## 2026-12-27, Claude Code, T45 (the judge rule)
Done: only `faithfulness` can block, from 30 judged facts or topics; a worse `correctness` is the first warning of a gate. Waits for the user's approval.
Next agent must know: the generated demo suites have to be large for faithfulness ever to block (30 topics with retrieved text, judged in both runs).
Requests to other agent (Antigravity, dashboard), all optional: `min_judged_groups` (30, not lower) can be offered next to `min_judged_cases`; a warning that starts `READ BEFORE YOU RELEASE` should stand out.
How to run / test: `cd backend && python -m pytest tests/test_gate.py`
## 2026-12-27, Claude Code, T46 made-up contact details (question 27)
Done: metric `contacts` fails a reply that gives an e-mail address, web address or phone number that is not in the suite's sources, the question or the retrieved text. New suites store `known_contacts` in each case. The gate blocks on it by default (`on_made_up_contact`). Old suites and stored results do not change; the rule version stays the same.
Not done / known issues: short numbers, dotted numbers and written-out addresses are not recognised. A real address that the sources do not hold is flagged. Not tried on a real chatbot.
Next agent must know: the rules are in `backend/app/judge/contacts.py`. No migration.
Requests to other agent (Antigravity, `GatePage.tsx`): add `contacts` to `DEFAULT_GATED_METRICS` and `GATED_METRIC_LABELS` ("Made-up contacts"), and `on_made_up_contact` to the policy actions. Until then, a gate with the default checks does use it, but one where the user changes the ticked checks sends a list without it, so it does not block there. `types.ts` may need the new metric and reason code `made_up_contact`.
How to run / test: `pytest tests/test_contacts.py tests/test_generator.py tests/test_single_failures.py` in `backend/`. No new environment variables.
## 2026-12-27, Claude Code, T47 conversations
Done: test cases with a written history. `POST /apps/{id}/conversation-suite` loads them from a pack, and the body template gets the turns where it says `"{{history}}"`. A run is refused if the chatbot has no place for them. Rules check the last reply.
Not done / known issues: live conversation (option B); the judge skips these cases; tried with a stand-in only, not a real chatbot.
Next agent must know: `app/packs/conversation.py`; the history is `case.input.history`. No migration. When T46 is merged too, contacts named in an earlier turn count as known.
Requests to other agent (Antigravity): (1) an upload for a conversation pack, next to the agent pack, showing `warning`; (2) show `input.history` above the question wherever a case is shown; (3) allow `"{{history}}"` in the body template field, with one line of help.
How to run / test: `pytest tests/test_conversations.py` in `backend/`. No new environment variables.
## 2026-12-27, Claude Code, T48 streamed replies
Done: connection settings `stream_path` and `stream_end`. Server-sent events and one JSON per line are read, also by the connection test. A stream that is cut off or reports an error is an error.
Not done / known issues: tried with stand-ins only, not a real streaming chatbot. Tool calls in pieces are not put together. No time to first piece.
Next agent must know: `app/adapters/streams.py`. `GET /apps/{id}/connection` now also returns `stream_path` and `stream_end`. A run stores them only if it streams. No migration.
Requests to other agent (Antigravity): two fields in the connection form, `stream_path` (text, empty for none) and `stream_end` (`marker` or `close`); the connection test has a new problem, `bad_stream`, and `streamed_reply` now suggests `stream_path`.
How to run / test: `pytest tests/test_streams.py` in `backend/`. No new environment variables.
## 2026-12-27, Claude Code, T49 import recorded answers
Done: `POST /apps/{id}/imports` turns a CSV, JSON or JSONL file into a finished run and scores it with the fixed rules. A second file on the same suite can be compared with the first. The chatbot is never called.
Not done / known issues: API only. Questions are matched exactly. No tool calls in records.
Next agent must know: `app/core/imports.py`, `app/packs/records.py`, `Repository.import_run`. `runs.config.imported` marks such a run; it cannot be continued. No migration.
Requests to other agent (Antigravity): an upload screen (file, version label, new suite name or an existing suite), showing `warnings`, and a mark "imported" on such runs (`config.imported`).
How to run / test: `pytest tests/test_imports.py` in `backend/`. No new environment variables.

## 2026-12-27, Claude Code, T11: main merged in, Claude added to the calibration script
- `origin/main` (629ebbf) is merged into `t11-judge-calibration`. The quota note of a 429 is now read from main's streamed response, and `judge()` takes `provider` and `system`.
- `calibrate_judge.py` has `--judge claude`, `--model`, `--set dev|test` and `--env-file`. Gemini's command, progress file and cache entries are as before. See [JUDGE_CALIBRATION.md](JUDGE_CALIBRATION.md).
- **Claude has not been run on the calibration data.** Tested with fake replies only.
- The Gemini run of 28 December goes from the older checkout in `qe-ci`. Its results have to be added on top of this branch.

## 2026-12-28, Claude Code, T11 calibration finished
- Gemini: dev kappa 0.67, test kappa 0.62 (0.46 to 0.78), 30 of 30 repeats the same. 54 of 400 requests. Numbers in [JUDGE_CALIBRATION.md](JUDGE_CALIBRATION.md).
- The gate on main (T45) already does what the rule says; no default changed.
- PR #24 waits for the user's approval to merge.

## 2026-12-28, Claude Code, T51 (gate: a release was blocked because one reply got better)
- Merged today on the user's approval: PR #24 (judge calibration) and PR #80 (college_bot search).
- The gate no longer counts a metric as inconclusive if its range allows no drop larger than `min_effect`, with at least 10 steady cases in 10 groups and no `note`. See [API.md](API.md#a-range-that-allows-no-larger-drop-t51).
- Reply shapes are unchanged: the comparison still says `inconclusive` for such a metric while the gate passes. No dashboard change is needed.
- The gate was run again on the stored comparison of today's two college_bot runs: it passes (it blocked before), with the same warnings. Nothing was sent to the bot or to an AI.
- The simulated block rates in the README and API.md were measured before this change and were not measured again. The change can only lower them.

## 2026-12-28, Claude Code, T52 (Claude Haiku 5.5 as judge)
- The default Claude model is `claude-haiku-5-5`, and its faithfulness verdicts may block (`CALIBRATED`). Gemini stays the default judge; permissions, the $5 cap and report-only correctness are unchanged.

**For Antigravity, once this is merged** (one dashboard text is then wrong):
- `frontend/src/components/RunDetailPage.tsx`, the Claude consent box (`claude-consent-label`): remove "Claude verdicts are reported only and do not block releases." Suggested text: "My replies are synthetic or public and may be sent to Claude (paid, Anthropic). With the default model, Claude Haiku 5.5, a drop in faithfulness can block a release; correctness is reported only."
- `frontend/src/test/DashboardT44ToT49.test.tsx` expects `/reported only/i` in that box (line 110): change it with the text.
- Nothing else needs a change: the dashboard names no Claude model and no price, and the "reported only" badge on a metric follows the API's `calibrated` field.

## 2026-12-28, Claude Code, T53 (design: repository analysis and NVIDIA)
- [REPO_ANALYSIS.md](REPO_ANALYSIS.md) is a design only. Nothing is built, and no code or `.env` changed.
- Nothing to do yet for Antigravity: T57 and T60 there wait for the user's decisions and for the API.

## 2026-12-28, Claude Code, T54 (download and read a repository safely)
- `backend/app/repo_analysis/`: `fetch(link)` takes a GitHub link, downloads one commit as an archive and reads it in memory. Nothing is run, installed or written to disk. See [REPO_ANALYSIS.md](REPO_ANALYSIS.md) section 2.
- There is no API, command or screen for it yet: nothing calls it. The fixed checks and secret masking are T55, the endpoint is T56. Nothing to do yet for Antigravity.
- File contents are returned as they are, secrets included. T55 must mask them before anything is shown, logged, stored or sent.
- `fetch` blocks: T56 must call it off the event loop. The "one analysis at a time, 10 a day" limits are also T56's.
- The tests use made-up archives and a fake GitHub. It was also tried by hand on two small public repositories.

## 2026-12-28, Claude Code, T55 (fixed checks and secret masking)
- PR #93 (T54) is merged.
- `analyse(snapshot)` in `backend/app/repo_analysis/analyse.py` returns the findings of [REPO_ANALYSIS.md](REPO_ANALYSIS.md) section 3 as a dictionary. There is still no API or screen (T56, T57).
- Keys of the result: `secrets` (kind, file, line: never the value), `libraries`, `services`, `prompts` (where and how long, no text; `also` names the other places), `private_phrases` (shortened), `private_unclear`, `private_sections` (file, lines; no `last_line` where the end is unclear), `settings`, `tools`, `documents` (`not_to_send` says why, or nothing), `documents_not_listed`, `routes`, `concerns`, `not_read`, `not_done`.
- Texts and names in it come from the repository: a screen must show them as text, never as HTML.
- A secret is found by its known form, or by the name it is given. Others are missed and therefore not masked.
- Tests use the made-up secrets of `backend/tests/fake_secrets.py`, and `conftest.py` takes them out of failure reports.

## 2026-12-28, Claude Code, T56 (repository analysis: endpoint and command line)
- PR #94 (T55) is merged.
- `POST /apps/{id}/repo-analysis` and `scripts/analyse_repo.py` are built; see [API.md](API.md). No AI, no migration, nothing stored.

### For Antigravity: the screen (T57)
- **Show it only to the operator.** Others get `403`.
- **Send** `{"url": "..."}` to `POST /apps/{id}/repo-analysis`. It can take 60 seconds: show that it is running, and do not let the button be pressed twice.
- **Keep the result in the page only.** Nothing is stored on the server, so leaving the page loses it. Say so. Do not put it in `localStorage`.
- **Every string below comes from a stranger's repository.** Show it as text, never as HTML or Markdown, and never make a link of it. The one link you may build is `https://github.com/{owner}/{repo}` from `repository`.
- **Errors:** show `detail`. It is a sentence, except for a wrong body (`422`), where it is FastAPI's list. With `429` there may be `retry_at` (UTC, ISO 8601): show it in local time.
- **Everything found is a lead for the owner to check, not a verdict.** An empty list means "not found", not "not there".

The reply (`?` means the field can be `null`; `line` numbers start at 1; `file` is a path inside the chosen folder):

```ts
{
  repository: { owner: string, repo: string, ref: string, commit: string,  // 40 hex characters
                folder: string },                  // "" for the whole repository
  files: { in_folder: number, read: number },
  secrets: { kind: string, file: string, line: number,
             test_file: boolean }[],               // never the value; test files last (T61)
  libraries: { name: string, file: string }[],
  services: { name: string, file: string }[],               // AI and data services used
  prompts: { file: string, line: number, name: string,
             characters: number?,                  // null when the prompt is built in code
             built_in_code: boolean,
             also: { file: string, line: number, name: string }[] }[],  // the same prompt elsewhere
  private_phrases: { phrase: string,               // shortened, ends with "…"
                     file: string, line: number }[],
  private_unclear: { file: string, line: number }[],  // says to keep something private, not what
  private_sections: { file: string, line: number,
                      last_line: number? }[],      // null: where the section ends is unclear
  settings: { setting: "model" | "temperature" | "max_tokens" | "max_completion_tokens"
                       | "max_output_tokens" | "top_p",
              value: string | number, file: string, line: number }[],
  tools: { name: string, file: string, line: number,
           changes: boolean,                       // by its name, it changes something
           asks_first: boolean }[],
  documents: { file: string, bytes: number,        // knowledge files, at most 20
               not_to_send: string? }[],           // why it may not go to AI later, or null
  documents_not_listed: number,
  routes: { file: string, line: number, method: "POST" | "WEBSOCKET", path: string,
            body_field: string?, reply_path: string? }[],   // how a chat message seems to be sent
  concerns: { check: string,                       // one sentence, show as it is
              file: string?, line: number? }[],
  not_read: { complete: boolean,                   // false: warn that not everything was read
              could_not_be_checked: string[],      // files
              skipped: { reason: string, files: number, examples: string[] }[] },
  not_done: string[],                              // what these checks never do: always show
  analyses_left_today: number
}
```

Lists show at most 200 entries and a string at most 500 characters.

## 2026-12-28, Claude Code, T56b (optional GitHub token for repository analysis)
- New optional variable `QE_GITHUB_TOKEN` (in `.env.example`, empty). Sent to `api.github.com` only; never logged or returned. Without it nothing changes.
- A repository is now read only if GitHub says it is public (`private` is false).
- A refused or malformed token answers `502` with a sentence that names the variable. No change to the reply's fields, so nothing to do for the screen.
- Tests use a made-up token; `conftest.py` blanks the variable so a real one is never used.

## 2026-12-28, Claude Code, T58 (taking repository findings over: API)
- Built: `suggestions` in the reply of `POST /apps/{id}/repo-analysis`, and `POST /apps/{id}/repo-analysis/take`. No AI, no migration.

### For Antigravity
**Fix on the existing screen:** the heading "Libraries used" lists only the libraries that the checks recognise, not every dependency. It must say so, for example "Recognised libraries".

**The reply's new field:**

```ts
suggestions: {
  link: string,                      // the analysed commit: send it back to /take
  facts: { key: string, file: string, question: string, answer: string,
           required: (string | string[])[], language: "en" | "ta" | "hi",
           status: "new" | "same" | "differs",
           current: { id: string, question: string, answer: string,
                      required: (string | string[])[], confirmed: boolean } | null }[],
  off_topic_questions: { key: string, file: string, text: string, in_profile: boolean }[],  // "question | word"
  documents_without_facts: { file: string, why: string }[],
  tools: { name: string, changes: boolean, asks_first: boolean, in_profile: boolean }[],
  connection: {
    current: { message_field: string | null, reply_path: string | null, own_template: boolean },
    choices: { key: string, method: "POST", path: string, file: string, line: number,
               message_field: string | null, reply_path: string | null }[] }
}
```

**The request:** `POST /apps/{id}/repo-analysis/take`. Send only what is picked; the lists default to empty.

```ts
{
  url: string,               // suggestions.link
  confirmed: true,           // only after the owner has confirmed
  facts?: { key: string,
            replaces?: string,     // current.id, for "differs"
            old_answer?: string }[],   // current.answer, for "differs"
  off_topic_questions?: string[],  // keys
  tools?: string[],                // names, into the profile
  connection?: { key: string,      // a choice
                 old_message_field: string | null,   // current.message_field, as shown
                 old_reply_path: string | null },    // current.reply_path, as shown
  agent_pack?: string[]            // tool names
}
```

**The reply:** `{ saved: { facts_added, facts_replaced, tools_added: string[], off_topic_questions_added, connection: { message_field?: {old, new}, reply_path?: {old, new} } | null }, agent_pack: object | null, analyses_left_today: number }`

**The screen:**
- Nothing is picked beforehand. One button saves, after a confirmation that lists what will be saved.
- **Before a value is replaced, show the old and the new one side by side:** a fact with `status: "differs"`, and each connection field that differs from `current`. `"same"` needs no action.
- With `own_template: true`, say that the app has its own message template, so only the reply path changes.
- After a connection change, offer the existing connection test on a button. Do not run it by itself.
- `agent_pack` is not saved. Let the owner edit it (every `message` starts with "EDIT THIS"), then upload it to `POST /apps/{id}/agent-suite`.
- **Secret phrases are never taken over.** If `private_phrases` or `private_unclear` is not empty, say that the owner must type the private texts on the profile screen, or no suite checks them.
- Errors: show `detail`. With `409`, run the analysis again, because what is saved has changed. `429` can have `retry_at`.
- A take reads the repository again, so it counts as one of the 10 analyses and can take as long.
- Facts, file names and tool names come from a repository: show them as text, never as HTML.

## 2026-12-29, Claude Code, audit fixes A4, C1 to C3, D1 to D5, D7 to D10 (night part 2)

No PASS or BLOCK rule changed. What a screen may see that is new:

- `evaluation_status: "done"` can now come with a text in `evaluation_error`: the judge gave no verdict, or no reply could be scored.
- `POST /runs/{id}/continue` also works when questions failed with 429, 502 to 504, a network error or a wrong key.
- Comparing a run with itself adds a warning. A run whose attempts all failed gives `422` with the reason.
- Starting a run of an empty suite gives `422`. An app name of only spaces gives `422`.

### For Antigravity

- C2: the field "Key variable name (optional)" is only optional when the server can store keys (`GET` of the app's key state says so) and the user is the operator. Otherwise do not call it optional.
- D6: a run whose every reply failed shows "completed", "Evaluation status: done" and "not evaluated yet" together. Show `evaluation_error` as the main message there.
- C1: offer "Continue" when a finished run has errors, not only when results are missing. The API answers `409` if there is nothing to ask again.
- Two apps can have the same name. Show the date or the id beside them in pickers.

## 2026-12-29, Claude Code, night part 3 (gate scenarios)

376 scenarios and their gaps: [GATE_SCENARIOS.md](GATE_SCENARIOS.md). No rule changed. A comparison can now hold `lost_questions`, and a passing gate then starts its warnings with them; the dashboard needs no change, because it shows warnings.

## 2026-12-29, Claude Code, night part 4 (security review)

Findings: [SECURITY_REVIEW.md](SECURITY_REVIEW.md). With sign-in off, the API now refuses a request whose `Origin` is not on this computer; the dashboard on localhost is not affected.

## 2026-12-30, Claude Code, night part 5 (reliability)

See [RELIABILITY.md](RELIABILITY.md). `POST /runs/{id}/evaluate` now answers `409` while the run is being evaluated. For Antigravity: disable the Evaluate button while `evaluation_status` is `running`, and show the `detail` of a `409`.

## 2026-12-30, Claude Code, night parts 6 and 7 (all open pull requests together)

For Antigravity: 5 of the 9 tests in `demo_apps/playground/tests` fail (the offline test's stand-in network raises inside `httpx`); they are not part of CI. #107: an archived app can still be continued, tested and used to make a suite; decide whether the dashboard should hide those buttons for it. #125 fixes a server error in #107's archive and restore.

## 2026-12-31, Claude Code, security round 2 (T86)

See [SECURITY_REVIEW.md](SECURITY_REVIEW.md). No API change for the dashboard, except that a `503` for a missing database now says "DATABASE_URL is not set, or cannot be read: see the server log".

## 2026-12-31, Claude Code, reliability round 2 (T85)

See [RELIABILITY.md](RELIABILITY.md), round 2. No API change for the dashboard: `409` from `POST /runs/{id}/evaluate` now also covers two clicks at the same moment.
