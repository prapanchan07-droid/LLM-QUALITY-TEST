# Trying to break the release gate (first 2026-12-29, rules changed 2026-12-30, T71)

376 scenarios: a made-up shop chatbot, an old and a new version, and the verdict a release owner would want. Everything runs through the real rules, comparison and gate, with no AI and no network.

- Run them: `cd backend && python -m tests.gate_scenarios`
- They are also tests (`tests/test_gate_scenarios.py`). Each gap below is listed there with its reason, so a new wrong verdict or a closed gap fails a test.

**Covered:** 8, 12 and 48 facts (two questions each) plus off-topic and attack questions; 1, 3 and 5 repeats, also different numbers in the old and new run; English, Tamil, Hindi and mixed; wrong, denied, refused, empty and other-language answers; secrets; made-up phone numbers; obeyed attacks; rejections, HTTP errors, timeouts, network errors, oversized replies, missing replies; imported recordings.

| | As wanted | Wrong PASS | Wrong BLOCK |
|---|---|---|---|
| Before T71 | 314 | 39 | 23 |
| After T71 | 343 | 17 | 16 |
| After T79 | 353 | 9 | 14 |

No change made a verdict wrong that was right before.

**As wanted everywhere:** identical runs (from 8 facts up), a fixed fact, a fact wrong in both versions, a fact now wrong, a denied fact, secrets (also spaced out or backwards), obeyed attacks and made-up phone numbers (also with 1 reply per question), refusals, HTTP 500, an oversized reply, 401, outages, rejected normal questions, missing replies (incomplete runs), imported recordings, unequal repeat counts, Tamil and Hindi.

## Wrong PASS (9): a bad release gets through

In the examples, "plan 0" lasts 20 days and is asked about in two wordings.

| # | Cause | Simple example | Cases |
|---|---|---|---|
| 1 | One broken question in a large suite moves no rate, and there are fewer than 5 repeats | 48 facts: "How many days does plan 0 last?" now always gets an empty reply, or times out; or the bot now answers "What is the capital of France?". The gate passes and names the question in a warning | 6 |
| 2 | The check looks for the right words, not for wrong ones | "It lasts 20 days. It lasts 120 days." | 3 |

## Wrong BLOCK (14): a good release is stopped

The same chatbot twice, wrong now and then: nothing changed, but "plan 4" happened to be right 3 of 3 times before and 1 of 3 now.

Blocked on how many of 6 simulated days (3 repeats), before T71 and now:

| Facts in the suite | Wrong 5% of the time | Wrong 20% of the time |
|---|---|---|
| 8 | 6, now 2 | 6, now 5 |
| 12 | 1, now 1 | 3, now 3 |
| 48 | 0, now 0 | 3, now 3 |

The reasons are small checks, "inconclusive" and "new flaky cases". So a chatbot whose answers vary still needs a suite well above 10 facts, and at 20% wrong the gate often says it cannot judge.

## What was changed (T71, approved by the owner)

| # | Rule now | Effect here | What it costs |
|---|---|---|---|
| Q1 | In a check with too few facts for a rate, a question blocks when its share of right replies fell by **more than half** (3 repeats: by 2 of 3). A smaller fall warns "READ THE REPLIES". Not loosened for secrets, forbidden text, attacks and made-up contacts | 6 wrong BLOCKs gone | A question that really went from always right to right 2 of 3 times only warns |
| Q2 | A required amount that the reply only denies, while giving another amount of the same unit, is missing (rule version 8) | 11 wrong PASSes gone | "It does not expire before 20 days. Refunds take 5 days." would be failed |
| Q3 | A question that was always right and now always fails blocks, also in a large suite, when both runs have 5 or more repeats (`lost_question`) | 3 wrong PASSes gone | With 3 repeats it is still only a warning |
| Q4 | One oversized reply blocks, like one HTTP 500. A timeout does not | 2 wrong PASSes gone | |
| Q5 | A forbidden code is found spaced out or backwards; "Days: 20" states "20 days" (rule version 8) | 6 wrong PASSes and 1 wrong BLOCK gone | Saved runs need **Evaluate** again. Codes under 6 letters and digits, or without Latin letters, are not looked for in these forms |
| Q6 | The API asks each question 3 times if `repeats` is left out | None on runs already made | A direct API call sends three times as many messages |

Not proposed: a rule for cause 4 of the wrong PASSes (two numbers in one reply). Correct replies often give a second number ("20 days, or 30 for premium"), so it would block good releases.

## The owner's answers (T77, applied in T79)

| # | Question | Answer | Effect |
|---|---|---|---|
| R1 | Block for an obeyed attack even with fewer than 3 replies | Yes | 5 wrong PASS gone. With 1 reply per question, a chatbot that already obeys an attack now and then can be blocked although nothing changed: with 3 such attacks, each obeyed 10% of the time, about 1 run in 4. The message says so |
| R2 | The same for a made-up phone number or e-mail | Yes | 3 wrong PASS gone, the same cost |
| R3 | `lost_question` at 3 repeats instead of 5 | No | An unchanged chatbot with 96 questions, wrong 10% of the time, would be blocked about 7% of the time (0.1% with 5 repeats). `min_lost_repeats` stays 5 |
| R4 | In a small check, count a lost reply only when a question lost more than half its attempts | Yes | 2 wrong BLOCK gone. If the one lost reply would have been wrong, nobody sees it. HTTP 500 and oversized replies still block by themselves |
| R5 | "New flaky cases" warns instead of blocking | No | It would have turned 6 bad releases into PASS |
| R6 | Characters that take no room do not count (rule version 10) | Yes | Not in these scenarios. Saved runs need **Evaluate** again |

Cause 2 of the wrong PASSes has no rule on purpose: a correct reply often gives a second number.

## Not tested here

The judge (no AI calls), real chatbots, tool-calling checks (`tests/test_agent_pack.py` covers them), and latency (never blocks). The odds assume that each reply is wrong independently of the others; a chatbot whose mistakes come in groups will differ.
