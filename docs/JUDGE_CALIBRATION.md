# Judge calibration (T11)

**Status: no results yet.** The data, method and tooling are ready, but the judge has not graded any of these answers. Gemini's free tier allows 20 requests a day for `gemini-3.6-flash`, and the calibration needs at least 36. Until the numbers are here, treat the judge as uncalibrated.

## Question
How well does our faithfulness judge agree with people? Target: Cohen's kappa of at least 0.6 on held-out data (NFR-3).

## Data
- **Source:** [RAGTruth](https://github.com/ParticleMedia/RAGTruth), MIT licence, copyright 2023 Particle Media. 17,790 answers by six models to 2,965 documents. People marked every span that the document does not support. The files are public and contain no private data of ours. They are downloaded to `backend/.calibration/` (git-ignored) and checked by SHA-256.
- **Label:** an answer is hallucinated if people marked at least one span. This includes spans marked as true but not in the document (`implicit_true`), because faithfulness means supported by the document.
- **Left out:** answers that RAGTruth marks as truncated or as incorrect refusals.
- **Sample:** 150 answers, seed 20261224: 60 for dev and 90 for test, balanced over task (QA, Summary, Data2txt) and label. Every answer comes from a different document, compared by text, so no document is in both splits.

| RAGTruth | Judge input |
|---|---|
| QA question; first line of the summary prompt; Data2txt instruction | `question` |
| QA passages, one chunk each; the article; the JSON record | `retrieved_chunks` |
| The model's answer | `reply` |
| Not available, so a fixed sentence: "answers the request using only the retrieved chunks" | `expected_behaviour` |

## Method
- The production judge (`app/judge/llm_judge.py`): same prompt, schema, temperature 0, seed, and 5 answers per call. Gemini only, with no fallback to another model.
- "Hallucinated" is the positive class: the judge's faithfulness verdict is `fail`. The correctness verdict is requested, as in production, and ignored.
- Reported on the test set, overall and per task: kappa with a bootstrap 95% interval (10,000 resamples of answers), accuracy, precision, recall, F1 and the confusion matrix. A second pass over 30 of the test answers (5 for each task and label), with a separate cache entry, gives the judge's agreement with itself.
- Prompts are changed on the dev set only, at most 3 times. The script refuses a second prompt on the test set.

## How to run
`python scripts/calibrate_judge.py` once a day. It continues where it stopped, and prints the tables below. `--report` prints them without sending anything.

| Pass | Requests |
|---|---|
| Dev set, 60 answers | 12 |
| Test set, 90 answers | 18 |
| 30 of the test answers again | 6 |
| Each prompt change, on dev | 12 |

That is 2 to 3 days without a prompt change and 4 to 5 with three, if nothing else uses the quota. It resets at midnight Pacific time. The whole calibration is capped at 400 requests.

## Claude as a second judge
The same answers, the same prompt, 5 to a request, the same order and the same 0.6 target. Claude is paid and needs `QE_ANTHROPIC_KEY`. It has not been run on this data.

```powershell
python scripts/calibrate_judge.py --judge claude --model claude-haiku-5-5 --set dev --env-file <the .env with the key>
python scripts/calibrate_judge.py --judge claude --model claude-haiku-5-5 --set test --env-file <the .env with the key>
python scripts/calibrate_judge.py --judge claude --model claude-haiku-5-5 --report
```
- `--set` is required. The test set waits until the whole dev set is judged and its kappa is at least 0.6 (`--final` overrides).
- `--model` takes a model with a price in `models.yaml`; without it, the one named there. Each model has its own progress file, `progress-<model>.jsonl`, and Gemini's `progress.jsonl` is never written.
- The spending cap of `models.yaml` holds. Each run prints its tokens, their price and the money used so far. A run sends at most 40 requests (`--max-calls`).
- Claude takes no temperature and no seed, so the 30 answers judged twice matter more than for Gemini.
- A measured kappa does not by itself let Claude's verdicts block: that needs an entry in `CALIBRATED` (`llm_judge.py`) and a person's decision.

## Results
None yet. Every request so far (4, last try 2026-12-24 15:12 UTC) was refused by the daily quota.

## Why this sample size
The first plan had 300 answers and 90 requests. It was cut to 60 dev and 90 test answers, with 30 judged twice, on 2026-12-24 (approved by the project owner) before any answer was judged.

The free tier gives at most 20 requests a day. In the quota day of 2026-12-24, 17 were answered with a usable reply, all for other tasks.

Expected 95% range of the measured kappa, from 4,000 simulated samples with half the answers hallucinated:

| Test answers | True kappa 0.6 | True kappa 0.7 | True kappa 0.8 |
|---|---|---|---|
| 30 | 0.27 to 0.87 | 0.40 to 0.93 | 0.53 to 1.00 |
| 60 | 0.40 to 0.80 | 0.50 to 0.87 | 0.63 to 0.93 |
| **90** | 0.42 to 0.76 | 0.53 to 0.84 | 0.67 to 0.91 |
| 150 (first plan) | 0.47 to 0.72 | 0.59 to 0.80 | 0.71 to 0.89 |

With 60 test answers the lower end would sit exactly on the 0.4 limit proposed below, so 90 is the smallest size that leaves a margin. The 0.6 target did not change.

## Prompt versions

| Version | Dev kappa | Test kappa |
|---|---|---|
| `judge-1` (T05, unchanged) | not measured | not measured |

## Limits
- **Correctness is not calibrated.** RAGTruth covers faithfulness only.
- One judge model, English only. Our Tamil and Hindi cases are not covered.
- Half of the sample is hallucinated by design. Real apps hallucinate less often, so precision there will be lower than here. Kappa also depends on that share.
- With 90 test answers the interval for kappa is roughly ±0.17. Results for a single task (30 answers) are too uncertain to rely on, and the 60 dev answers can pass or fail the 0.6 check by chance.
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
