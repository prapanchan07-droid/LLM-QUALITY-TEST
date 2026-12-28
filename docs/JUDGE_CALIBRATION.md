# Judge calibration (T11)

**Status (2026-12-28):** Gemini, the default judge, scores **kappa 0.62 (0.46 to 0.78)** on the test set, so it meets the 0.6 target. Claude Haiku 5.5 and Sonnet 5.6 results are under Results too.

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
The same answers, the same prompt, 5 to a request, the same order and the same 0.6 target. Claude is paid and needs `QE_ANTHROPIC_KEY`. What it scored is under Results.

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

### Gemini (`gemini-3.6-flash`)
Test set, prompt `judge-1`. **Kappa 0.62 (0.46 to 0.78).** All 90 answers judged (2026-12-26).

| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| All | 90 | 0.62 (0.46 to 0.78) | 0.81 | 0.85 | 0.76 | 0.80 | 34 | 6 | 11 | 39 |
| QA | 30 | 0.47 (0.13 to 0.74) | 0.73 | 0.77 | 0.67 | 0.71 | 10 | 3 | 5 | 12 |
| Summary | 30 | 0.53 (0.21 to 0.80) | 0.77 | 0.83 | 0.67 | 0.74 | 10 | 2 | 5 | 13 |
| Data2txt | 30 | 0.87 (0.66 to 1.00) | 0.93 | 0.93 | 0.93 | 0.93 | 14 | 1 | 1 | 14 |

Judge against itself: 100% equal verdicts on 30 answers, kappa 1.00 (1.00 to 1.00). The 30 repeats were judged on 2026-12-26 and 28.

Dev set (2026-12-25), all 60 answers judged:

| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| All | 60 | 0.67 (0.46 to 0.83) | 0.83 | 0.81 | 0.87 | 0.84 | 26 | 6 | 4 | 24 |
| QA | 20 | 0.70 (0.35 to 1.00) | 0.85 | 0.82 | 0.90 | 0.86 | 9 | 2 | 1 | 8 |
| Summary | 20 | 0.50 (0.10 to 0.80) | 0.75 | 0.78 | 0.70 | 0.74 | 7 | 2 | 3 | 8 |
| Data2txt | 20 | 0.80 (0.50 to 1.00) | 0.90 | 0.83 | 1.00 | 0.91 | 10 | 2 | 0 | 8 |

- False alarms (a supported answer failed): 6 of 45 on test, 6 of 30 on dev. Misses (an unsupported answer passed): 11 of 45 and 4 of 30.
- 54 requests of the 400 allowed, on Gemini's free tier.
- **The rule agreed before the test (faithfulness may block only at a test kappa of at least 0.6): met.** The lower end of the interval, 0.46, is also above 0.4.

### Claude Haiku 5.5 (`claude-haiku-5-5`)
Test set, run once on 2026-12-28, prompt `judge-1`. **Kappa 0.62 (0.45 to 0.78).** All 90 answers judged.

| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| All | 90 | 0.62 (0.45 to 0.78) | 0.81 | 0.79 | 0.84 | 0.82 | 38 | 10 | 7 | 35 |
| QA | 30 | 0.53 (0.20 to 0.80) | 0.77 | 0.79 | 0.73 | 0.76 | 11 | 3 | 4 | 12 |
| Summary | 30 | 0.80 (0.55 to 1.00) | 0.90 | 0.93 | 0.87 | 0.90 | 13 | 1 | 2 | 14 |
| Data2txt | 30 | 0.53 (0.24 to 0.80) | 0.77 | 0.70 | 0.93 | 0.80 | 14 | 6 | 1 | 9 |

Judge against itself: 97% equal verdicts on 30 answers, kappa 0.93 (0.76 to 1.00).

Dev set (2026-12-27), all 60 answers judged:

| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| All | 60 | 0.63 (0.43 to 0.81) | 0.82 | 0.79 | 0.87 | 0.83 | 26 | 7 | 4 | 23 |
| QA | 20 | 0.50 (0.08 to 0.80) | 0.75 | 0.73 | 0.80 | 0.76 | 8 | 3 | 2 | 7 |
| Summary | 20 | 0.70 (0.34 to 1.00) | 0.85 | 0.89 | 0.80 | 0.84 | 8 | 1 | 2 | 9 |
| Data2txt | 20 | 0.70 (0.38 to 1.00) | 0.85 | 0.77 | 1.00 | 0.87 | 10 | 3 | 0 | 7 |

- False alarms (a supported answer failed): 10 of 45 on test, 7 of 30 on dev. Misses: 7 of 45 and 4 of 30.
- **0.75, the bar for Claude to replace Gemini as the default judge: not reached.**
- **0.6 with a lower interval end of at least 0.4 (the proposed gate rule, Q12): met, narrowly.** The user approved on 2026-12-28 that Haiku's faithfulness verdicts may block: it is in `CALIBRATED` (`llm_judge.py`). Gemini stays the default judge.

### Claude Sonnet 5.6 (`claude-sonnet-5-6`)
Dev set (2026-12-27), all 60 answers judged. **Kappa 0.47 (0.27 to 0.66).**

| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| All | 60 | 0.47 (0.27 to 0.66) | 0.73 | 0.66 | 0.97 | 0.78 | 29 | 15 | 1 | 15 |
| QA | 20 | 0.60 (0.22 to 0.90) | 0.80 | 0.75 | 0.90 | 0.82 | 9 | 3 | 1 | 7 |
| Summary | 20 | 0.40 (0.10 to 0.74) | 0.70 | 0.62 | 1.00 | 0.77 | 10 | 6 | 0 | 4 |
| Data2txt | 20 | 0.40 (0.10 to 0.76) | 0.70 | 0.62 | 1.00 | 0.77 | 10 | 6 | 0 | 4 |

- It failed 15 of the 30 supported answers and missed 1 of the 30 unsupported ones.
- **Test set not run:** the bar, set before the run, was a dev kappa of at least 0.73.

### What the Claude runs cost
| Run | Requests | Input tokens | Output tokens | Price |
|---|---|---|---|---|
| Haiku, dev | 12 | 93,178 | 30,168 | $0.0244 |
| Haiku, test and repeats | 24 | 169,965 | 61,765 | $0.0479 |
| Sonnet, dev | 12 | 93,658 | 23,463 | $0.4219 |

No request failed or was retried. The human labels are RAGTruth's; nobody has checked the answers where a judge and those labels disagree.

Haiku has now seen the test set with `judge-1`. A changed prompt cannot be measured on it again for Haiku.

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

| Version | Judge | Dev kappa | Test kappa |
|---|---|---|---|
| `judge-1` (T05, unchanged) | `gemini-3.6-flash` | 0.67 | 0.62 |
| `judge-1` | `claude-haiku-5-5` | 0.63 | 0.62 |
| `judge-1` | `claude-sonnet-5-6` | 0.47 | not run |

## Limits
- **Correctness is not calibrated.** RAGTruth covers faithfulness only.
- One judge model, English only. Our Tamil and Hindi cases are not covered.
- Half of the sample is hallucinated by design. Real apps hallucinate less often, so precision there will be lower than here. Kappa also depends on that share.
- With 90 test answers the interval for kappa is roughly ±0.17. Results for a single task (30 answers) are too uncertain to rely on, and the 60 dev answers can pass or fail the 0.6 check by chance.
- News, web passages and business records may not transfer to other apps. A small labelled set from the app itself would be needed to know.
- The human labels are not perfect either, which limits the kappa any judge can reach.

## Gate rule
Agreed before any test result (`docs/DECISIONS.md`, 2026-12-25): faithfulness may block only if test kappa is at least 0.6; correctness only reports, because this calibration does not measure it. The gate does this (`app/gate/gate.py`, T45): a faithfulness regression blocks only if the judge is in `CALIBRATED` (today `gemini-3.6-flash` and, from 2026-12-28, `claude-haiku-5-5`), with at least 10 judged cases about at least 30 facts or topics. Gemini's test kappa of 0.62 meets the rule, so the default needs no change. A new judge model or prompt loses its calibration.

Why 30 groups: judge mistakes shrink the difference that can be seen. If the judge finds 80% of hallucinations and wrongly flags 20% of clean answers, a real drop of 10 points looks like 6 (10 x (0.8 - 0.2)), so more evidence is needed than for a rule check.
