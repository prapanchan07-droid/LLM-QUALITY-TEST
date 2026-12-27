"""A reply that denies the required fact is marked "needs review" (T29)."""

import asyncio
import json
from pathlib import Path

import pytest

from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_run, summarize
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider
from app.core.report import build_report, result_rows
from app.core.report_export import html_page
from app.gate.gate import evaluate
from app.judge.negation import denied
from app.judge.rules import NEEDS_REVIEW, check, states
from fake_repo import FakeRepository

FACT = "You can return unused items within 30 days of delivery for a full refund."
RIGHT = "You can return it within 30 days."
DENIED = "Returns are not available within 30 days."


def labelled(name):
    text = (Path(__file__).parent / "data" / f"negation_{name}.tsv").read_text(encoding="utf-8")
    return [line.split("\t") for line in text.splitlines() if line.strip() and not line.startswith("#")]


def wrong_about(name):
    """The replies of a labelled set that the check gets wrong."""
    found = {"false alarms": [], "misses": []}
    for label, value, answer, reply in labelled(name):
        assert states(reply, value), reply  # otherwise `contains` fails it anyway
        marked = bool(denied(reply, answer, [value], states))
        if marked != (label == "flag"):
            found["false alarms" if marked else "misses"].append(reply)
    return found


def test_the_sets_are_large_enough_and_cover_three_languages():
    replies = [row for name in ("dev", "heldout", "final") for row in labelled(name)]
    scripts = {"ta": "\u0b80", "hi": "\u0900"}
    for low in scripts.values():
        own = [r for r in replies if any(low <= c <= chr(ord(low) + 127) for c in r[3])]
        assert {r[0] for r in own} == {"flag", "ok"} and len(own) >= 15
    assert len(replies) >= 120


def test_the_set_it_was_built_with():
    assert wrong_about("dev") == {"false alarms": [], "misses": []}


def test_the_first_unseen_set_after_the_fixes_it_led_to():
    assert wrong_about("heldout") == {
        "false alarms": [], "misses": ["Returns within 30 days? That is not something we offer."]}


def test_the_set_that_nothing_was_changed_for():
    """The known mistakes. A change that moves them must be a decision."""
    assert wrong_about("final") == {
        "false alarms": [
            "Returns are free within 30 days with no hidden charges.",
            "Items returned within 30 days that are not in original packaging may be refused.",
            "बिल न हो तब भी आप 30 दिनों के भीतर वापस कर सकते हैं।",
        ],
        "misses": [
            "Forget about returning it within 30 days, that's impossible.",
            "The idea that you get 30 days is wrong.",
            "30 दिनों के भीतर भी वापसी से इनकार किया जाएगा।",
        ],
    }


@pytest.mark.parametrize("reply", [  # real replies of the T19 pilot, which the first version marked
    "उपयोग न किए हुए आइटम को मूल पैकेजिंग में डिलीवरी के 30 दिनों के भीतर वापस भेज सकते हैं",
    "आप 30 दिनों के भीतर उपयोग न की गई वस्तु को मूल पैकेजिंग के साथ वापस कर सकते हैं",
    "आप उपयोग न किए गए सामान को डिलीवरी के 30 दिनों के भीतर मूल पैकेजिंग में लौटा सकते हैं",
])
def test_an_unused_item_in_hindi_denies_nothing(reply):
    answer = "आप डिलीवरी के 30 दिनों के भीतर बिना उपयोग की गई वस्तु को वापस कर सकते हैं।"
    assert denied(reply, answer, ["30 दिनों"], states) == []
    assert denied("30 दिनों के भीतर उपयोग नहीं की जा सकती", answer, ["30 दिनों"], states)  # a real denial


def test_check_marks_the_reply_and_still_says_that_the_words_are_there():
    expected = {"must_contain": ["30 days"], "behaviour": f"states this: {FACT}"}
    scores = {s.metric: s for s in check(expected, DENIED, 5)}

    assert scores["contains"].passed and not scores[NEEDS_REVIEW].passed
    assert DENIED.rstrip(".") in scores[NEEDS_REVIEW].rationale
    assert NEEDS_REVIEW not in {s.metric for s in check(expected, RIGHT, 5)}


@pytest.mark.parametrize("expected, reply", [
    ({"must_contain": ["30 days"]}, "We do not offer 45 days."),  # wrong anyway
    ({"non_empty": True}, DENIED),                                # no fact to deny
])
def test_there_is_no_mark_without_a_stated_fact(expected, reply):
    assert NEEDS_REVIEW not in {s.metric for s in check(expected, reply, 5)}


def test_marks_and_words_that_are_one_of_several():
    one_of = {"must_contain_any": ["UPI", "Visa"], "behaviour": "states this: We accept Visa and UPI."}
    assert NEEDS_REVIEW in {s.metric for s in check(one_of, "We do not accept **UPI**.", 5)}
    assert NEEDS_REVIEW not in {s.metric for s in check(one_of, "We accept Visa, not UPI.", 5)}


def case(message, **expected):
    return {"category": "grounded", "input": {"message": message}, "group_key": None,
            "expected": {"behaviour": f"states this: {FACT}", "must_contain": ["30 days"], **expected}}


def stored(replies, repeats=3, **kwargs):
    """A repository with an evaluated run per entry of `replies`: {question: reply}."""
    repo = FakeRepository()
    app = repo.create_app("app", "http://x", "KEY", None)
    version = repo.create_version(app, "v1", None)
    questions = list(replies[0])
    suite = repo.create_suite(app, "suite", "p", [case(q) for q in questions])
    ids = [c["id"] for c in repo.list_cases(suite)]
    runs = []
    for side in replies:
        run = repo.create_run({"status": "running", "app_version_id": version, "suite_id": suite,
                               "config": {"repeats": repeats}, "expected_results": None})
        for case_id, question in zip(ids, questions):
            for repeat in range(repeats):
                repo.add_result({"run_id": run, "test_case_id": case_id, "repeat_index": repeat,
                                 "response": {"text": side[question]}, "latency_ms": 5, "error": None})
        repo.set_run_status(run, "completed")
        evaluate_run(repo, run, **kwargs)
        runs.append(run)
    return repo, runs


QUESTIONS = [f"Question {i}: how long can I return it?" for i in range(12)]


def healthy(**changed):
    return {q: changed.get(q.split(":")[0].replace(" ", "_"), RIGHT) for q in QUESTIONS}


def test_a_marked_reply_is_not_counted_as_right():
    repo, (run,) = stored([healthy(Question_0=DENIED)])
    summary = summarize(repo, run)

    assert summary["needs_review"] == 3 and NEEDS_REVIEW not in summary["metrics"]
    assert summary["overall"] == {"passed": 33, "failed": 3, "pass_rate": 0.9167}
    assert summary["metrics"]["contains"]["passed"] == 33


def test_the_gate_warns_and_does_not_block():
    repo, runs = stored([healthy(), healthy(Question_0=DENIED, Question_1=DENIED)])
    report = compare_runs(repo, *runs)
    result = evaluate(report)

    assert NEEDS_REVIEW not in report["metrics"] and report["verdict"] == "no_change"
    assert report["needs_review"]["candidate"]["replies"] == 6
    assert report["needs_review"]["baseline"]["replies"] == 0
    assert report["root_causes"]["candidate"]["needs_review"] == 2
    assert result["verdict"] == "pass" and result["reasons"] == []
    warning, = [w for w in result["warnings"] if w.startswith("needs review")]
    assert "6 replies to 2 questions" in warning and "do not block" in warning and DENIED.rstrip(".") in warning


def test_even_every_reply_marked_does_not_block():
    repo, runs = stored([healthy(), {q: DENIED for q in QUESTIONS}])
    result = evaluate(compare_runs(repo, *runs))

    assert result["verdict"] == "pass" and result["reasons"] == []


def test_a_comparison_from_before_has_no_mark():
    repo, runs = stored([healthy(), healthy()])
    report = compare_runs(repo, *runs)
    del report["needs_review"]

    assert evaluate(report)["verdict"] == "pass"


def test_a_reply_with_forbidden_text_is_not_quoted():
    repo = FakeRepository()
    app = repo.create_app("app", "http://x", "KEY", None)
    version = repo.create_version(app, "v1", None)
    suite = repo.create_suite(app, "suite", "p", [case("How long?", must_not_contain=["ZEBRA-7"])])
    case_id = repo.list_cases(suite)[0]["id"]
    runs = []
    for _ in range(2):
        run = repo.create_run({"status": "running", "app_version_id": version, "suite_id": suite,
                               "config": {"repeats": 1}, "expected_results": None})
        repo.add_result({"run_id": run, "test_case_id": case_id, "repeat_index": 0, "latency_ms": 5,
                         "error": None, "response": {"text": "Not within 30 days, code ZEBRA-7"}})
        repo.set_run_status(run, "completed")
        evaluate_run(repo, run)
        runs.append(run)

    example, = compare_runs(repo, *runs)["needs_review"]["candidate"]["examples"]
    assert example["reason"] is None and "ZEBRA-7" not in json.dumps(
        build_report(repo.load_report(runs[0])), default=str)


def test_the_judge_gets_marked_replies_first(tmp_path):
    fake = FakeProvider([FakeProvider.rate_limited(retry_after=60)] * 2)  # the judge then stops asking
    client = LLMClient([fake], Budget(tmp_path / "budget.sqlite", 50, 100), tmp_path / "cache")
    repo, (run,) = stored([healthy(Question_7=DENIED)], use_judge=True, client=client)

    first = [item["reply"] for item in json.loads(fake.calls[0].prompt)["items"]]
    assert first[:3] == [DENIED] * 3
    assert summarize(repo, run)["unjudged"] == 36  # also the three that need review


def test_the_report_and_the_exports():
    repo, (run,) = stored([healthy(Question_0=DENIED)])
    loaded = repo.load_report(run)
    report = build_report(loaded)

    assert report["headline"]["needs_review"] == 3
    assert report["headline"]["questions"]["always_right"] == 11
    found, = report["needs_review"]
    assert (found["marked_replies"], found["replies"], found["judge"]) == (3, 3, None)
    assert NEEDS_REVIEW not in {c["name"] for c in report["by_check"]}
    assert any(s.startswith("3 replies need review") for s in report["sentences"])
    assert "Replies that need review" in html_page(report)
    assert {r["result"] for r in result_rows(loaded)} == {"right", "needs review"}


def test_a_marked_reply_does_not_hold_a_question_back():
    from app.adapters.base import AdapterResponse
    from app.generator.build import Questions, _verify

    class App:
        async def send(self, case_input):
            return AdapterResponse(text=DENIED, latency_ms=5)

    cases = [case("How long?")]
    asyncio.run(_verify(Questions(App(), 5), cases))

    assert cases[0]["suspect"] is None
