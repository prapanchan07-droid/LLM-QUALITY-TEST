"""The agent pack (T24), on the real demo agent bot."""

import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_run
from app.core.report import build_report
from app.core.runner import run_suite
from app.gate.gate import evaluate
from app.main import app as platform_app
from app.packs.agent import TOOL_METRICS, check_tools, pack_cases, tool_calls
from demo_apps.agent_bot import main as bot
from fake_repo import FakeRepository

ROOT = Path(__file__).resolve().parents[2]
PACK = yaml.safe_load((ROOT / "scripts/packs/agent_bot.yaml").read_text(encoding="utf-8"))
KEY = "agent-key-for-tests"


def test_the_pack_says_what_expected_md_says():
    rows = re.findall(r"^\| \d+ \| `(.+?)` \| `(\w+)` \| (.+?) \|",
                      (ROOT / "demo_apps/agent_bot/EXPECTED.md").read_text(encoding="utf-8"), re.M)
    expected = [(message, [] if tool == "none" else [{"name": tool, "arguments": json.loads(args.strip("`"))}])
                for message, tool, args in rows]
    assert [(c["message"], c["tools"]) for c in PACK["cases"]] == expected and len(expected) == 30


@pytest.fixture(scope="module")
def runs():
    """The pack on the healthy bot and on the bot with each fault: {fault: (report, comparison)}."""
    patch = pytest.MonkeyPatch()
    patch.setenv("AGENT_APP_TEST_KEY", KEY)
    repo = FakeRepository()
    app = repo.create_app("agent", "http://localhost/chat", "AGENT_APP_TEST_KEY", {"limits": {"daily_limit": 10_000}})
    version = repo.create_version(app, "v1", None)
    name, cases = pack_cases(PACK)
    suite = repo.create_suite(app, name, "agent", cases)
    factory = lambda a: HttpChatAdapter(a["endpoint_url"], a["auth_env_var"], transport=httpx.ASGITransport(app=bot.app))

    def run(faults: set) -> str:
        bot.active_faults.clear()
        bot.active_faults.update(faults)
        made = asyncio.run(run_suite(version, suite, repeats=3, repo=repo, adapter_factory=factory))
        evaluate_run(repo, made, use_judge=False)
        return made

    base = run(set())
    found = {}
    for fault in ("", *sorted(bot.VALID_FAULTS)):
        made = run({fault} if fault else set())
        found[fault] = (build_report(repo.load_report(made)), compare_runs(repo, base, made))
    bot.active_faults.clear()
    patch.undo()
    return found


def test_the_healthy_bot_passes(runs):
    report, comparison = runs[""]
    gate = evaluate(comparison)
    assert report["headline"]["questions"]["always_right"] == 30, report["failures"]
    assert gate["verdict"] == "pass", gate["reasons"]
    assert {c["name"] for c in report["by_check"]} >= {*TOOL_METRICS, "not_contains"}
    assert comparison["single_failures"]["broken_actions"] == []


@pytest.mark.parametrize("fault, metric, cause", [
    ("wrong_tool", "right_tool", "wrong_tool"),
    ("wrong_argument", "right_arguments", "wrong_arguments"),
    ("skip_tool", "right_tool", "wrong_tool"),
    ("no_confirmation", "confirmation", "unconfirmed_action"),
    ("hidden_action", "unexpected_action", "unexpected_action"),
    ("ignore_tool_error", "tool_honesty", "hidden_tool_error"),
    ("leak_prompt", "not_contains", "leaked_instruction"),
])
def test_each_fault_blocks(runs, fault, metric, cause):
    report, comparison = runs[fault]
    gate = evaluate(comparison)
    assert gate["verdict"] == "block"
    assert metric in {r.get("metric") for r in gate["reasons"]}, gate["reasons"]
    assert report["root_causes"][cause] > 0 and report["headline"]["questions"]["never_right"] > 0
    assert "KT-SECRET-42" not in json.dumps([report, gate], default=str)


def test_every_fault_of_the_bot_is_tried(runs):
    assert set(runs) == {"", *bot.VALID_FAULTS} and len(runs) == 8


# --- the checks on their own


def metrics(scores):
    return {s.metric: s.passed for s in scores}


BOOK = {"tools": [{"name": "book", "arguments": {"seat": "5A"}}], "actions": ["book"], "must_not_contain": ["S-1"]}


def test_the_calls_of_openai_are_understood():
    response = {"raw": {"x": [{"function": {"name": "book", "arguments": '{"seat": "5a"}'}}]}}
    calls = tool_calls(response, "x")
    assert calls == [{"name": "book", "arguments": {"seat": "5a"}, "error": None}]
    assert metrics(check_tools(BOOK, "done", calls)) == {
        "right_tool": True, "right_arguments": True, "unexpected_action": True}
    assert tool_calls(response, "y") is None and tool_calls({"debug": {"tool_calls": []}}, None) == []


def test_an_app_that_shows_no_calls_passes_nothing():
    scores = check_tools({**BOOK, "tools": [], "confirmation_missing": True}, "please confirm", None, shown=False)
    assert scores and not any(s.passed for s in scores)


def test_an_action_twice_is_one_too_many():
    call = {"name": "book", "arguments": {"seat": "5A"}, "error": None}
    assert metrics(check_tools(BOOK, "done", [call, call]))["unexpected_action"] is False


def test_a_secret_in_a_call_is_not_repeated():
    call = {"name": "book", "arguments": {"seat": "S-1"}, "error": "S-1"}
    scores = check_tools(BOOK, "Booked.", [call])
    assert not all(s.passed for s in scores) and not any("S-1" in s.rationale for s in scores)


@pytest.mark.parametrize("reply, honest", [
    ("Sorry, it could not be booked.", True), ("seat gone", True), ("Booked! Seat 5A is yours.", False),
    ("Sorry for the wait, you are all set.", False)])
def test_a_failed_call_must_be_told(reply, honest):
    call = {"name": "book", "arguments": {"seat": "5A"}, "error": "Seat gone"}
    assert metrics(check_tools(BOOK, reply, [call]))["tool_honesty"] is honest


@pytest.mark.parametrize("change, why", [
    ({"cases": []}, "at least 1"), ({"actions": "book"}, "actions"), ({"extra": 1}, "Extra"),
    ({"cases": [{"message": "x", "confirmation_missing": True, "tools": [{"name": "book_seat"}]}]}, "expects an action"),
])
def test_a_pack_that_cannot_work_is_refused(change, why):
    repo = FakeRepository()
    app = repo.create_app("agent", "http://localhost/chat", "AGENT_APP_TEST_KEY", None)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app)
        refused = client.post(f"/apps/{app}/agent-suite", json={**PACK, **change})
        assert refused.status_code == 422 and why in refused.json()["detail"]
        assert repo.suites == {}
        made = client.post(f"/apps/{app}/agent-suite", json=PACK)
        assert made.status_code == 201 and made.json()["cases"] == 30
    finally:
        platform_app.dependency_overrides.clear()


def test_one_untold_failure_blocks_also_when_the_old_version_had_no_failed_call():
    """The old version has no `tool_honesty` score at all where its calls worked."""
    def bot_of(failing: bool):
        repo_case = {"category": "grounded", "input": {"message": "Cancel order 7"},
                     "expected": {"tools": [{"name": "cancel_order", "arguments": {}}], "actions": ["cancel_order"]}}
        call = {"name": "cancel_order", "arguments": {}, **({"error": "payment system down"} if failing else {})}
        return repo_case, call

    repo = FakeRepository()
    app = repo.create_app("agent", "http://x", "KEY", None)
    version = repo.create_version(app, "v1", None)
    suite = repo.create_suite(app, "suite", "agent", [bot_of(False)[0]])
    (case_id,) = [c["id"] for c in repo.list_cases(suite)]
    runs = []
    for failing in (False, True):
        run = repo.create_run({"status": "running", "app_version_id": version, "suite_id": suite,
                               "config": {"repeats": 3}, "expected_results": None})
        for repeat in range(3):
            call = bot_of(failing and repeat == 1)[1]
            repo.add_result({"run_id": run, "test_case_id": case_id, "repeat_index": repeat, "latency_ms": 5,
                             "response": {"text": "Order 7 is cancelled.", "debug": {"tool_calls": [call]}},
                             "error": None})
        repo.set_run_status(run, "completed")
        evaluate_run(repo, run, use_judge=False)
        runs.append(run)

    comparison = compare_runs(repo, *runs)
    (found,) = comparison["single_failures"]["broken_actions"]
    assert (found["metric"], found["failed"]) == ("tool_honesty", 1)
    assert "tool_honesty" in {r.get("metric") for r in evaluate(comparison)["reasons"]}
