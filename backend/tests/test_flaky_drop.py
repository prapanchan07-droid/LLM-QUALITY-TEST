"""A1: questions that were flaky already and got worse block the release."""

import random

import pytest

from app.core.comparator import compare_runs
from app.gate.gate import evaluate
from app.judge.rules import RULE_VERSION
from fake_repo import FakeRepository


def build(base: list[int], cand: list[int], repeats=3, new_repeats=None, metric="contains", group_size=1,
          solid=12, forbidden=None) -> FakeRepository:
    """Two runs of one suite. `base[i]` and `cand[i]`: how often question i was
    right. `solid` more questions are always right in both."""
    repo = FakeRepository()
    new_repeats = new_repeats or repeats
    total = len(base) + solid
    for i in range(total):
        repo.cases[f"case-{i:03}"] = {
            "id": f"case-{i:03}", "suite_id": "suite", "category": "grounded",
            "input": {"message": f"Question {i}?"},
            "expected": {"must_not_contain": forbidden} if forbidden else {},
            **({"group_key": f"fact:{i // group_size}"} if group_size > 1 and i < len(base) else {}),
        }
    for run_id, right, n in (("base", base, repeats), ("cand", cand, new_repeats)):
        repo.runs[run_id] = {
            "id": run_id, "suite_id": "suite", "status": "completed", "config": {"repeats": n},
            "expected_results": total * n, "dataset_version": "v1",
            "evaluation_status": "done", "evaluation_error": None,
        }
        for i in range(total):
            for repeat in range(n):
                result_id = f"{run_id}-{i:03}-{repeat}"
                repo.results[result_id] = {
                    "id": result_id, "run_id": run_id, "test_case_id": f"case-{i:03}", "repeat_index": repeat,
                    "response": {"text": "a reply", "debug": {}}, "latency_ms": 10, "error": None,
                }
                ok = repeat < (right[i] if i < len(right) else n)
                for name, passed in (("availability", True), (metric, ok)):
                    repo.scores[f"{result_id}-{name}"] = {
                        "id": f"{result_id}-{name}", "result_id": result_id, "metric": name, "value": float(passed),
                        "passed": passed, "judge": "rule", "rationale": "", "rule_version": RULE_VERSION,
                    }
    return repo


def gated(repo, policy=None) -> dict:
    return evaluate(compare_runs(repo, "base", "cand"), policy)


def codes(result):
    return [r["code"] for r in result["reasons"]]


def said(result):
    """Every sentence about flaky questions that got worse."""
    return [w for w in [*result["warnings"], *(r["message"] for r in result["reasons"])]
            if "already unreliable" in w]


def test_20_of_30_flaky_questions_becoming_always_wrong_block():
    result = gated(build([2] * 30, [0] * 20 + [2] * 10))
    assert result["verdict"] == "block" and codes(result) == ["flaky_drop"]
    message = result["reasons"][0]["message"]
    assert result["reasons"][0]["metric"] == "contains"
    assert "the 30 questions" in message
    assert "60 of 90 replies (67%)" in message and "20 of 90 replies (22%)" in message
    assert "less than 1 time in 1,000" in message
    assert "“Question 0?” was right 2 of 3 times, now 0 of 3" in message


def test_two_identical_flaky_runs_do_not_block_or_warn():
    mixed = [1, 2] * 20
    result = gated(build(mixed, mixed))
    assert result["verdict"] == "pass" and not said(result)


@pytest.mark.parametrize("repeats", [3, 5])
def test_one_question_getting_worse_does_not_block(repeats):
    base = [repeats - 1] * 10
    result = gated(build(base, [0, *base[1:]], repeats=repeats))
    assert "flaky_drop" not in codes(result) and not said(result)


def test_an_improvement_says_nothing():
    result = gated(build([1] * 30, [3] * 30))
    assert not said(result) and "flaky_drop" not in codes(result)


def test_normal_wobble_says_nothing():
    result = gated(build([1, 2] * 15, [2, 1] * 15))
    assert result["verdict"] == "pass" and not said(result)


def test_five_repeats():
    assert codes(gated(build([4] * 8, [0] * 8, repeats=5))) == ["flaky_drop"]


def test_seven_facts_are_needed_to_block():
    """Each question counts once, so luck is 1 in 2 per question: 7 for 1 in 100."""
    assert codes(gated(build([2] * 7, [0] * 7, solid=40))) == ["flaky_drop"]
    six = gated(build([2] * 6, [0] * 6, solid=40))
    assert "flaky_drop" not in codes(six) and len(said(six)) == 1


def test_one_repeat_has_no_flaky_questions_so_the_pass_rate_decides():
    report = compare_runs(build([1] * 20 + [0] * 10, [0] * 30, repeats=1), "base", "cand")
    assert "flaky_drops" not in report and codes(evaluate(report)) == ["regression"]


def test_a_candidate_with_more_repeats():
    assert "flaky_drop" in codes(gated(build([2] * 30, [0] * 30, new_repeats=5)))


def test_a_candidate_with_one_repeat_can_only_warn():
    result = gated(build([2] * 30, [0] * 30, new_repeats=1))
    assert "flaky_drop" not in codes(result)
    assert "cannot be said with 1 reply per question" in said(result)[0]


def test_a_small_drop_warns_and_does_not_block():
    # 120 questions, two in five of them one reply worse than before: 13 points.
    result = gated(build([2] * 120, [1] * 48 + [2] * 72))
    assert "flaky_drop" not in codes(result)
    [warning] = said(result)
    assert warning.startswith("questions that were already unreliable may have got worse")
    assert "does not block" in warning


def test_a_drop_on_few_questions_warns():
    result = gated(build([2] * 3, [0] * 3))
    assert result["verdict"] == "pass" and len(said(result)) == 1


def test_rephrasings_of_one_fact_count_once():
    result = gated(build([2] * 4 + [2] * 8, [0] * 4 + [2] * 8, group_size=4))
    assert "flaky_drop" not in codes(result) and not said(result)


def test_the_policy_can_only_warn_or_be_silent():
    repo = build([2] * 30, [0] * 30)
    warned = gated(repo, {"on_flaky_drop": "warn"})
    assert "flaky_drop" not in codes(warned) and len(said(warned)) == 1
    assert not said(gated(repo, {"on_flaky_drop": "pass"}))


def test_a_check_that_is_not_gated_only_warns():
    result = gated(build([2] * 30, [0] * 30, metric="language"), {"gated_metrics": ["availability"]})
    assert result["verdict"] == "pass" and len(said(result)) == 1


def test_a_question_with_a_secret_is_not_quoted():
    repo = build([2] * 8, [0] * 8, forbidden=["Question 0?"])
    message = said(gated(repo))[0]
    assert "Question 0?" not in message and "case case-000" in message


def test_no_other_rule_is_changed():
    """Without a question that was flaky before and is worse, the report and the
    verdict are as they were."""
    report = compare_runs(build([3] * 30, [0] * 30), "base", "cand")
    assert "flaky_drops" not in report
    assert codes(evaluate(report)) == ["regression"]


@pytest.mark.parametrize("together", [0.0, 0.4])
@pytest.mark.parametrize("rate", [0.1, 0.5, 0.9, None])
def test_an_unchanged_chatbot_is_rarely_blocked(rate, together):
    """Questions picked for being flaky look different in a second run by chance,
    and the more so if the repeats of a question move together within a run."""
    from app.core.flaky import compare
    from app.gate.gate import DEFAULT_POLICY, flaky_outcome
    rng = random.Random(7)

    def replies(p):
        if together:  # this run's own rate for the question
            phi = 1 / together - 1
            p = rng.betavariate(p * phi, (1 - p) * phi)
        return [rng.random() < p for _ in range(3)]

    blocked = 0
    for _ in range(300):
        rates = [rate if rate is not None else rng.random() for _ in range(60)]
        found = compare([(i, i, replies(p), replies(p)) for i, p in enumerate(rates)])
        blocked += bool(found) and flaky_outcome(found, DEFAULT_POLICY) == "clear"
    assert blocked <= 6  # 2%


def test_the_chance_figure():
    from app.core.flaky import chance
    assert chance([-2, -2]) == 0.25  # both signs the other way round: 1 of 4
    assert chance([-2, 2]) == 0.75 and chance([]) == 1.0 and chance([0, -1]) == 0.5
