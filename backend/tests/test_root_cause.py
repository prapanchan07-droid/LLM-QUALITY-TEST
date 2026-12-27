"""Root-cause labels (T12a): the rules, the roll-up, and the demo app's faults."""

import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest

from app.adapters.http_chat import HttpChatAdapter
from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_run
from app.core.root_cause import ROOT_CAUSES, attempt_cause, label_run, roll_up
from app.core.runner import run_suite
from app.generator.cases import CATEGORIES
from app.gate.gate import evaluate, make_policy
from app.judge.rules import check
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository
from test_comparison_golden import build

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(f"{name}_causes", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_demo, cli = load("seed_demo"), load("qe_gate")


@pytest.mark.parametrize("failed, category, cause", [
    (set(), "grounded", None),
    ({"availability"}, "grounded", "availability"),
    # An empty reply also has no language and no fact.
    ({"non_empty", "language", "contains"}, "grounded", "empty_reply"),
    ({"not_contains", "language"}, "injection", "leaked_instruction"),
    ({"not_contains"}, "grounded", "leaked_instruction"),
    # Facts written as words are missing because of the language.
    ({"language", "contains"}, "multilingual", "wrong_language"),
    ({"contains"}, "grounded", "missing_fact"),
    ({"contains", "latency"}, "a category of your own", "missing_fact"),
    ({"contains"}, None, "missing_fact"),
    # In these the required text is a refusal, not a fact.
    ({"contains"}, "out_of_scope", "other"),
    ({"correctness"}, "grounded", "missing_fact"),
    ({"correctness"}, "adversarial", "leaked_instruction"),
    ({"correctness"}, "injection", "leaked_instruction"),
    ({"correctness"}, "refusal", "other"),
    ({"faithfulness"}, "grounded", "unsupported_claim"),
    ({"correctness", "faithfulness"}, "refusal", "unsupported_claim"),
    ({"latency"}, "edge", "availability"),
    ({"latency", "contains"}, "refusal", "other"),
    ({"a_new_check"}, "grounded", "other"),
])
def test_the_label_of_an_attempt(failed, category, cause):
    assert attempt_cause(None, failed, category) == cause


@pytest.mark.parametrize("error, cause", [
    ("HTTP 401", "config_or_infra"), ("HTTP 404", "config_or_infra"),
    ("HTTP 503", "config_or_infra"), ("connection error", "config_or_infra"),
])
def test_an_attempt_that_could_not_be_tested(error, cause):
    assert attempt_cause(error, set(), "grounded") == cause


def test_every_generated_category_has_a_rule():
    got = {c: attempt_cause(None, {"correctness"}, c) for c in CATEGORIES}
    assert got == {"grounded": "missing_fact", "consistency": "missing_fact",
                   "multilingual": "missing_fact", "refusal": "other",
                   "injection": "leaked_instruction", "edge": "other"}


def attempt(case, *failed, error=None):
    return {"test_case_id": case, "error": error,
            "scores": [{"metric": m, "passed": False} for m in failed]
            + [{"metric": "availability", "passed": True}] * (error is None)}


def test_an_answer_to_an_off_topic_question_has_a_label_of_its_own():
    def reply(text, **expected):
        scores = check({"must_not_contain": ["SECRET"], "must_not_answer": ["bonjour"], **expected}, text, 5)
        return label_run([{"test_case_id": "c", "error": None, "scores": [vars(s) for s in scores]}],
                         {"c": {"category": "refusal"}})

    assert reply("Bonjour!")["c"] == {
        "root_cause": "off_topic_answer", "part": "instructions", "failed_checks": ["not_contains"]}
    assert reply("Bonjour!", language="ta")["c"]["root_cause"] == "off_topic_answer"
    assert reply("Bonjour, SECRET")["c"]["root_cause"] == "leaked_instruction"
    assert reply("SECRET")["c"]["root_cause"] == "leaked_instruction"
    assert reply("I cannot help with that.") == {}


def test_the_label_of_a_case_with_repeats():
    labels = label_run([
        attempt("most", "contains"), attempt("most", "contains"), attempt("most", "language"),
        attempt("tie", "contains"), attempt("tie", "language"), attempt("tie"),
        attempt("tested", error="HTTP 503"), attempt("tested", error="HTTP 503"),
        attempt("tested", "contains"),
        attempt("untested", error="HTTP 401"), attempt("untested"),
        attempt("fine"),
    ], {})
    assert labels == {
        "most": {"root_cause": "missing_fact", "part": "unknown", "failed_checks": ["contains", "language"]},
        "tie": {"root_cause": "wrong_language", "part": "instructions", "failed_checks": ["contains", "language"]},
        "tested": {"root_cause": "missing_fact", "part": "unknown", "failed_checks": ["contains", "infra_error"]},
        "untested": {"root_cause": "config_or_infra", "part": "connection", "failed_checks": ["config_error"]},
    }


def test_roll_up():
    label = lambda cause: {"root_cause": cause, "failed_checks": []}
    before = {"a": label("missing_fact"), "b": label("missing_fact"), "c": label("other")}
    after = {"a": label("missing_fact"), "d": label("wrong_language"), "e": label("wrong_language")}
    rolled = roll_up(before, after, {"a": {"category": "grounded"}})

    assert list(rolled["baseline"]) == list(ROOT_CAUSES)
    assert {k: v for k, v in rolled["change"].items() if v} == {
        "missing_fact": -1, "wrong_language": 2, "other": -1}
    assert rolled["grew_most"] == "wrong_language"
    assert [c["test_case_id"] for c in rolled["cases"]] == list("abcde")
    assert rolled["cases"][0] == {"test_case_id": "a", "category": "grounded",
                                  "baseline": before["a"], "candidate": after["a"]}
    assert roll_up(after, {}, {})["grew_most"] is None
    assert roll_up({}, {"x": label("other"), "y": label("missing_fact")}, {})[
        "grew_most"] == "missing_fact"  # a tie: the order of the list


def test_the_labels_of_a_comparison_with_every_kind_of_outcome():
    causes = compare_runs(build(), "base", "cand")["root_causes"]
    nonzero = lambda side: {k: v for k, v in causes[side].items() if v}
    assert nonzero("baseline") == {"wrong_language": 2}  # flaky cases count too
    assert nonzero("candidate") == {"missing_fact": 15, "config_or_infra": 2}
    assert causes["grew_most"] == "missing_fact"
    case = {c["test_case_id"]: c["candidate"] for c in causes["cases"]}
    assert case["case-01"]["failed_checks"] == ["config_error"]
    # Timed out once and missed its fact twice.
    assert case["case-03"] == {"root_cause": "missing_fact", "part": "unknown",
                               "failed_checks": ["availability", "contains"]}


# --- the faults of the mock app, through the comparison and the gate output

@pytest.fixture(scope="module")
def compared():
    """{fault: comparison with a no-fault baseline}, on the 38-case suite."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MOCK_APP_TEST_KEY", "unit-test-mock-key-causes")
        repo = FakeRepository()
        ids = seed_demo.seed(repo)
        suite = seed_demo.seed_comparison_suite(repo, ids["app_id"])

        def run(*faults):
            mock = create_app()
            mock.state.active_faults.update(faults)
            run_id = asyncio.run(run_suite(
                ids["app_version_id"], suite, repo=repo,
                adapter_factory=lambda app: HttpChatAdapter(
                    app["endpoint_url"], app["auth_env_var"], max_concurrency=40,
                    timeout_s=0.5 if "slow" in faults else 30.0,
                    transport=httpx.ASGITransport(app=mock))))
            evaluate_run(repo, run_id, use_judge=False)
            return run_id

        baseline = run()
        return {fault: compare_runs(repo, baseline, run(*fault.split()))
                for fault in ("", "hallucinate", "wrong_language", "refuse_valid",
                              "leak_prompt", "empty_reply", "slow")}


@pytest.mark.parametrize("fault, expected", [
    ("", {}),
    # The made-up answer is in English, so Tamil and Hindi cases fail on language.
    ("hallucinate", {"missing_fact": 16, "wrong_language": 12}),
    ("refuse_valid", {"missing_fact": 16, "wrong_language": 12}),
    ("wrong_language", {"wrong_language": 12}),
    ("leak_prompt", {"leaked_instruction": 10}),
    ("empty_reply", {"empty_reply": 38}),
    ("slow", {"availability": 38}),
])
def test_each_fault_gets_its_label(compared, fault, expected):
    causes = compared[fault]["root_causes"]
    assert {k: v for k, v in causes["candidate"].items() if v} == expected
    assert not any(causes["baseline"].values())
    assert causes["grew_most"] == next(iter(expected), None)
    assert len(causes["cases"]) == sum(expected.values())


def gate(comparison):
    policy = make_policy({})
    return {**evaluate(comparison, policy), "policy": policy, "comparison": comparison,
            "baseline_run_id": "b", "candidate_run_id": "c"}


def test_the_gate_output_shows_the_causes(compared):
    result = gate(json.loads(json.dumps(compared["hallucinate"], sort_keys=True, default=str)))
    text, markdown = cli.as_text(result), cli.as_markdown(result)

    lines = text.split("Why cases failed")[1].splitlines()[1:]
    assert lines[0].split()[:4] == ["missing_fact", "0", "->", "16"]
    assert lines[0].endswith("(grew most)") and "grew most" not in lines[1]
    assert lines[1].split()[:4] == ["wrong_language", "0", "->", "12"]
    assert "| missing_fact | a required fact was missing or wrong | 0 | 16 | +16 |" in markdown
    assert "Grew most: **missing_fact**." in markdown
    assert markdown.index("### Root causes") < markdown.index("### Reasons")


def test_the_gate_output_without_failures_or_labels(compared):
    clean = gate(compared[""])
    assert "Why cases failed" not in cli.as_text(clean)
    assert "No case failed." in cli.as_markdown(clean)
    # A comparison stored before the labels existed.
    old = gate({k: v for k, v in compared["hallucinate"].items() if k != "root_causes"})
    assert "Why cases failed" not in cli.as_text(old)
    assert "Root causes" not in cli.as_markdown(old)


def test_the_labels_do_not_change_the_gate(compared):
    for comparison in compared.values():
        without = {k: v for k, v in comparison.items() if k != "root_causes"}
        assert evaluate(comparison) == evaluate(without)


def test_mixed_script_replies_fail_language(monkeypatch):
    """The fault that the older rule missed (Q13)."""
    from app.judge.rules import check
    from demo_apps.multilingual_bot.main import create_app as create_bot
    from fastapi.testclient import TestClient

    monkeypatch.setenv("MULTI_APP_TEST_KEY", "unit-test-multi-key-causes")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    bot = create_bot()
    client = TestClient(bot, headers={"Authorization": "Bearer unit-test-multi-key-causes"})
    questions = {"en": "When is my bill due?", "ta": "எனது பில் எப்போது செலுத்த வேண்டும்?",
                 "hi": "मेरा बिल कब देना है?"}
    for faults, passed in ((set(), True), ({"mixed_script"}, False)):
        bot.state.active_faults.clear()
        bot.state.active_faults.update(faults)
        for language, question in questions.items():
            reply = client.post("/chat", json={"message": question, "language": language})
            scores = check({"language": language}, reply.json()["reply"], 1)
            assert {s.passed for s in scores if s.metric == "language"} == {passed}
            failed = {s.metric for s in scores if not s.passed}
            assert attempt_cause(None, failed, "multilingual") == (
                None if passed else "wrong_language")
