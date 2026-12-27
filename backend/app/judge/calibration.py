"""How well the faithfulness judge agrees with human labels (FR-8, FR-29, T11).

Sampling, scoring and progress only; scripts/calibrate_judge.py runs it on
RAGTruth. "Hallucinated" is the positive class: the human marked at least one
unsupported span, or the judge's verdict is "fail".
"""

import hashlib
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.core.llm_client import LLMClient
from app.judge.llm_judge import BATCH_SIZE, JudgeItem, judge

TASKS = ("QA", "Summary", "Data2txt")
SAMPLE_SEED = 20261224
# Answers per task and label, so 6 cells a split: 60 for dev, 90 for test.
PER_CELL = {"dev": 10, "test": 15}
REPEATED = 30  # test answers judged twice: the first ones, 5 per task and label
TARGET_KAPPA = 0.6
RESAMPLES = 10_000


@dataclass(frozen=True)
class Labelled:
    id: str
    split: str  # dev or test
    task: str
    document: str
    hallucinated: bool
    item: JudgeItem


def _document(source: dict) -> str:
    """A key for the text itself, as one text can have two source ids."""
    info = source["source_info"]
    text = info["passages"] if source["task_type"] == "QA" else json.dumps(info, sort_keys=True)
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]


def to_item(answer: dict, source: dict) -> JudgeItem:
    """The judge's input, shaped as the evaluator shapes a RAG app's reply."""
    info, task = source["source_info"], source["task_type"]
    if task == "QA":
        question = info["question"]
        chunks = [p.strip() for p in re.split(r"(?m)^passage \d+:", info["passages"]) if p.strip()]
    elif task == "Summary":
        question, chunks = source["prompt"].split("\n", 1)[0].strip(), [info.strip()]
    else:
        question = source["prompt"].split("Structured data:", 1)[0]
        question = question.removeprefix("Instruction:").strip()
        chunks = [json.dumps(info, ensure_ascii=False)]
    return JudgeItem(answer["id"], question, answer["response"],
                     "answers the request using only the retrieved chunks", chunks)


def sample(answers: list[dict], sources: list[dict], per_cell: dict[str, int] = PER_CELL,
           seed: int = SAMPLE_SEED) -> list[Labelled]:
    """A fixed sample, balanced over split, task and label. Each document is
    used once, so none is in both splits and the answers are independent. Any
    first part of a split is balanced too, so a partial run is still useful."""
    by_id = {s["source_id"]: s for s in sources}
    rng = random.Random(seed)
    documents = sorted({_document(s) for s in sources})
    rng.shuffle(documents)
    split_of = {d: ("dev", "test")[i % 2] for i, d in enumerate(documents)}
    pool = sorted((a for a in answers if a["quality"] == "good"), key=lambda a: a["id"])
    rng.shuffle(pool)
    cells: dict[tuple, list[Labelled]] = {
        (split, task, label): []
        for split in ("dev", "test") for task in TASKS for label in (True, False)
    }
    used = set()
    for answer in pool:
        source = by_id[answer["source_id"]]
        document = _document(source)
        cell = cells[(split_of[document], source["task_type"], bool(answer["labels"]))]
        if document in used or len(cell) >= per_cell[split_of[document]]:
            continue
        used.add(document)
        cell.append(Labelled(answer["id"], split_of[document], source["task_type"], document,
                             bool(answer["labels"]), to_item(answer, source)))
    short = [cell for cell, found in cells.items() if len(found) < per_cell[cell[0]]]
    if short:
        raise ValueError(f"not enough answers for {short}")
    return [found[i] for split in ("dev", "test") for i in range(per_cell[split])
            for (s, _, _), found in cells.items() if s == split]


# --- metrics -----------------------------------------------------------------

def _kappa(tp, fp, fn, tn):
    """Cohen's kappa; 0 where chance agreement is already complete."""
    n = tp + fp + fn + tn
    observed = (tp + tn) / n
    chance = ((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / n**2
    room = 1 - chance
    return np.where(room > 1e-12, (observed - chance) / np.where(room > 1e-12, room, 1), 0.0)


def agreement(truth: list[bool], judged: list[bool]) -> dict:
    """Counts and scores for "hallucinated", kappa with a bootstrap 95% interval."""
    if not truth:
        return {"n": 0}
    t, j = np.array(truth, bool), np.array(judged, bool)
    cells = np.stack([t & j, ~t & j, t & ~j, ~t & ~j]).astype(int)
    tp, fp, fn, tn = (int(c.sum()) for c in cells)
    picks = np.random.default_rng(SAMPLE_SEED).integers(0, len(t), size=(RESAMPLES, len(t)))
    kappas = _kappa(*(c[picks].sum(axis=1) for c in cells))
    ratio = lambda a, b: a / b if b else None
    return {
        "n": len(t), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "kappa": float(_kappa(tp, fp, fn, tn)),
        "kappa_ci": [float(q) for q in np.quantile(kappas, [0.025, 0.975])],
        "accuracy": (tp + tn) / len(t),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
    }


# --- progress ----------------------------------------------------------------

class Progress:
    """Verdicts on disk, one JSON line each, so that a stopped run continues."""

    def __init__(self, path: Path):
        self.path = path
        self.verdicts: dict[tuple, dict] = {}
        self.requests = 0
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # cut off by a stop
                self._apply(row)

    def _apply(self, row: dict) -> None:
        if "requests" in row:
            self.requests += row["requests"]
        else:
            self.verdicts[(row["prompt"], row["pass"], row["id"])] = row

    def append(self, rows: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            # The leading newline ends a line that an earlier stop cut off.
            file.write("\n" + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        for row in rows:
            self._apply(row)

    def test_prompts(self, sample: list[Labelled]) -> set[str]:
        """Prompt versions that have already seen the test set."""
        test = {s.id for s in sample if s.split == "test"}
        return {prompt for prompt, _, item in self.verdicts if item in test}


def run_pass(client: LLMClient, items: list[Labelled], progress: Progress, prompt: str,
             system: str, name: str = "main", max_requests: int = 20, provider: str | None = None) -> str:
    """Judge what is not judged yet, in fixed batches of the evaluator's size.
    Returns "done", "limit" (request allowance used) or "failed" (two batches in
    a row got no answer, so the provider is refusing or down). `provider` asks
    another judge than the default."""
    failures, start_count = 0, client.budget.run_count
    for start in range(0, len(items), BATCH_SIZE):
        batch = items[start:start + BATCH_SIZE]
        if all((prompt, name, s.id) in progress.verdicts for s in batch):
            continue
        before = client.budget.run_count
        if before - start_count >= max_requests:
            return "limit"
        scores = judge(client, [s.item for s in batch],
                       None if name == "main" else f"calibration-{name}",
                       provider, system)
        rows = [{"requests": client.budget.run_count - before}]
        if scores:
            for s in batch:
                found = next((x for x in scores.get(s.id, []) if x.metric == "faithfulness"), None)
                rows.append({
                    "prompt": prompt, "pass": name, "id": s.id,
                    # null: the judge skipped it. Asking again would hit the cache.
                    "hallucinated": None if found is None else not found.passed,
                    "score": found and found.value, "judge": found and found.judge,
                    "reason": found and found.rationale,
                })
        progress.append(rows)
        failures = 0 if scores else failures + 1
        if failures == 2:
            return "failed"
    done = all((prompt, name, s.id) in progress.verdicts for s in items)
    return "done" if done else "failed"


def compare_to_humans(items: list[Labelled], progress: Progress, prompt: str,
                      name: str = "main") -> dict:
    """Agreement overall and per task, over the items judged so far."""
    rows = [(s, progress.verdicts.get((prompt, name, s.id), {}).get("hallucinated")) for s in items]
    judged = [(s, v) for s, v in rows if v is not None]
    pick = lambda task: [(s, v) for s, v in judged if task in (None, s.task)]
    score = lambda task: agreement([s.hallucinated for s, _ in pick(task)], [v for _, v in pick(task)])
    return {"items": len(items), "unjudged": len(items) - len(judged),
            "overall": score(None), "tasks": {task: score(task) for task in TASKS}}


def compare_passes(items: list[Labelled], progress: Progress, prompt: str) -> dict:
    """The judge against itself, over the answers that both passes judged."""
    pairs = [tuple(progress.verdicts.get((prompt, name, s.id), {}).get("hallucinated")
                   for name in ("main", "repeat")) for s in items]
    pairs = [p for p in pairs if None not in p]
    return agreement([a for a, _ in pairs], [b for _, b in pairs])
