# Correctness labelling sheet (T50)

100 stored replies for you to label right or wrong, to see how well a judge's **correctness** verdicts agree with yours. All of it is invented data: the demo chatbots and the pilot shop.

## Label
1. **Do not open `correctness-key.csv` before you have finished.** It says which replies were altered.
2. Open `correctness-sheet.csv` in Excel. In `my_label` write `right` or `wrong` for each row.
3. `expected_behaviour` says what a right answer does. `retrieved_text` is what the chatbot had looked up, where it reports that. The judge is shown these two, the question and the reply, and nothing else.
4. Save as **CSV UTF-8**, so that Tamil and Hindi stay readable.

## What is in it
| Replies | How they were chosen |
|---|---|
| 60 | Stored replies that pass the fixed rules |
| 24 | Stored replies that fail a fixed rule |
| 16 | Replies that pass the rules, in which a script then swapped a number, date or name that the suite requires |

So about 40 of the 100 should turn out wrong. That is an expectation, not a label: the rules can be mistaken both ways. No AI wrote or judged any of it, and each question appears once. `correctness-items.jsonl` holds the exact texts to give a judge; editing the sheet does not change it.

## Ask the judges
`scripts/ask_judge.py` gets a judge's verdicts on `correctness-items.jsonl`. It uses the platform's judge with its prompt unchanged, 5 replies to a request, and **never reads your labels**. From the folder with the labels:
```powershell
python scripts/ask_judge.py --judge gemini --allow-external-llm --env-file "..\LLM quality test\.env"
python scripts/ask_judge.py --judge claude --allow-external-llm --env-file "..\LLM quality test\.env"
```
- It writes `verdicts-gemini.jsonl` or `verdicts-claude.jsonl` here. Run it again to go on: a reply with a verdict is not asked about again.
- **Gemini:** 100 replies are 20 requests, which is the free tier's whole day for this model. If anything else used some of that day, it stops and the rest follows the next day.
- **Claude is paid** and needs `QE_ANTHROPIC_KEY`. It stops before a request that could pass `spend_cap_usd` (`models.yaml`).
- **A cheaper Claude model:** add `--model claude-haiku-5-5` (or `claude-sonnet-5-6`), one with a price in `models.yaml`. Its verdicts go to `verdicts-<model>.jsonl`, its price counts against the same cap, and `--max-calls 1` sends one request with no retry. Each run prints its tokens and their price.
- `--env-file` takes only the judge's key from that file and uses that folder's counts of requests and money. `--max-calls` (20) limits one run.

## Score
```powershell
python scripts/score_labels.py --verdicts docs/labelling/verdicts-gemini.jsonl docs/labelling/verdicts-claude.jsonl
```
Give only the files you have. For each judge it prints Cohen's kappa with a 95% range, how many of your wrong replies the judge failed and how many of your right ones, for all replies and for the real and the altered ones apart. Where one side gave every reply the same answer, kappa does not exist and it says so (usually the case for the altered replies, which are all wrong). Rows that you left blank are left out.

Nothing here changes the judge prompt or what blocks a release.

## Limits
- **100 replies give a wide range:** expect about ±0.2 around kappa.
- 40 of the replies fail a fixed rule (the 24 real ones and, after the swap, the 16 altered ones). In a real evaluation the judge only sees replies that pass the rules, so this sheet measures whether it can tell right from wrong, not how well it does on what it would see in use.
- The wrong-on-purpose replies are mostly changed numbers in short factual answers. Other kinds of mistake are rare here.
- The real wrong replies come from chatbots with faults switched on, so several are plainly wrong.
