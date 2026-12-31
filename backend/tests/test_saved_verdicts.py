"""Saved verdicts of the AI judge are never lost without a word (D5).

Every judge here is a fake: no AI is called."""

import asyncio
import json

import pytest

from app.core import evaluator
from app.core.evaluator import evaluate_run, summarize
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider, Reply
from app.core.runner import run_suite
from app.judge.rules import RULE_VERSION
from fake_repo import FakeRepository
from test_evaluator import ids, key, repo, run, seed_demo  # noqa: F401 (fixtures)


class Judge(FakeProvider):
    """Passes what it is asked, `answers` times. Then it fails like a used-up quota."""

    def __init__(self, answers, name="gemini"):
        super().__init__(name=name)
        self.answers = answers

    def generate(self, request):
        if not self.answers:
            raise self.rate_limited(retry_after=60)
        self.answers -= 1
        items = json.loads(request.prompt)["items"]
        return Reply(json.dumps({"judgements": [
            {"item": i["item"], "metric": m, "verdict": "pass", "score": 1, "reason": f"by {self.name}"}
            for i in items for m in i["metrics"]
        ]}), request.model, 1, 1)


def client(tmp_path, answers, name="gemini"):
    """Its own cache, as on another server: nothing is answered from before."""
    folder = tmp_path / f"{name}-{len(list(tmp_path.iterdir()))}"
    folder.mkdir()
    return LLMClient([Judge(answers, name)], Budget(folder / "budget.sqlite", 50, 100), folder / "cache",
                     order=[name])


def saved(repo, run_id):
    return sorted((s["result_id"], s["metric"], s["judge"], s["passed"], s["rationale"], s["rule_version"])
                  for s in repo.list_scores(run_id) if s["judge"] != "rule")


def judged_run(repo, ids, tmp_path):
    """A run of which all ten replies (two batches) have verdicts."""
    run_id = run(repo, ids)
    evaluate_run(repo, run_id, client=client(tmp_path, 2), use_judge=True)
    assert len({row[0] for row in saved(repo, run_id)}) == 10
    return run_id


def note(repo, run_id):
    return summarize(repo, run_id)["evaluation_error"]


@pytest.mark.parametrize("answers", [0, 1])
def test_a_judge_that_does_not_answer_keeps_the_saved_verdicts(repo, ids, tmp_path, answers):
    run_id = judged_run(repo, ids, tmp_path)
    before = saved(repo, run_id)

    evaluate_run(repo, run_id, client=client(tmp_path, answers), use_judge=True)

    assert saved(repo, run_id) == before
    assert summarize(repo, run_id)["unjudged"] == 0
    missing = "every call failed" if answers == 0 else "5 of 10 replies"
    assert note(repo, run_id).startswith(f"the judge gave no verdict ({missing})")
    kept = 10 if answers == 0 else 5
    assert f"the earlier verdicts of {kept} of these replies are kept" in note(repo, run_id)
    assert "removed" not in note(repo, run_id)


def test_another_judge_that_does_not_answer_keeps_the_saved_verdicts(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)
    before = saved(repo, run_id)

    evaluate_run(repo, run_id, client=client(tmp_path, 0, "claude"), use_judge=True, judge_by="claude")

    assert saved(repo, run_id) == before


def test_two_judges_are_never_mixed_and_the_loss_is_said(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)

    evaluate_run(repo, run_id, client=client(tmp_path, 1, "claude"), use_judge=True, judge_by="claude")

    after = saved(repo, run_id)
    assert {row[2].split(":")[0] for row in after} == {"claude"}
    assert len({row[0] for row in after}) == 5 and summarize(repo, run_id)["unjudged"] == 5
    assert "saved verdicts of the AI judge on 10 replies were removed" in note(repo, run_id)


def test_the_same_judge_answering_again_removes_nothing(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)

    evaluate_run(repo, run_id, client=client(tmp_path, 2), use_judge=True)

    assert len({row[0] for row in saved(repo, run_id)}) == 10
    assert note(repo, run_id) is None


def test_rules_only_keeps_verdicts_of_the_current_rules_without_a_note(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)
    before = saved(repo, run_id)

    evaluate_run(repo, run_id)

    assert saved(repo, run_id) == before
    assert note(repo, run_id) is None


def made_under(repo, run_id, version):
    """As if the run had been evaluated under another rule version."""
    for score in repo.list_scores(run_id):
        score["rule_version"] = version


@pytest.fixture
def no_ai(monkeypatch):
    """From the moment it is called, any use of the judge fails the test."""
    def forbid():
        def called(*args, **kwargs):
            raise AssertionError("the AI was called")

        monkeypatch.setattr("app.core.evaluator.judge", called)
        monkeypatch.setattr("app.core.evaluator.get_client", called)

    return forbid


def test_verdicts_of_version_6_are_carried_over_to_passing_replies(repo, ids, tmp_path, no_ai):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 6)
    before = saved(repo, run_id)
    no_ai()

    evaluate_run(repo, run_id)

    after = saved(repo, run_id)
    assert [row[:4] for row in after] == [row[:4] for row in before]  # reply, metric, judge, verdict
    assert {row[5] for row in after} == {RULE_VERSION}
    assert {row[4] for row in after} == {"by gemini (carried over from rule version 6)"}
    assert summarize(repo, run_id)["unjudged"] == 0
    assert note(repo, run_id) == "saved AI verdicts of 10 replies were carried over from rule version 6"

    evaluate_run(repo, run_id)  # they are of this version now, and stay marked

    assert saved(repo, run_id) == after
    assert note(repo, run_id) is None


def test_a_version_6_verdict_on_a_reply_that_fails_now_is_removed(repo, ids, tmp_path, no_ai):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 6)
    case = next(iter(repo.cases.values()))
    case["expected"] = {**case["expected"], "must_contain": ["no reply says this"]}
    no_ai()

    evaluate_run(repo, run_id)

    assert len({row[0] for row in saved(repo, run_id)}) == 9
    assert "carried over" in note(repo, run_id)
    assert "saved verdicts of the AI judge on 1 reply were removed" in note(repo, run_id)


def test_a_reply_that_fails_only_the_same_answer_check_is_not_carried_over(tmp_path):
    repo = FakeRepository()
    app = repo.create_app("app", "http://x", "KEY", None)
    suite = repo.create_suite(app, "suite", "p", [
        {"category": "grounded", "input": {"message": "How long?"},
         "expected": {"behaviour": "says how long", "same_answer": ["30 days"]}}])
    test_case, = repo.list_cases(suite)
    run_id = repo.create_run({"status": "running", "app_version_id": repo.create_version(app, "v1", None),
                              "suite_id": suite, "config": {"repeats": 2}, "expected_results": None})
    for repeat, text in enumerate(["It is 30 days.", "It is 45 days."]):
        repo.add_result({"run_id": run_id, "test_case_id": test_case["id"], "repeat_index": repeat,
                         "latency_ms": 5, "response": {"text": text}, "error": None})
    repo.set_run_status(run_id, "completed")
    evaluate_run(repo, run_id, client=client(tmp_path, 1), use_judge=True)
    assert len(saved(repo, run_id)) == 2
    made_under(repo, run_id, 6)

    evaluate_run(repo, run_id)

    assert saved(repo, run_id) == []
    assert "on 2 replies were removed" in note(repo, run_id)


@pytest.mark.parametrize("use_judge", [False, True])
def test_verdicts_of_version_5_are_removed_and_the_loss_is_said(repo, ids, tmp_path, use_judge):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 5)

    evaluate_run(repo, run_id, client=client(tmp_path, 0), use_judge=use_judge)

    assert saved(repo, run_id) == []
    assert len({s["rule_version"] for s in repo.list_scores(run_id)}) == 1
    assert "saved verdicts of the AI judge on 10 replies were removed" in note(repo, run_id)
    assert "carried over" not in note(repo, run_id)
    # A comparison takes a note that starts so as "the judge was asked".
    assert note(repo, run_id).startswith("the judge") == use_judge


def test_verdicts_of_version_9_are_carried_over(repo, ids, tmp_path, no_ai):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 9)
    no_ai()

    evaluate_run(repo, run_id)

    assert {row[5] for row in saved(repo, run_id)} == {RULE_VERSION}
    assert note(repo, run_id) == "saved AI verdicts of 10 replies were carried over from rule version 9"


def test_verdicts_of_versions_6_to_8_are_all_carried_over(repo, ids, tmp_path, no_ai):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 7)
    first, second = list(dict.fromkeys(row[0] for row in saved(repo, run_id)))[:2]
    for score in repo.list_scores(run_id):
        if score["result_id"] in (first, second):
            score["rule_version"] = 6 if score["result_id"] == first else 8
    no_ai()

    evaluate_run(repo, run_id)

    assert {row[5] for row in saved(repo, run_id)} == {RULE_VERSION} and len({row[0] for row in saved(repo, run_id)}) == 10
    assert note(repo, run_id) == "saved AI verdicts of 10 replies were carried over from rule versions 6, 7 and 8"


@pytest.mark.parametrize("older", [6, RULE_VERSION])
def test_a_later_rule_version_carries_nothing_over_by_itself(repo, ids, tmp_path, monkeypatch, older):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, older)
    monkeypatch.setattr(evaluator, "RULE_VERSION", RULE_VERSION + 1)

    evaluate_run(repo, run_id)

    assert saved(repo, run_id) == []
    assert "on 10 replies were removed" in note(repo, run_id)


def test_version_6_verdicts_of_two_judges_are_not_carried_over(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 6)
    first = saved(repo, run_id)[0][0]
    for score in repo.list_scores(run_id):
        if score["result_id"] == first and score["judge"] != "rule":
            score["judge"] = "claude:another"

    evaluate_run(repo, run_id)

    assert saved(repo, run_id) == []
    assert "on 10 replies were removed" in note(repo, run_id)


@pytest.mark.parametrize("judge_name, carried", [("gemini", 5), ("claude", 0)])
def test_beside_new_verdicts_only_the_same_judge_is_carried_over(repo, ids, tmp_path, judge_name, carried):
    run_id = judged_run(repo, ids, tmp_path)
    made_under(repo, run_id, 6)

    evaluate_run(repo, run_id, client=client(tmp_path, 1, judge_name), use_judge=True,
                 **({"judge_by": "claude"} if judge_name == "claude" else {}))

    after = saved(repo, run_id)
    assert {row[2].split(":")[0] for row in after} == {judge_name}
    assert len({row[0] for row in after if "carried over" in row[4]}) == carried
    assert len({row[0] for row in after}) == 5 + carried


def test_a_verdict_on_a_reply_that_fails_the_rules_now_is_said_to_be_removed(repo, ids, tmp_path):
    run_id = judged_run(repo, ids, tmp_path)
    case = next(iter(repo.cases.values()))
    case["expected"] = {**case["expected"], "must_contain": ["no reply says this"]}

    evaluate_run(repo, run_id)

    assert len({row[0] for row in saved(repo, run_id)}) == 9
    assert "saved verdicts of the AI judge on 1 reply were removed" in note(repo, run_id)


def test_a_first_evaluation_has_nothing_to_report(repo, ids):
    run_id = run(repo, ids)

    evaluate_run(repo, run_id)

    assert note(repo, run_id) is None
