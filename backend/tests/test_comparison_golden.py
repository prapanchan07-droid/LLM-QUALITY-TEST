"""The comparison report for fixed inputs must not change (T04b item 5).

`data/comparison_golden.json` was written by the code as it was before the
queries were reduced. Regenerate it only for an intended change in the numbers:
    PYTHONPATH=. python tests/test_comparison_golden.py
"""

import json
from pathlib import Path

from app.core.comparator import compare_runs
from app.core.evaluator import summarize
from app.core.repository import NAMES
from fake_repo import FakeRepository

GOLDEN = Path(__file__).parent / "data" / "comparison_golden.json"
# The same runs with 12 groups of cases (T06b).
GROUPED = GOLDEN.with_name("comparison_golden_grouped.json")


def build(groups: int | None = None) -> FakeRepository:
    """Two runs of one 38-case suite, 3 repeats, with every kind of outcome.
    Ids are fixed because the bootstrap depends on the order of the cases."""
    repo = FakeRepository()
    for i in range(38):
        repo.cases[f"case-{i:02}"] = {
            "id": f"case-{i:02}", "suite_id": "suite", "category": "c", "input": {"message": "q"},
            "expected": {"behaviour": "answers"} if i % 2 else {},
        }
        if groups:
            repo.cases[f"case-{i:02}"]["group_key"] = f"fact:{i % groups}"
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
                                   "gemini:gemini-3.6-flash"))
        for n, (result_id, metric, ok, judge) in enumerate(scores):
            repo.scores[f"{run_id}-s{n}"] = {
                "id": f"{run_id}-s{n}", "result_id": result_id, "metric": metric,
                "value": float(ok), "passed": ok, "judge": judge, "rationale": "",
                "rule_version": 2,
            }
    return repo


def snapshot(groups: int | None = None) -> dict:
    repo = build(groups)
    report = compare_runs(repo, "base", "cand")
    del report["id"], report["created_at"]
    summaries = {run_id: summarize(repo, run_id) for run_id in ("base", "cand")}
    return json.loads(json.dumps({"report": report, "summaries": summaries}))


def without_later_fields(got: dict) -> dict:
    del got["report"]["root_causes"]  # T12a, see test_root_cause.py
    del got["report"]["failed_parts"]  # T23, see test_root_cause.py
    del got["report"]["single_failures"]  # T16, see test_single_failures.py
    got["report"].pop("lost_questions", None)  # see test_lost_questions.py
    del got["report"]["settings_changed"]  # T17b, see test_continue.py
    # A2, see test_audit_fixes.py: one candidate attempt got HTTP 503.
    [lost] = [w for w in got["report"]["warnings"] if "got no reply in the candidate" in w]
    got["report"]["warnings"].remove(lost)
    # T29, see test_negation.py: these runs have no reply to read.
    none = {"replies": 0, "questions": 0, "examples": []}
    assert got["report"].pop("needs_review") == {"baseline": none, "candidate": none}
    for summary in got["summaries"].values():
        assert summary.pop("needs_review") == 0
    assert got["report"].pop("rule_versions") == {"baseline": [2], "candidate": [2]}  # T12b
    for name in NAMES:  # T14, see test_listing.py
        del got["report"][name]
    return got


def test_report_and_summaries_are_unchanged():
    got = snapshot()
    without_later_fields(got)
    # Without groups every case is its own group, and no number may move.
    for metric in got["report"]["metrics"].values():
        assert metric.pop("groups_scored") == metric["cases_scored"]
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_grouped_report_is_unchanged():
    got = without_later_fields(snapshot(12))
    assert {m["groups_scored"] for m in got["report"]["metrics"].values()} <= set(range(1, 13))
    assert got == json.loads(GROUPED.read_text(encoding="utf-8"))


if __name__ == "__main__":
    # Writes the grouped file only. The ungrouped one predates groups on purpose.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    GROUPED.write_text(json.dumps(without_later_fields(snapshot(12)), indent=1), encoding="utf-8", newline="\n")
