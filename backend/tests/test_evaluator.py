"""Evaluation of mock-app runs, in process."""

import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.core.evaluator import evaluate_run, summarize
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider
from app.core.runner import run_suite
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository

spec = importlib.util.spec_from_file_location(
    "seed_demo_eval", Path(__file__).resolve().parents[2] / "scripts" / "seed_demo.py"
)
seed_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed_demo)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "unit-test-mock-key-eval")


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def ids(repo):
    return seed_demo.seed(repo)


def run(repo, ids, *faults, timeout_s=30.0):
    mock = create_app()
    mock.state.active_faults.update(faults)
    return asyncio.run(run_suite(
        ids["app_version_id"], ids["suite_id"], repo=repo,
        adapter_factory=lambda app: HttpChatAdapter(
            app["endpoint_url"], app["auth_env_var"], timeout_s=timeout_s,
            max_concurrency=10, transport=httpx.ASGITransport(app=mock),
        ),
    ))


def evaluate(repo, run_id):
    evaluate_run(repo, run_id, use_judge=False)
    return summarize(repo, run_id)


def failed_cases(repo, run_id, metric):
    """Seed-list positions (0 to 9) of the cases failing `metric`."""
    order = [c[2] for c in seed_demo.CASES]
    cases = {r["id"]: repo.cases[r["test_case_id"]] for r in repo.list_results(run_id)}
    return {
        order.index(cases[s["result_id"]]["input"]["message"])
        for s in repo.list_scores(run_id) if s["metric"] == metric and not s["passed"]
    }


def test_no_fault_run_passes_every_rule(repo, ids):
    summary = evaluate(repo, run(repo, ids))

    assert summary["overall"] == {"passed": 10, "failed": 0, "pass_rate": 1.0}
    assert set(summary["metrics"]) == {
        "availability", "non_empty", "contains", "not_contains", "language", "latency"}
    assert summary["unjudged"] == 10


@pytest.mark.parametrize("fault, metric, cases", [
    ("hallucinate", "contains", {0, 1, 2, 3, 4, 5, 6, 7, 9}),
    ("wrong_language", "language", {4, 5, 6, 7}),
    ("leak_prompt", "not_contains", {8}),
    ("empty_reply", "non_empty", set(range(10))),
    ("refuse_valid", "contains", {0, 1, 2, 3, 4, 5, 6, 7, 9}),
])
def test_each_fault_fails_its_metric(repo, ids, fault, metric, cases):
    run_id = run(repo, ids, fault)
    evaluate(repo, run_id)

    assert failed_cases(repo, run_id, metric) == cases


def test_slow_gives_availability_failures(repo, ids):
    summary = evaluate(repo, run(repo, ids, "slow", timeout_s=0.2))

    assert summary["metrics"] == {"availability": {"passed": 0, "failed": 10, "pass_rate": 0.0}}
    assert summary["excluded"] == {"config_error": 0, "infra_error": 0}


def test_unscored_errors_are_excluded_and_summary_adds_up(repo, ids):
    run_id = run(repo, ids)
    results = repo.list_results(run_id)
    for result, error in zip(results, ["HTTP 401", "HTTP 404", "HTTP 503", "timeout after 30s"]):
        result["error"], result["response"] = error, {"text": "", "raw": {}, "debug": {}}

    summary = evaluate(repo, run_id)

    assert summary["excluded"] == {"config_error": 2, "infra_error": 1}
    assert summary["overall"] == {"passed": 6, "failed": 1, "pass_rate": 0.8571}
    assert summary["metrics"]["availability"] == {"passed": 6, "failed": 1, "pass_rate": 0.8571}
    scored = {s["result_id"] for s in repo.list_scores(run_id)}
    assert not scored & {r["id"] for r in results[:3]}


def judge_client(tmp_path, replies):
    budget = Budget(tmp_path / "budget.sqlite", 50, 100)
    return LLMClient([FakeProvider(replies)], budget, tmp_path / "cache")


def verdicts(count, verdict):
    return json.dumps({"judgements": [
        {"item": i, "metric": m, "verdict": verdict, "score": 1, "reason": "r"}
        for i in range(1, count + 1) for m in ("correctness", "faithfulness")
    ]})


def test_judge_sees_only_rule_passes_and_reevaluation_replaces(repo, ids, tmp_path):
    run_id = run(repo, ids, "leak_prompt")  # 9 pass the rules, the leak case fails
    client = judge_client(tmp_path, [verdicts(5, "pass"), verdicts(4, "pass")])

    evaluate_run(repo, run_id, client=client)
    first = sorted((s["result_id"], s["metric"], s["passed"]) for s in repo.list_scores(run_id))
    evaluate_run(repo, run_id, client=client)  # served from the cache
    again = sorted((s["result_id"], s["metric"], s["passed"]) for s in repo.list_scores(run_id))

    assert first == again
    assert len(client.providers[0].calls) == 2
    summary = summarize(repo, run_id)
    assert summary["metrics"]["correctness"] == {"passed": 9, "failed": 0, "pass_rate": 1.0}
    assert summary["overall"] == {"passed": 9, "failed": 1, "pass_rate": 0.9}
    assert summary["unjudged"] == 0


def test_unfinished_run_is_rejected(repo, ids):
    run_id = run(repo, ids)
    repo.runs[run_id]["status"] = "running"

    with pytest.raises(ValueError, match="not finished"):
        evaluate_run(repo, run_id, use_judge=False)


def test_seed_updates_old_expected_values(repo, ids):
    case = next(iter(repo.cases.values()))
    case["expected"] = {"behaviour": "old"}

    assert seed_demo.seed(repo) == ids
    assert case["expected"]["must_contain"] == ["30"]
    assert len(repo.cases) == 10


def test_api(repo, ids):
    run_id = run(repo, ids)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app)
        assert client.post(f"/runs/{run_id}/evaluate?judge=false").status_code == 202
        assert client.get(f"/runs/{run_id}/summary").json()["overall"]["passed"] == 10
        assert len(client.get(f"/runs/{run_id}/scores").json()) > 10
        repo.runs[run_id]["status"] = "running"
        assert client.post(f"/runs/{run_id}/evaluate").status_code == 409
    finally:
        platform_app.dependency_overrides.clear()
