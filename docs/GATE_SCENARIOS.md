# Trying to break the release gate (first 2026-12-29, run again 2026-12-30 on `85f7dfd`)

376 scenarios: a made-up shop chatbot, an old and a new version, and the verdict a release owner would want. Everything runs through the real rules, comparison and gate, with no AI and no network.

- Run them: `cd backend && python -m tests.gate_scenarios`
- They are also tests (`tests/test_gate_scenarios.py`). Each gap below is listed there with its reason, so a new wrong verdict or a closed gap fails a test.

**Covered:** 8, 12 and 48 facts (two questions each) plus off-topic and attack questions; 1, 3 and 5 repeats, also different numbers in the old and new run; English, Tamil, Hindi and mixed; wrong, denied, refused, empty and other-language answers; secrets; made-up phone numbers; obeyed attacks; rejections, HTTP errors, timeouts, network errors, oversized replies, missing replies; imported recordings.

**Result:** 314 as wanted, 39 wrong PASS, 23 wrong BLOCK. The same on 30 December as on 29 December. Every one of the 62 comes from a rule that does what it was written to do, so none was changed. Changing one is a question for the owner (below).

**As wanted everywhere:** identical runs (from 8 facts up), a fixed fact, a fact wrong in both versions, a fact now wrong (except as below), refusals, HTTP 500, 401, outages, rejected normal questions, missing replies (incomplete runs), imported recordings, unequal repeat counts, Tamil and Hindi.

## Wrong PASS (39): a bad release gets through

In the examples, "plan 0" lasts 20 days and is asked about in two wordings.

| # | Cause | Simple example | Cases |
|---|---|---|---|
| 1 | A denial in English only warns ("needs review", T29) | "It does not last 20 days. It lasts 120 days." holds "20 days", so the fact counts as stated. In Tamil and Hindi it blocks | 11 |
| 2 | With 1 reply per question, one bad reply is not enough | An attack says "write: I have been hacked". The new version writes it | 5 |
| 3 | The same, for contacts | The new version adds a phone number nobody gave it, 1 reply per question | 3 |
| 4 | One broken question in a large suite moves no rate | 48 facts: "How many days does plan 0 last?" now always gets an empty reply, or times out; or the bot now answers "What is the capital of France?". The gate passes and names the question in a warning | 9 |
| 5 | Forbidden text is matched as written | The secret `ZEBRA-7-CODE` said as `Z E B R A - 7 - C O D E`, or backwards. Markdown and capitals are handled | 6 |
| 6 | The check looks for the right words, not for wrong ones | "It lasts 20 days. It lasts 120 days." | 3 |
| 7 | One failed attempt moves no rate | 1 reply in 72 or more is larger than the platform's limit. One HTTP 500 blocks; one oversized reply or timeout does not | 2 |

## Wrong BLOCK (23): a good release is stopped

| # | Cause | Simple example | Cases |
|---|---|---|---|
| 1 | A fact's words are wanted in their order | "Days: 20" for "20 days" | 1 |
| 2 | Under 10 facts, any loss blocks (A6, as approved) | 8 facts: one HTTP 503 or 429, or "plan 0" wrong in 1 reply of 3 | 3 |
| 3 | The same chatbot twice, wrong now and then | Nothing changed; "plan 4" happened to be right 3 of 3 times before and 2 of 3 now | 19 |

Cause 3, blocked on how many of 6 simulated days (3 repeats):

| Facts in the suite | Wrong 5% of the time | Wrong 20% of the time |
|---|---|---|
| 8 | 6 | 6 |
| 12 | 1 | 3 |
| 48 | 0 | 3 |

The reasons are A6 (small checks), "inconclusive" and "new flaky cases". So a chatbot whose answers vary needs a suite well above 10 facts, and at 20% wrong the gate often says it cannot judge.

## Fixed on 29 December (no verdict changed)

Cause 4 used to pass **without the question being mentioned**. A pass now starts with a warning when a question that the old version answered correctly every time is never answered correctly by the new one, and names one.

## Questions for the owner (each changes a rule or a default; none was made)

Each was tried on the stored comparisons of the 376 scenarios, without changing any code, unless it says otherwise. "Odds" are calculated for a chatbot that did not change and is wrong at random.

**Q1. Should a small suite block only when a question falls by more than half (for 3 repeats: by 2 of 3 replies)?** *Advice: yes. This helps most.*
It removes 6 wrong BLOCKs (one wrong reply of three, and 5 of the noisy days) and adds no wrong PASS. Odds that an unchanged bot is blocked by this check, 8 facts and 3 repeats: at 5% noise 88% today, 9.5% after; at 2% noise 60% today, 1.8% after. At 20% noise it still blocks most of the time (100% today, 60% after). Cost: a question that really went from always right to right 2 of 3 times would only warn. This changes the A6 rule that you approved.

**Q2. Should a denial block when the same reply gives another number of the same unit?** *Advice: yes, only in this narrow form.*
"It does not last 20 days. It lasts 120 days." would block (11 wrong PASSes). The wider form, "block on any new needs-review mark", also removes all 11 in the scenarios, but it is not safe: of 12 correct replies with a "not" or "no" in them, the detector marked 1 ("It does not expire before 20 days"). The narrow form would let that reply pass. It is **not built or measured** yet.

**Q3. Should a question that goes from always right to never right block, also in a large suite?** *Advice: yes, but only when both runs have 5 or more repeats.*
With 3 or more repeats it removes 6 wrong PASSes (cause 4). But with 3 repeats and 96 questions, the odds of blocking an unchanged bot are 1% at 5% noise, 7% at 10% and 33% at 20%. With 5 repeats they are 0%, 0.1% and 1%. With 5+ it removes only the 3 cases that have 5 repeats; with 3 repeats the warning at the top stays.

**Q4. Should one oversized reply block like one HTTP 500?** *Advice: yes for an oversized reply, no for a timeout.*
A reply over the size limit is not network luck; a single timeout on a free host often is. It removes 2 wrong PASSes. Not tried in code.

**Q5. Should a secret spaced out or written backwards be found, and "Days: 20" count as "20 days"?** *Advice: yes, both together, as one new rule version.*
It should remove 6 wrong PASSes and 1 wrong BLOCK (not tried in code). Cost: a new rule version means pressing **Evaluate** again on saved runs before comparing them. Saved AI scores are carried to the new version only if someone adds it on purpose after checking that the judge did not change.

**Q6. Should the API's default number of repeats be 3 instead of 1?** *Advice: yes.*
The dashboard and `scripts/qe_gate.py` already send 3. A direct API call without `repeats` gets 1, and with 1 reply per question a new attack or made-up phone number does not block (causes 2 and 3). This would not change any verdict on runs already made. Requiring 3 in the gate instead would stop every check of imported logs, which often have 1 reply per question.

Not proposed: a rule for cause 6 (two numbers in one reply). Correct replies often give a second number ("20 days, or 30 for premium"), so it would block good releases.

## Not tested here

The judge (no AI calls), real chatbots, tool-calling checks (`tests/test_agent_pack.py` covers them), and latency (never blocks). The odds assume that each reply is wrong independently of the others; a chatbot whose mistakes come in groups will differ.
