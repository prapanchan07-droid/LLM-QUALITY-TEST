"""`same_answer` (T18): a fact that nobody has confirmed can never make a reply wrong.
It is only checked that the app gives the same answer each time."""

import pytest

from app.core.evaluator import evaluate_run, summarize
from app.core.root_cause import ROOT_CAUSES, attempt_cause
from app.gate.gate import evaluate
from app.judge.rules import not_stated, same_answer
from fake_repo import FakeRepository
from test_single_failures import RIGHT, WRONG, case, codes, compare

ASK = "Please ask the office."


@pytest.mark.parametrize("replies, same", [
    ([RIGHT, RIGHT, RIGHT], True),
    ([RIGHT, "Within thirty days.", "30 days, and 10 for sale items."], True),
    ([RIGHT, "30 days, and 10 days for sale items."], True),  # more than was asked for
    ([WRONG, "It is 45 days."], True),      # not what was drafted, but always the same
    ([WRONG, "It is 45 days, for a fee of $5."], True),
    ([ASK, "The office knows."], True),     # no answer, each time
    ([RIGHT, WRONG], False), ([WRONG, "It is 60 days."], False), ([RIGHT, RIGHT, ASK], False), ([WRONG, ASK], False),
])
def test_the_replies_to_one_question_are_compared_with_each_other(replies, same):
    scores = same_answer(["30 days"], replies)
    assert [(s.metric, s.passed) for s in scores] == [("same_answer", same)] * len(replies)
    assert all(f"the {len(replies)} replies give {'the same answer' if same else 'different answers'}" in s.rationale
               for s in scores)
    states = [reply == RIGHT or "thirty" in reply or "30 days" in reply for reply in replies]
    assert [not_stated(s.rationale) for s in scores] == [[] if s else ["30 days"] for s in states]


def test_two_values_and_other_wordings():
    values = [["Visa", "a bank card"], "UPI"]
    assert all(s.passed for s in same_answer(values, ["Visa and UPI", "UPI or a bank card."]))
    one, two = same_answer(values, ["Visa and UPI", "Only Visa."])
    assert not one.passed and not_stated(two.rationale) == ["UPI"] and not_stated(one.rationale) == []
    three = same_answer(values, ["Cash only"] * 2)
    assert not_stated(three[0].rationale) == [("Visa", "a bank card"), "UPI"]


def test_one_reply_says_nothing_and_a_damaged_reason_is_no_value():
    assert same_answer(["30 days"], [RIGHT]) == []
    assert not_stated(None) == not_stated("the 2 replies; not stated: [oops") == []


def scored(replies, errors=()):
    repo = FakeRepository()
    app = repo.create_app("app", "http://x", "KEY", None)
    suite = repo.create_suite(app, "suite", "p", [
        {"category": "grounded", "input": {"message": "How long?"}, "expected": {"same_answer": ["30 days"]}}])
    test_case, = repo.list_cases(suite)
    run = repo.create_run({"status": "running", "app_version_id": repo.create_version(app, "v1", None),
                           "suite_id": suite, "config": {"repeats": 5}, "expected_results": None})
    for repeat, text in enumerate([*replies, *errors]):
        repo.add_result({"run_id": run, "test_case_id": test_case["id"], "repeat_index": repeat, "latency_ms": 5,
                         "response": {"text": "" if text in errors else text}, "error": text if text in errors else None})
    repo.set_run_status(run, "completed")
    evaluate_run(repo, run, use_judge=False)
    return summarize(repo, run)


def test_an_evaluation_compares_the_answers_of_a_run():
    summary = scored([RIGHT, RIGHT, WRONG])
    assert summary["metrics"]["same_answer"]["passed"] == 0 and summary["metrics"]["same_answer"]["failed"] == 3
    assert "contains" not in summary["metrics"]  # nobody knows which one is right
    assert "same_answer" not in scored([RIGHT])["metrics"]
    # A timeout is no answer: the others are still compared.
    assert scored([RIGHT, RIGHT], ["ReadTimeout"])["metrics"]["same_answer"]["passed"] == 2


def test_its_root_cause():
    assert attempt_cause(None, {"same_answer"}, "grounded") == "unsteady_answer" in ROOT_CAUSES
    assert attempt_cause(None, {"same_answer", "language"}, "grounded") == "wrong_language"


# --- the gate

def questions(count, before, after):
    return [(case(f"{i}?", group=f"fact:u{i}", same_answer=["30 days"]), before, after) for i in range(count)]


def test_a_changed_answer_is_told_but_does_not_block():
    report = compare(questions(1, [RIGHT], [WRONG]))
    found, = report["single_failures"]["changed_answers"]
    assert (found["question"], found["required"], found["reply"]) == ("0?", ["30 days"], WRONG)
    assert report["single_failures"]["broken_facts"] == [] and report["single_failures"]["facts"]["checked"] == 12
    result = evaluate(report)
    assert result["verdict"] == "pass"
    assert ("the answer to “0?” has changed: all 3 baseline replies say “30 days”, none of the 3 candidate replies "
            "does. One reply: “You have 45 days.”. Nobody has confirmed this fact, so it does not block") in result["warnings"]


def test_many_changed_answers_are_counted():
    warnings = evaluate(compare(questions(12, [RIGHT], [WRONG])))["warnings"]
    told = [w for w in warnings if "has changed" in w]
    assert len(told) < 12 and any(f"{12 - len(told)} more answers have changed" in w for w in warnings)


def test_an_app_that_contradicts_itself_more_often_is_blocked():
    report = compare(questions(12, [RIGHT], [RIGHT, WRONG, RIGHT]))
    assert codes(report) == ("block", ["regression"])
    reason, = evaluate(report)["reasons"]
    assert reason["metric"] == "same_answer" and "the same question got the same answer each time" in reason["message"]
    assert codes(report, gated_metrics=["contains", "language"])[0] == "pass"


def test_too_few_of_these_facts_never_make_a_gate_inconclusive():
    report = compare(questions(3, [RIGHT], [RIGHT]))
    assert report["metrics"]["same_answer"]["verdict"] == "inconclusive"
    assert codes(report) == ("pass", [])
    # Not even if nothing else is gated: then there is nothing to decide by.
    assert codes(report, gated_metrics=["same_answer"]) == ("block", ["inconclusive"])
