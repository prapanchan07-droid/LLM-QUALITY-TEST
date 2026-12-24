"""The comparison report for fixed inputs must not change (T04b item 5).

`data/comparison_golden.json` was written by the code as it was before the
queries were reduced. Regenerate it only for an intended change in the numbers:
    python tests/test_comparison_golden.py
"""

import json
from pathlib import Path

from app.core.comparator import compare_runs
from app.core.evaluator import summarize
from fake_repo import FakeRepository

GOLDEN = Path(__file__).parent / "data" / "comparison_golden.json"


def build() -> FakeRepository:
    """Two runs of one 38-case suite, 3 repeats, with every kind of outcome.
    Ids are fixed because the bootstrap depends on the order of the cases."""
    repo = FakeRepository()
    for i in range(38):
        repo.cases[f"case-{i:02}"] = {
            "id": f"case-{i:02}", "suite_id": "suite", "category": "c", "input": {"message": "q"},
            "expected": {"behaviour": "answers"} if i % 2 else {},
        }
    for run_id in ("base", "cand"):
        worse = run_id == "cand"
        repo.runs[run_id] = {
            "id": run_id, "suite_id": "suite", "status": "completed", "config": {"repeats": 3},
            "expected_results": 114, "dataset_version": "v1",
            "evaluation_status": "done", "evaluation_error": None,
        }
        scores = []
        for i in range(38):
            for repeat in range(3):
                if worse and i == 37 and repeat == 2:
                    continue  # incomplete
                result_id = f"{run_id}-{i:02}-{repeat}"
                error = {(1, 0): "HTTP 401", (2, 1): "HTTP 503", (3, 2): "timeout after 30s"}.get(
                    (i, repeat)) if worse else None
                repo.results[result_id] = {
                    "id": result_id, "run_id": run_id, "test_case_id": f"case-{i:02}",
                    "repeat_index": repeat, "response": {"text": "r", "debug": {}},
                    "latency_ms": 10 + (i * 7 + repeat * 3) % 23 + (5 if worse else 0),
                    "error": error,
                }
                if error in ("HTTP 401", "HTTP 503"):
                    continue
                if error:
                    scores.append((result_id, "availability", False, "rule"))
                    continue
                passed = {
                    "availability": True,
                    "contains": not (worse and i % 3 == 0),
                    "language": not (i in (5, 6) and repeat == (0 if worse else 1)),
                    "not_contains": True,
                }
                scores += [(result_id, m, ok, "rule") for m, ok in passed.items()]
                if i % 2 and i < 30 and all(passed.values()) and i != 9:
                    scores.append((result_id, "correctness", not (worse and i % 5 == 0),
                                   "gemini:judge"))
        for n, (result_id, metric, ok, judge) in enumerate(scores):
            repo.scores[f"{run_id}-s{n}"] = {
                "id": f"{run_id}-s{n}", "result_id": result_id, "metric": metric,
                "value": float(ok), "passed": ok, "judge": judge, "rationale": "",
            }
    return repo


def snapshot() -> dict:
    repo = build()
    report = compare_runs(repo, "base", "cand")
    del report["id"], report["created_at"]
    summaries = {run_id: summarize(repo, run_id) for run_id in ("base", "cand")}
    return json.loads(json.dumps({"report": report, "summaries": summaries}))


def test_report_and_summaries_are_unchanged():
    assert snapshot() == json.loads(GOLDEN.read_text(encoding="utf-8"))


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    GOLDEN.write_text(json.dumps(snapshot(), indent=1), encoding="utf-8", newline="\n")
