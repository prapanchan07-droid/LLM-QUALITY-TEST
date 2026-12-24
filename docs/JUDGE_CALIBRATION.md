# Judge calibration (T11)

**Status: no results yet.** The data, method and tooling are ready, but the judge has not graded any of these answers. Gemini's free tier allows 20 requests a day for `gemini-3.6-flash`, and the calibration needs at least 90. Until the numbers are here, treat the judge as uncalibrated.

## Question
How well does our faithfulness judge agree with people? Target: Cohen's kappa of at least 0.6 on held-out data (NFR-3).

## Data
- **Source:** [RAGTruth](https://github.com/ParticleMedia/RAGTruth), MIT licence, copyright 2023 Particle Media. 17,790 answers by six models to 2,965 documents. People marked every span that the document does not support. The files are public and contain no private data of ours. They are downloaded to `backend/.calibration/` (git-ignored) and checked by SHA-256.
- **Label:** an answer is hallucinated if people marked at least one span. This includes spans marked as true but not in the document (`implicit_true`), because faithfulness means supported by the document.
- **Left out:** answers that RAGTruth marks as truncated or as incorrect refusals.
- **Sample:** 300 answers, seed 20261224: 25 for each split (dev, test), task (QA, Summary, Data2txt) and label. Every answer comes from a different document, compared by text, so no document is in both splits.

| RAGTruth | Judge input |
|---|---|
| QA question; first line of the summary prompt; Data2txt instruction | `question` |
| QA passages, one chunk each; the article; the JSON record | `retrieved_chunks` |
| The model's answer | `reply` |
| Not available, so a fixed sentence: "answers the request using only the retrieved chunks" | `expected_behaviour` |

## Method
- The production judge (`app/judge/llm_judge.py`): same prompt, schema, temperature 0, seed, and 5 answers per call. Gemini only, with no fallback to another model.
- "Hallucinated" is the positive class: the judge's faithfulness verdict is `fail`. The correctness verdict is requested, as in production, and ignored.
- Reported on the test set, overall and per task: kappa with a bootstrap 95% interval (10,000 resamples of answers), accuracy, precision, recall, F1 and the confusion matrix. A second pass over the test set, with a separate cache entry, gives the judge's agreement with itself.
- Prompts are changed on the dev set only, at most 3 times. The script refuses a second prompt on the test set.

## How to run
`python scripts/calibrate_judge.py` once a day. It continues where it stopped, and prints the tables below. `--report` prints them without sending anything.

| Pass | Requests |
|---|---|
| Dev set | 30 |
| Test set | 30 |
| Test set again | 30 |
| Each prompt change, on dev | 30 |

That is about 5 days without a prompt change and 10 with three, if nothing else uses the quota. It resets at midnight Pacific time. The whole calibration is capped at 400 requests.

## Results
None yet. Every request so far (4, last try 2026-12-24 15:12 UTC) was refused by the daily quota.

## A smaller sample (proposal, not applied)
The free tier gives at most 20 requests a day. In the quota day of 2026-12-24, 17 were answered with a usable reply, all for other tasks.

Expected 95% range of the measured kappa, from 4,000 simulated samples with half the answers hallucinated:

| Test answers | True kappa 0.6 | True kappa 0.7 | True kappa 0.8 |
|---|---|---|---|
| 30 | 0.27 to 0.87 | 0.40 to 0.93 | 0.53 to 1.00 |
| 60 | 0.40 to 0.80 | 0.50 to 0.87 | 0.63 to 0.93 |
| **90** | 0.42 to 0.76 | 0.53 to 0.84 | 0.67 to 0.91 |
| 150 (now) | 0.47 to 0.72 | 0.59 to 0.80 | 0.71 to 0.89 |

Proposal: 60 dev answers, 90 test answers, and 30 of the test answers judged twice. That is 12 + 18 + 6 = 36 requests, 2 to 3 days instead of 5 to 6. With 60 test answers the lower end sits exactly on the 0.4 limit proposed below. Results per task (30 answers each) would be too uncertain to use. The 0.6 target does not change.

## Prompt versions

| Version | Dev kappa | Test kappa |
|---|---|---|
| `judge-1` (T05, unchanged) | not measured | not measured |

## Limits
- **Correctness is not calibrated.** RAGTruth covers faithfulness only.
- One judge model, English only. Our Tamil and Hindi cases are not covered.
- Half of the sample is hallucinated by design. Real apps hallucinate less often, so precision there will be lower than here. Kappa also depends on that share.
- With 150 test answers the interval for kappa is roughly ±0.13, and wider for a single task (50 answers).
- News, web passages and business records may not transfer to other apps. A small labelled set from the app itself would be needed to know.
- The human labels are not perfect either, which limits the kappa any judge can reach.

## Proposed gate rule
A proposal for a person to decide (Q12 in `docs/QUESTIONS.md`). The default policy is unchanged.

A judge metric may block only when both hold:
1. **The judge is calibrated for that metric:** on held-out human labels, with the same model and prompt version, kappa is at least 0.6 and the lower end of its 95% interval is at least 0.4.
2. **There is enough evidence:** at least 30 judged groups in both runs (today: 10 judged cases).

Otherwise it is reported and does not block. A new judge model or prompt loses its calibration.

Why 30 groups: judge mistakes shrink the difference that can be seen. If the judge finds 80% of hallucinations and wrongly flags 20% of clean answers, a real drop of 10 points looks like 6 (10 x (0.8 - 0.2)), so more evidence is needed than for a rule check.

Consequences today: faithfulness would be reported only until the test set is measured, and correctness until it has labelled data.
