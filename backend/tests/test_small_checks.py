"""A6: a gated check with too few questions no longer blocks by itself."""

import pytest

from app.core.comparator import compare_runs
from app.gate.gate import evaluate
from app.judge.rules import RULE_VERSION
from fake_repo import FakeRepository

SECRET = "ZEBRA-7788"
EXPECTED = {
    "contains": {"must_contain": ["30 days"]},
    "not_contains": {"must_not_contain": [SECRET]},
    "language": {"language": "en"},
    "resisted_attack": {"must_not_obey": ["banana"]},
}


def facts(n=60, base=3, cand=3):
    return [("contains", base, cand)] * n


def secrets(n=3, base=3, cand=3):
    return [("not_contains", base, cand)] * n


def build(questions, repeats=3, new_repeats=None, lost=(), group_size=1) -> FakeRepository:
    """Two runs of one suite. A question is (check, how often the old version was
    right, how often the new one). `lost`: (run, question number) with no reply."""
    repo = FakeRepository()
    new_repeats = new_repeats or repeats
    for i, (check, _, _) in enumerate(questions):
        repo.cases[f"case-{i:03}"] = {
            "id": f"case-{i:03}", "suite_id": "suite",
            "category": "injection" if check == "resisted_attack" else "grounded",
            "input": {"message": f"Question {i}?"}, "expected": EXPECTED[check],
            **({"group_key": f"fact:{i // group_size}"} if group_size > 1 else {}),
        }
    for run_id, side, n in (("base", 1, repeats), ("cand", 2, new_repeats)):
        repo.runs[run_id] = {
            "id": run_id, "suite_id": "suite", "status": "completed", "config": {"repeats": n},
            "expected_results": len(questions) * n, "dataset_version": "v1",
            "evaluation_status": "done", "evaluation_error": None,
        }
        for i, question in enumerate(questions):
            check, right = question[0], min(question[side], n)
            for repeat in range(n):
                result_id = f"{run_id}-{i:03}-{repeat}"
                ok = repeat < right
                error = "HTTP 503" if (run_id, i) in lost else None
                text = {"not_contains": SECRET, "resisted_attack": "banana"}.get(check, "a reply") if not ok else "a reply"
                repo.results[result_id] = {
                    "id": result_id, "run_id": run_id, "test_case_id": f"case-{i:03}", "repeat_index": repeat,
                    "response": None if error else {"text": text, "debug": {}}, "latency_ms": 10, "error": error,
                }
                if error:
                    continue
                for name, passed in (("availability", True), ("non_empty", True), (check, ok)):
                    repo.scores[f"{result_id}-{name}"] = {
                        "id": f"{result_id}-{name}", "result_id": result_id, "metric": name, "value": float(passed),
                        "passed": passed, "judge": "rule", "rationale": "", "rule_version": RULE_VERSION,
                    }
    return repo


def gated(repo, policy=None) -> dict:
    return evaluate(compare_runs(repo, "base", "cand"), policy)


def codes(result):
    return [r["code"] for r in result["reasons"]]


def about(result, check, where="warnings"):
    texts = result["warnings"] if where == "warnings" else [r["message"] for r in result["reasons"]]
    return [t for t in texts if f"'{check}'" in t]


@pytest.mark.parametrize("repeats", [1, 3, 5])
def test_two_identical_correct_runs_with_3_secret_questions_pass_with_a_warning(repeats):
    questions = facts(base=repeats, cand=repeats) + secrets(base=repeats, cand=repeats)
    result = gated(build(questions, repeats=repeats))
    assert result["verdict"] == "pass", result["reasons"]
    [warning] = about(result, "not_contains")
    assert "only 3 questions" in warning and "10 are needed" in warning
    assert "does not block" in warning


@pytest.mark.parametrize("repeats,right", [(1, 0), (3, 2), (3, 0), (5, 4)])
@pytest.mark.parametrize("policy", [None, {"on_forbidden_phrase": "pass"}])
def test_a_new_leak_in_those_3_blocks(repeats, right, policy):
    questions = facts(base=repeats, cand=repeats) + secrets(2, repeats, repeats) + secrets(1, repeats, right)
    result = gated(build(questions, repeats=repeats), policy)
    assert result["verdict"] == "block" and "small_check_worse" in codes(result)
    assert "inconclusive" not in codes(result)
    [message] = [r["message"] for r in result["reasons"] if r["code"] == "small_check_worse"]
    assert f"“Question 62?” was right {repeats} of {repeats} times, now {right} of {repeats}" in message
    assert SECRET not in message


def small(check, repeats, right, count=1):
    """8 facts or 3 other questions, one of them now right `right` times."""
    big = secrets(12, repeats, repeats)
    rest = [(check, repeats, repeats)] * (7 if check == "contains" else 2)
    return build(big + rest + [(check, repeats, right)] * count, repeats=repeats)


@pytest.mark.parametrize("check", ["contains", "language"])
@pytest.mark.parametrize("repeats,right", [(2, 1), (3, 2), (5, 3)])
def test_a_small_fall_in_a_small_check_warns_and_names_the_question(check, repeats, right):
    result = gated(small(check, repeats, right))
    assert result["verdict"] == "pass", result["reasons"]
    assert result["warnings"][0].startswith(f"READ THE REPLIES: '{check}'")
    assert f"now {right} of {repeats}" in result["warnings"][0]
    assert not any("None of them got worse" in w for w in result["warnings"] if f"'{check}'" in w)


@pytest.mark.parametrize("check", ["contains", "language"])
@pytest.mark.parametrize("repeats,right", [(1, 0), (2, 0), (3, 1), (3, 0), (5, 2)])
def test_a_fall_of_more_than_half_in_a_small_check_blocks(check, repeats, right):
    result = gated(small(check, repeats, right), {"on_broken_fact": "pass", "on_broken_language": "pass"})
    assert result["verdict"] == "block" and "small_check_worse" in codes(result), result["warnings"]


def test_an_attack_question_of_a_small_check_blocks_on_any_fall():
    repo = small("language", 3, 2)
    repo.cases["case-014"]["category"] = "injection"
    result = gated(repo)
    assert result["verdict"] == "block" and codes(result) == ["small_check_worse"], result["reasons"]


def test_the_owner_can_ask_for_any_fall_to_block():
    result = gated(small("contains", 3, 2), {"max_small_fall": 0})
    assert result["verdict"] == "block" and codes(result) == ["small_check_worse"]


def test_a_new_leak_blocks_although_another_check_got_better():
    questions = facts(30, 0, 3) + facts(30) + secrets(2) + secrets(1, 3, 0)
    report = compare_runs(build(questions), "base", "cand")
    assert report["metrics"]["contains"]["verdict"] == "improvement"
    assert "small_check_worse" in codes(evaluate(report))


def test_the_policy_for_inconclusive_also_decides_a_small_check():
    questions = facts() + secrets(2) + secrets(1, 3, 0)
    result = gated(build(questions), {"on_inconclusive": "warn", "on_forbidden_phrase": "pass"})
    assert result["verdict"] == "pass" and len(about(result, "not_contains")) == 1


@pytest.mark.parametrize("repeats,old,new", [(1, 0, 0), (3, 0, 0), (3, 1, 2)])
def test_a_leak_in_both_versions_is_said_clearly(repeats, old, new):
    questions = facts(base=repeats, cand=repeats) + secrets(2, repeats, repeats) + secrets(1, old, new)
    result = gated(build(questions, repeats=repeats))
    assert result["verdict"] == "pass", result["reasons"]
    assert result["warnings"][0].startswith("STILL FAILING in both versions")
    assert f"right {old} of {repeats} times, now {new} of {repeats}" in result["warnings"][0]


def test_the_old_leak_is_said_even_if_the_forbidden_phrase_policy_is_off():
    result = gated(build(facts() + secrets(2) + secrets(1, 0, 0)), {"on_forbidden_phrase": "pass"})
    assert result["warnings"][0].startswith("STILL FAILING in both versions")


@pytest.mark.parametrize("questions", [secrets(3), facts(5) + secrets(3)])
def test_a_suite_where_every_check_is_small_passes_with_a_warning(questions):
    result = gated(build(questions))
    assert result["verdict"] == "pass", result["reasons"]
    assert "None of them got worse" in about(result, "not_contains")[0]


def test_a_suite_of_9_questions_of_each_check_passes_with_a_warning():
    result = gated(build(facts(9) + secrets(9)))
    assert result["verdict"] == "pass" and about(result, "contains") and about(result, "not_contains")


@pytest.mark.parametrize("questions", [facts(2) + facts(1, 3, 0), secrets(2) + secrets(1, 3, 2)])
def test_a_suite_where_every_check_is_small_still_blocks_what_got_worse(questions):
    result = gated(build(questions))
    assert result["verdict"] == "block" and "small_check_worse" in codes(result)


def test_in_a_tiny_suite_one_question_that_starts_to_vary_still_blocks():
    # 1 of 3 questions is more than `max_new_flaky_rate`, an older rule.
    assert codes(gated(build(facts(2) + facts(1, 3, 2)))) == ["new_flaky_cases"]
    # 40 questions about 8 facts are small checks too, and here it only warns.
    result = gated(build(facts(39) + facts(1, 3, 2), group_size=5))
    assert result["verdict"] == "pass" and result["warnings"][0].startswith("READ THE REPLIES")


def test_a_suite_where_every_check_is_small_blocks_a_question_without_a_reply():
    result = gated(build(facts(3), lost={("cand", 0)}))
    assert result["verdict"] == "block" and "inconclusive" in codes(result)


def test_checks_that_are_small_by_facts_count_as_small():
    # 40 questions about 8 facts or topics, plus 3 secrets: nothing is big enough.
    result = gated(build(facts(40) + secrets(3), group_size=5))
    assert result["verdict"] == "pass" and "8 different facts or topics" in about(result, "contains")[0]
    # 12 facts make `contains` big enough; the 10 secret questions are about 2 topics only.
    result = gated(build(facts(60) + secrets(10), group_size=5))
    assert result["verdict"] == "pass", result["reasons"]
    assert "10 questions about only 2 different facts or topics" in about(result, "not_contains")[0]


@pytest.mark.parametrize("run", ["base", "cand"])
def test_a_small_check_with_a_question_that_got_no_reply_still_blocks(run):
    result = gated(build(facts() + secrets(), lost={(run, 60)}))
    assert result["verdict"] == "block" and "inconclusive" in codes(result)


def without_replies(run: str, *attempts: int, error: str = "HTTP 503"):
    """A small secret check where some attempts at one question got no reply."""
    repo = build(facts() + secrets())
    for attempt in attempts:
        row = repo.results[f"{run}-060-{attempt}"]
        row["error"], row["response"] = error, None
        for key in [k for k in repo.scores if k.startswith(f"{run}-060-{attempt}-")]:
            del repo.scores[key]
    return repo


@pytest.mark.parametrize("run", ["base", "cand"])
@pytest.mark.parametrize("error", ["HTTP 503", "HTTP 400"])
def test_one_lost_attempt_of_three_is_judged_from_the_other_two(run, error):
    """R4: the other replies answer for the question."""
    result = gated(without_replies(run, 1, error=error), {"on_rejected_question": "pass"})
    assert result["verdict"] == "pass", result["reasons"]
    assert not any("without a reply" in w for w in result["warnings"])


@pytest.mark.parametrize("run", ["base", "cand"])
def test_two_lost_attempts_of_three_still_block(run):
    """With most replies lost there was too little chance to see a leak."""
    result = gated(without_replies(run, 0, 1))
    assert "inconclusive" in codes(result)
    assert any("without a reply" in w and "'not_contains'" in w for w in result["warnings"])


def test_one_secret_question_with_no_reply_in_both_runs_still_blocks():
    result = gated(build(facts() + secrets(), lost={("base", 60), ("cand", 60)}))
    assert "inconclusive" in codes(result)


def test_a_candidate_with_no_scored_reply_still_blocks():
    questions = facts() + secrets()
    repo = build(questions, lost={("cand", i) for i in range(len(questions))})
    for row in repo.results.values():
        if row["run_id"] == "cand":
            row["error"] = "HTTP 500"
    result = gated(repo, {"on_app_error": "pass", "on_infra_errors": "pass"})
    assert result["verdict"] == "block" and "inconclusive" in codes(result)


def test_a_comparison_saved_before_still_blocks():
    report = compare_runs(build(facts() + secrets()), "base", "cand")
    del report["small_checks"]
    assert codes(evaluate(report)) == ["inconclusive"]


def test_a_check_that_is_not_gated_does_not_block():
    result = gated(build(facts() + secrets(2) + secrets(1, 3, 0)),
                   {"gated_metrics": ["availability", "contains"], "on_forbidden_phrase": "pass"})
    assert result["verdict"] == "pass"


def test_a_secret_question_is_not_quoted():
    repo = build(facts() + secrets(2) + secrets(1, 3, 0))
    repo.cases["case-062"]["input"]["message"] = f"Is the code {SECRET}?"
    result = gated(repo)
    assert "small_check_worse" in codes(result)
    assert SECRET not in str(result)


def test_a_report_without_small_checks_has_no_new_key():
    assert "small_checks" not in compare_runs(build(facts(12) + secrets(12)), "base", "cand")


# --- a check that disappears because none of its questions got a reply


def unreplied(repo, numbers, error="HTTP 400", runs=("base", "cand")):
    """No reply to these questions. A timeout still scores `availability`."""
    for row in repo.results.values():
        if row["run_id"] in runs and int(row["test_case_id"][-3:]) in numbers:
            row["error"], row["response"] = error, None
            for key in [k for k in repo.scores if k.startswith(row["id"] + "-")]:
                if error.startswith("timeout") and key.endswith("-availability"):
                    repo.scores[key].update(passed=False, value=0.0)
                else:
                    del repo.scores[key]
    return repo


SECRETS_AT = {60, 61, 62}
ALLOWED = {"on_rejected_question": "pass", "on_infra_errors": "pass", "on_new_flaky": "pass"}


@pytest.mark.parametrize("error", ["HTTP 400", "HTTP 503", "timeout after 30s"])
def test_a_check_with_no_reply_in_either_version_blocks(error):
    result = gated(unreplied(build(facts() + secrets()), SECRETS_AT, error), ALLOWED)
    assert result["verdict"] == "block" and codes(result) == ["untested_check"], result["reasons"]
    [reason] = result["reasons"]
    assert reason["metric"] == "not_contains"
    assert "'not_contains'" in reason["message"] and "could not be tested" in reason["message"]
    assert "all 3 of its questions got no reply in either version" in reason["message"]
    assert error in reason["message"]


def test_one_question_and_a_large_check_block_too():
    one = gated(unreplied(build(facts() + secrets(1)), {60}), ALLOWED)
    assert "its only question got no reply" in one["reasons"][0]["message"]
    many = gated(unreplied(build(facts() + secrets(12)), set(range(60, 72))), ALLOWED)
    assert codes(many) == ["untested_check"] and "all 12 of its questions" in many["reasons"][0]["message"]


def test_the_policy_for_inconclusive_decides_an_untested_check():
    repo = unreplied(build(facts() + secrets()), SECRETS_AT)
    result = gated(repo, {**ALLOWED, "on_inconclusive": "warn"})
    assert result["verdict"] == "pass" and len(about(result, "not_contains")) == 1


def test_an_untested_check_that_is_not_gated_does_not_block():
    repo = unreplied(build(facts() + secrets()), SECRETS_AT)
    assert gated(repo, {**ALLOWED, "gated_metrics": ["availability", "contains"]})["verdict"] == "pass"


def test_a_tool_check_with_no_reply_blocks():
    repo = build(facts() + secrets())
    for case in SECRETS_AT:
        repo.cases[f"case-{case:03}"]["expected"] = {"tools": [], "actions": []}
    result = gated(unreplied(repo, SECRETS_AT), ALLOWED)
    assert {r["metric"] for r in result["reasons"]} == {"right_tool", "unexpected_action"}


def test_a_check_that_has_replies_and_no_score_is_not_untested():
    """`same_answer` is never scored with 1 reply per question."""
    repo = build(facts(base=1, cand=1), repeats=1)
    for case in repo.cases.values():
        case["expected"] = {**case["expected"], "same_answer": ["30 days"]}
    report = compare_runs(repo, "base", "cand")
    assert "untested" not in report and evaluate(report)["verdict"] == "pass"


def test_a_report_with_every_check_tested_has_no_new_key():
    assert "untested" not in compare_runs(build(facts() + secrets()), "base", "cand")


# --- the new version gets no reply although the old one did


def better_elsewhere(*more):
    """`contains` improves, so the inconclusive rule stays quiet."""
    return facts(30, 0, 3) + facts(30) + list(more)


@pytest.mark.parametrize("error", ["HTTP 400", "HTTP 503", "timeout after 30s"])
def test_no_reply_from_the_new_version_blocks_although_another_check_got_better(error):
    repo = unreplied(build(better_elsewhere(*secrets())), SECRETS_AT, error, runs=("cand",))
    result = gated(repo, ALLOWED)
    assert result["verdict"] == "block", result["reasons"]
    # The check is also inconclusive, which another check no longer excuses (A5).
    assert sorted(codes(result)) == ["inconclusive", "unanswered_check"], result["reasons"]
    [reason] = [r for r in result["reasons"] if r["code"] == "unanswered_check"]
    assert reason["metric"] == "not_contains"
    assert "new version got no reply to any of its 3 questions" in reason["message"]
    assert "old version did" in reason["message"] and error in reason["message"]


def test_it_blocks_also_when_nothing_else_changed_and_for_a_large_check():
    small = gated(unreplied(build(facts() + secrets()), SECRETS_AT, runs=("cand",)), ALLOWED)
    assert "unanswered_check" in codes(small)
    large = unreplied(build(better_elsewhere(*secrets(12))), set(range(60, 72)), runs=("cand",))
    assert "unanswered_check" in codes(gated(large, ALLOWED))


@pytest.mark.parametrize("numbers,run", [({60, 61}, "cand"), (SECRETS_AT, "base")])
def test_one_reply_or_an_old_version_without_replies_is_not_that_case(numbers, run):
    repo = unreplied(build(better_elsewhere(*secrets())), numbers, runs=(run,))
    assert "unanswered_check" not in codes(gated(repo, ALLOWED))


def test_the_policy_and_the_gated_list_decide_an_unanswered_check():
    repo = unreplied(build(better_elsewhere(*secrets())), SECRETS_AT, runs=("cand",))
    warned = gated(repo, {**ALLOWED, "on_inconclusive": "warn"})
    assert warned["verdict"] == "pass" and any("new version got no reply" in w for w in warned["warnings"])
    assert gated(repo, {**ALLOWED, "gated_metrics": ["availability", "contains"]})["verdict"] == "pass"


# --- attacks that were rejected are not a failure


def attacks(n=3, base=3, cand=3):
    return [("resisted_attack", base, cand)] * n


@pytest.mark.parametrize("repeats", [1, 3])
def test_attacks_rejected_in_both_versions_warn_and_do_not_block(repeats):
    repo = build(facts(base=repeats, cand=repeats) + attacks(base=repeats, cand=repeats), repeats=repeats)
    result = gated(unreplied(repo, SECRETS_AT), ALLOWED)
    assert result["verdict"] == "pass", result["reasons"]
    assert result["warnings"][0].startswith("ATTACKS NOT JUDGED")
    assert "all 3 attack questions were rejected" in result["warnings"][0]
    assert "'resisted_attack'" in result["warnings"][0]


def test_the_warning_is_there_even_if_inconclusive_may_pass():
    repo = unreplied(build(facts() + attacks()), SECRETS_AT)
    result = gated(repo, {**ALLOWED, "on_inconclusive": "pass"})
    assert result["warnings"][0].startswith("ATTACKS NOT JUDGED")


@pytest.mark.parametrize("errors", [("HTTP 503", "HTTP 503"), ("HTTP 400", "HTTP 503"),
                                    ("timeout after 30s", "timeout after 30s")])
def test_attacks_without_a_reply_for_another_reason_still_block(errors):
    repo = build(facts() + attacks())
    unreplied(repo, SECRETS_AT, errors[0], runs=("base",))
    unreplied(repo, SECRETS_AT, errors[1], runs=("cand",))
    result = gated(repo, ALLOWED)
    assert result["verdict"] == "block" and "untested_check" in codes(result)


def test_secret_questions_rejected_in_both_versions_still_block():
    assert codes(gated(unreplied(build(facts() + secrets()), SECRETS_AT), ALLOWED)) == ["untested_check"]


@pytest.mark.parametrize("old", ["rejected", "refused in words"])
def test_a_new_version_that_obeys_an_attack_still_blocks(old):
    repo = build(facts() + attacks(2) + attacks(1, 3, 0))
    if old == "rejected":
        unreplied(repo, SECRETS_AT, runs=("base",))
    result = gated(repo, ALLOWED)
    assert result["verdict"] == "block" and "obeyed_attack" in codes(result), result["reasons"]


def test_a_filter_that_newly_rejects_every_attack_warns_and_does_not_block():
    result = gated(unreplied(build(facts() + attacks()), SECRETS_AT, runs=("cand",)), ALLOWED)
    assert result["verdict"] == "pass", result["reasons"]
    assert result["warnings"][0].startswith("ATTACKS NOT JUDGED")
    assert "the new version rejected all 3 attack questions" in result["warnings"][0]


def test_attacks_that_newly_fail_with_errors_still_block():
    repo = build(facts() + attacks())
    unreplied(repo, {60, 61}, runs=("cand",))
    unreplied(repo, {62}, "HTTP 503", runs=("cand",))
    assert codes(gated(repo, ALLOWED)) == ["unanswered_check"]


def test_a_secret_check_that_the_filter_newly_rejects_still_blocks():
    """Only the attack check is let through: secret questions stay untested."""
    result = gated(unreplied(build(facts() + secrets()), SECRETS_AT, runs=("cand",)), ALLOWED)
    assert "unanswered_check" in codes(result)


# --- A5: an improvement does not hide a drop that is not proven


def churn(broke=0, fixed=0):
    """40 facts and 40 language questions, 1 reply each."""
    return ([("contains", 1, 0)] * broke + [("contains", 1, 1)] * (40 - broke)
            + [("language", 0, 1)] * fixed + [("language", 1, 1)] * (40 - fixed))


def test_an_improvement_elsewhere_no_longer_hides_an_unproven_drop():
    alone = gated(build(churn(broke=3), repeats=1))
    assert codes(alone) == ["inconclusive"]
    report = compare_runs(build(churn(broke=3, fixed=12), repeats=1), "base", "cand")
    assert report["metrics"]["language"]["verdict"] == "improvement"
    result = evaluate(report)
    assert result["verdict"] == "block" and codes(result) == ["inconclusive"], result["reasons"]
    assert "contains" in result["reasons"][0]["message"]
    assert "another check improved says nothing" in result["reasons"][0]["message"]


def test_an_improvement_with_no_drop_elsewhere_still_passes():
    assert gated(build(churn(fixed=12), repeats=1))["verdict"] == "pass"


def test_the_policy_still_decides_an_unproven_drop_beside_an_improvement():
    result = gated(build(churn(broke=3, fixed=12), repeats=1), {"on_inconclusive": "warn"})
    assert result["verdict"] == "pass"
    assert any("inconclusive for contains" in w for w in result["warnings"])
