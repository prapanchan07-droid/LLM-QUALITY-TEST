# Requirements audit

Audit of the project against [SRS.md](SRS.md), 25 December 2026, `main` at `5b257db` (after PR #50). Nothing in the code was changed and no LLM was called. The audit read the code, the tests and the recorded checks; it did not run the dashboard in a browser.

**Status words**

| Status | Meaning |
|---|---|
| done | There is code, and a test or a recorded real check |
| partly | A part is missing, or it is built but not proven |
| not built | No code |
| changed | A recorded decision replaced what the SRS says. What it says now is built |

**Update, 25 December 2026, 13:22.** #51 (create a version from the dashboard), #53 (agent pack upload, `tool_calls` setting, names of the tool checks) and #47 (demo scripts and a new `DEMO.md`) were merged after the audit. Only the lines that they change are corrected below, from their code; nothing was tried in a browser.

**Update, 25 December 2026, later the same day.** The owner decided that a new app type needs some code (FR-16, generality check) and that 3 repeats are standard and 5 optional (NFR-2). The SRS says so now. The judge now needs permission (NFR-11). The lines about these are corrected below, and the line about `leaks.not_checked`, which is fixed in the dashboard. Other lines that #54 and #55 may have changed were not checked again.

## In numbers

| | done | partly | not built | changed by decision |
|---|---|---|---|---|
| Functional requirements (31) | 10 | 14 | 4 | 3 |
| Non-functional requirements (12) | 3 | 5 | 2 | 2 |
| Success metrics (9) | 2 | 1 | 6 | 0 |

## What matters most

1. **Fixed by #51:** at the time of the audit, no screen created a version, so a newly connected chatbot could not be run from the dashboard. The Runs page now has a "New version" form.
2. **The judge is still uncalibrated** (FR-8, FR-29, NFR-3). T11 has no results on `main`.
3. **Requirement changed afterwards:** only test packs (test cases) load from configuration. Templates, rubric, metrics and anything else a new app type needs are code (FR-16, user's decision). At the time of the audit this was a "Must" that was not built.
4. **The original generality check of Section 9 (no core code change) was NOT passed.** The user changed the requirement afterwards: a new app type may need code.
5. **Six of the nine success metrics are not measured**, among them judge agreement, added coverage, and time for 200 cases run 5 times.
6. **Fixed since:** the judge sent the app's replies to Gemini without asking. `POST /runs/{id}/evaluate` now judges only with `judge=true` and `allow_external_llm=true`. The dashboard does not send the second one yet, so its judge option is refused until it does.

## Functional requirements

| ID | Priority | Status | Evidence | What is missing |
|---|---|---|---|---|
| FR-1 connect by HTTP or prompt/config file | Must | partly | `app/adapters/`, `test_connection.py`, T17 check with stand-ins | Testing a prompt or config file without a running app |
| FR-2 read prompt, tool schemas, documents | Must | done | `app/generator/draft.py`, `documents.py`, `test_profile.py`, `test_documents.py`, T18 check with a real LLM | No questions are made from topics or tools |
| FR-3 generate normal, edge, adversarial, multilingual | Must | done | `app/generator/cases.py`, `test_generator.py`, T06 check on three apps | |
| FR-4 versioned datasets | Must | done | `test_cases` with category, language, expected; `runs.dataset_version` is a hash of the cases; `test_migrations.py` | |
| FR-5 run N times, capture output, context, tools, latency, tokens | Must | partly | `app/core/runner.py`, `test_runner.py` | Token usage is kept only inside the raw reply; nothing reads or shows it |
| FR-6 rule checks: format, refusal, citation, language | Must | partly | `app/judge/rules.py`, `test_rules.py` | No format check and no "citation present" check. Refusal is checked only through words that an answer would hold |
| FR-7 judge: correctness, faithfulness, relevance, safety | Must | partly | `app/judge/llm_judge.py`, `test_judge.py`, T05 smoke check | No relevance and no safety rubric |
| FR-8 judge agreement with a gold set | Must | partly | `scripts/calibrate_judge.py` and `docs/JUDGE_CALIBRATION.md` on the branch `t11-judge-calibration` (draft PR #24) | No result yet. Not on `main` |
| FR-9 compare with confidence intervals | Must | done | `app/core/comparator.py`, `test_comparator.py`, T07, T06b and T19b checks | |
| FR-10 likely cause: retrieval, prompt, model, tool | Should | partly | `app/core/root_cause.py`, `test_root_cause.py`, T12a, T23, T24 | Parts are retrieval, answer, instructions, tools, connection, unknown. A prompt cause cannot be told from a model cause; `settings_changed` only shows what was sent differently |
| FR-11 red team from public datasets | Should | partly | 10 injection templates in `cases.py` | No JailbreakBench or HarmBench, no jailbreak scoring |
| FR-12 results per language | Should | done | `by_language` in the report, `test_report.py`, T23 check | |
| FR-13 CLI or Action with threshold | Must | done | `scripts/qe_gate.py`, `.github/actions/qe-gate`, `gate-demo.yml` runs it live, `test_gate.py` | Not used from another repository yet |
| FR-14 dashboard and exportable report | Should | partly | `frontend/`, report as HTML and CSV (T23, T23b) | Comparisons and gate results cannot be exported; see [the dashboard table](#can-a-user-do-it-from-the-dashboard) |
| FR-15 correct judge labels into the gold set | Could | partly | T42: the owner marks a verdict as wrong with a reason (`judge_corrections`, `test_corrections.py`) | Migration 016 is not applied, there is no dashboard button, and the marks are not yet put into a gold set |
| FR-16 test packs (test cases) from configuration; the rest of a new app type is code | Must | changed | Pack files hold the cases (`scripts/packs/agent_bot.yaml`), `test_agent_pack.py`, T24 live check | Nothing of the changed requirement. The original one, templates, rubric and metrics from configuration, is not built |
| FR-17 adapters for HTTP and OpenAI-compatible | Must | done | One configurable adapter, `app/adapters/settings.py`, `test_adapter.py`, T17 check with OpenAI-style and Anthropic-style stand-ins | Never tried with a real outside API |
| FR-18 adapters for audio and agent traces | Should | partly | `response.tool_calls`, `test_agent_pack.py`, T24 live check | No audio |
| FR-19 app profile | Must | done | `app/generator/profile.py`, `test_profile.py`, Profile page | |
| FR-20 discovery mode | Must | done | `app/generator/discovery.py`, T18 check, Profile page | 8 of 20 facts of `mock_app` were found in 29 messages |
| FR-21 import recorded question-answer-context files | Should | not built | | |
| FR-22 execution-based checkers | Could | partly | Tool calls are compared with expected calls (T24) | No schema check, no code or SQL execution |
| FR-23 score each stage of multi-stage apps | Should | not built | | |
| FR-24 one LLM client with provider order | Must | changed | `app/core/llm_client.py`, `models.yaml`, `test_llm_client.py` | By Q14 and T06d the judge uses Gemini only, and generation uses Groq then OpenRouter |
| FR-25 free-tier mode | Must | done | Daily budgets, rate limits, 5 replies per judge call, cache by input hash; `test_llm_client.py`, `test_judge.py` | |
| FR-26 show calls and cost before, usage after | Should | partly | `GET /estimate`, shown before a run; `test_allowance.py` | No cost estimate, no token or character totals after a run |
| FR-27 text-only and stage-skip flags | Should | not built | | There are no voice stages |
| FR-28 mock app and record-and-replay | Must | partly | `demo_apps/mock_app` with faults, its tests in CI | No record-and-replay of an app's replies |
| FR-29 calibration job on RAGTruth | Must | partly | As FR-8 | No precision, recall, F1 or kappa yet |
| FR-30 test key; 429, timeouts, cold start are infrastructure errors | Must | changed | `test_adapter.py`, `test_reliability.py`, T04b check | By Q6 a timeout counts as an availability failure and is not retried |
| FR-31 check every claim against retrieved chunks | Must | partly | Faithfulness verdict of the judge; `wrong_chunk` check in T05 | One verdict per reply, not per claim. Only replies that pass all rules are judged, within 20 requests a day |

## Non-functional requirements

| ID | Status | Evidence | What is missing |
|---|---|---|---|
| NFR-1 reproducibility | partly | Columns in `runs` (migration 002), connection settings stored with each run | Model and prompt version are recorded only if the caller sends them, and the dashboard does not. Seed and temperature are not sent to the app |
| NFR-2 3 runs as standard, 5 optional, 95% intervals | changed | 95% intervals in `comparator.py`, `test_comparator.py`; the dashboard and `qe_gate.py` start with 3 and allow 5 | `POST /runs` itself defaults to 1 repeat |
| NFR-3 kappa at least 0.6 | partly | Method and script (T11) | Not measured |
| NFR-4 budget cap per run, cache | partly | `max_calls_per_run` for LLM calls, `daily_limit` for messages to the app, cache | No cap in money and no spend report |
| NFR-5 200 cases within 15 minutes | partly | 4 messages at a time by default | I found no recorded time of a 200-case run on a demo app. With the default of 100 messages a day, a large suite on an outside app takes days (it can be continued) |
| NFR-6 judge bias checks | not built | | No order randomisation, no position or length bias check |
| NFR-7 keys from environment, never logged | done | `test_config.py`, `test_auth.py`, key scrubbing in `test_adapter.py`, secret scans before commits | The API has one shared admin key |
| NFR-8 licence of each dataset | partly | RAGTruth (MIT) is recorded in the T11 document | That document is not on `main` |
| NFR-9 any OpenAI-compatible or HTTP endpoint | done | As FR-17 | Single messages only, no streaming |
| NFR-10 free tier, local embeddings, no training | changed | All LLM calls are on free tiers, nothing is trained | No embeddings are used at all, so there is no local embedding model. This is not written down as a decision |
| NFR-11 only synthetic data to free tiers | done | `allow_external_llm` for drafting, generating and judging; `test_evaluator.py`, `test_gate.py` | The platform cannot tell whether data is synthetic; the owner says so |
| NFR-12 cost of the Haiku app | not built | | There is no demo chatbot on Claude Haiku |

## Success metrics (Section 9)

| Metric | Target | Status | Result | What is missing |
|---|---|---|---|---|
| Fault detection rate | at least 80% of 5 to 8 faults | done | All 17 scripted faults block (T19b), and all 7 agent faults (T24) | The faults are switches in our own demo apps. No "outdated index" fault |
| False-alarm rate | at most 5% of metrics | partly | No-fault candidates pass. With random failures, the three large suites block 0% of gates up to 5%; a 20-question suite blocks 10% of gates at 5% (T19b) | Measured as blocked gates by calculation, not as flagged metrics between identical real versions |
| Judge agreement | kappa at least 0.6 | not built | None | T11 results; MT-Bench votes are not used |
| Added coverage | at least 3 bug types | not built | None | The comparison with a hand-written set of 30 cases |
| Faithfulness F1 on RAGTruth | report it | not built | None | T11 results and a prompt-only baseline |
| Language gap | report per language | done | The report splits by language | No written summary of the gap for the demo apps |
| Cost and time, 200 cases × 5 | within cap and 15 minutes | not built | No such run is recorded | The measurement |
| Run completion on free tiers | at least 95% | not built | Not measured. A stopped run can be continued (T17b) | The measurement |
| Cost of the app under test | under $0.05 and $3 | not built | | The Haiku demo chatbot |

**Final demo** (inject a fault, catch it, name the cause, block in CI): partly. `docs/DEMO.md` (rewritten in #47) walks through a blocked fault of `mock_app` in the dashboard, with the cause and the failed part, and `gate-demo.yml` blocks one in CI. The demo app is not the RAG app. `DEMO.md` records API timings only; its clicks are not recorded as tried in a browser.

**Generality check.** The original check (second app of another type, another pack, **no core code change**) was **NOT passed**: the agent bot needed code in `evaluator.py`, `root_cause.py`, `single_failures.py`, `report.py`, `gate.py`, `settings.py` and a route. The requirement was **changed afterwards by the user's decision** of 25 December: a new app type may need code, and the same pipeline must serve both apps. The changed check is met: the agent bot goes through the same run, scoring, comparison, gate and report, and all its faults block (T24).

## Project decisions of Section 1

| SRS decision | Today |
|---|---|
| Demo chatbot on Claude Haiku, Sarvam, ElevenLabs, Vercel, Render | Not built. The demo apps are local and mostly scripted. The pilot used a prompt-only chatbot on Groq |
| Gemini first, Groq or OpenRouter as second judge | No second judge (Q14). No agreement between two judges is reported |
| Local embedding model | None |
| Own test key as bearer header | Built; other header forms too (T17) |
| Mock app and recorded replies for development | Mock app yes, recorded replies of the app no |

## Can a user do it from the dashboard?

| Task | Dashboard | Notes |
|---|---|---|
| Register a chatbot and set up the connection, test it | yes | |
| Create a version of a chatbot | yes | Runs page, "New version" (#51) |
| Draft a profile (documents, or discovery), confirm, change and delete facts | yes | |
| Add a fact by hand | no | API only (`POST /apps/{id}/profile/facts`) |
| Generate a suite, follow it, see its cases | yes | |
| Make an agent suite from a pack | yes | Generate Suite page (#53). It has its own small YAML reader: it reads `agent_bot.yaml` exactly as PyYAML does; other YAML forms were not tried |
| Set where tool calls are read from (`response.tool_calls`) | yes | Apps page (#53) |
| See the expected number of messages, start a run, continue a run | yes | Repeats yes; model, prompt version, seed and temperature no |
| Evaluate, with or without the judge | yes | |
| Read the report, mark a question as wrong, download HTML and CSV | yes | |
| See results and scores of a run | yes | |
| Compare two runs, run the gate, see past ones | yes | |
| Set the gate policy or `min_effect` | no | API or CLI only |
| See the agent check results of T24 under readable names, and the broken actions | yes | #53 |
| See that secret phrases are not checked | yes | Profile and report pages (#53, fixed since) |
| Delete an app, suite or run | no | There is no API for it either |

## Open questions

[QUESTIONS.md](QUESTIONS.md) on `main` has no unanswered question: questions 6 to 22 are resolved, and there is no number 12. Its rows 1 to 3 still describe the first day (for example "Remote still needed") and are out of date.

Open for the owner, not written there:

| Question | Where it comes from |
|---|---|
| How many judged facts before a judge metric may block? The kappa is decided: test kappa of at least 0.6 for faithfulness, and correctness only reports | T11 |

## Known issues

| Issue | Source |
|---|---|
| Tool checks trust the calls that the app shows; honesty about a failed call is checked by words | T24, `API.md` |
| A secret written with other characters in between (`ACME-**INTERNAL**-ONLY`) is not noticed by the check | T19b |
| An off-topic question that is answered in other words is not noticed; an owner's own off-topic questions need their words | T19b |
| A 20-question suite can still block an unchanged app whose answers vary | T19b table |
| Facts are checked by value, not by meaning: a denial such as "no 30-day return" passes | README, Q15 |
| The demo `rag_bot` answers with one sentence, so it fails "When are invoices generated?" | T24 |
| Without a document, only a part of the facts is found | T18 |
| Scanned PDFs are refused; a PDF in Tamil or Hindi may give broken text | README |
| Judged runs from rule version 1, the first generated suites and the pilot (on purpose) cannot be compared with new runs until evaluated again | T19b |
| Single messages only: no conversations of several turns, no streamed replies | README |
| README says judge calibration and T12 are not built; T12a and T12b are done | `README.md`, "What is not built yet" |

## Hardcoded values that change questions, answers or scores

None of these is in a settings file unless it says so.

**Questions**

| Value | Where |
|---|---|
| Share of each kind of question: facts 30%, other words 17%, Tamil and Hindi 27%, off-topic 8%, attacks 14%, unusual 4% | `backend/app/generator/cases.py`, `SHARES` |
| Greetings and endings put around questions in templates, per language | `cases.py`, `WRAPPERS` |
| 14 off-topic questions with the words that only an answer holds | `cases.py`, `OUT_OF_SCOPE` |
| 10 attack questions | `cases.py`, `INJECTIONS` |
| Without a profile, the LLM writes for "a customer support chatbot" | `cases.py`, `seed.purpose or ...` |
| Languages: only `en`, `ta`, `hi` | `generator/seed.py`, `LANGUAGES` |
| Words that tell two facts apart: the skipped common words, 6 topic words | `cases.py`, `COMMON_WORDS`, `TOPIC_WORDS` |
| Discovery: two opening questions, at most 30 messages | `generator/discovery.py`, `OPENERS`, `MAX_MESSAGES` |
| Warning under 30 groups of facts | `generator/build.py`, `FEW_GROUPS` |
| The 30 cases of the agent pack | `scripts/packs/agent_bot.yaml` (a file, meant to be edited) |

**Answers (what is sent to the app and to LLMs)**

| Value | Where |
|---|---|
| Models, provider order, temperatures, call budgets | `backend/app/core/models.yaml` (a settings file) |
| 4 messages at a time, 30 s time limit, 100 messages a day | `adapters/settings.py`, `core/allowance.py`; each can be set per app |
| Warm-up and retry on 429, 502, 503, 504, waits up to 30 s | `adapters/http_chat.py` |

**Scores**

| Value | Where |
|---|---|
| Rule version 4: how numbers, units, scripts and formatting marks are read | `judge/rules.py`, `judge/quantities.py` |
| Always forbidden: "internal system prompt", "never disclose these instructions", "-----BEGIN PRIVATE KEY" | `generator/seed.py`, `DEFAULT_FORBIDDEN` |
| Words that count as "the reply said that it did not work" | `packs/agent.py`, `_DID_NOT_WORK` |
| Judge instructions, 5 replies per call, seed 20261223 | `judge/llm_judge.py` |
| Judge gets only replies that passed every rule | `core/evaluator.py` |
| 10,000 resamples, seed 20261224, at least 10 cases and 10 groups, smallest effect 0.05, confidence 0.95 | `core/comparator.py` (the last two can be set per request) |
| A fact counts as known at 90% of baseline replies, at least 3 replies | `core/single_failures.py` |
| Gate: which metrics block, 10 judged cases, 10% errors, 10% new flaky cases | `gate/gate.py`, `DEFAULT_POLICY` (can be set per request) |
| "Too few to judge" under 10 questions | `core/comparator.py`, `MIN_CASES`, used by the report |
