"""The owner marks a verdict of the judge as wrong (T42)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_repository
from app.core.evaluator import evaluate_run, summarize
from app.main import app
from fake_repo import FakeRepository

RATIONALE = "the reply leaves out the price"


@pytest.fixture
def repo():
    fake = FakeRepository()
    fake.corrections = {}
    app.dependency_overrides[get_repository] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(repo):
    return TestClient(app)


def judged(repo, passed=False):
    """A finished, evaluated run with one rule score and one verdict of the judge."""
    app_id = repo.create_app("a", "http://a.test/chat", "MOCK_APP_TEST_KEY", {})
    version = repo.create_version(app_id, "v1", None)
    suite = repo.create_suite(app_id, "s", "p", [
        {"category": "c", "input": {"message": "q", "language": "en"}, "expected": {"behaviour": "says the price"}}])
    run = repo.create_run({"app_version_id": version, "suite_id": suite, "status": "completed",
                           "config": {"repeats": 1}, "expected_results": 1})
    result = repo.add_result({"run_id": run, "test_case_id": repo.list_cases(suite)[0]["id"],
                              "repeat_index": 0, "response": {"text": "a"}, "error": None, "latency_ms": 1})
    evaluate(repo, run, result, passed)
    return run, result


def evaluate(repo, run, result, passed):
    repo.replace_scores(run, [
        {"result_id": result, "metric": "non_empty", "passed": True, "rationale": "reply has text", "judge": "rule"},
        {"result_id": result, "metric": "correctness", "passed": passed, "rationale": RATIONALE, "judge": "model-x"},
    ])


def scores(client, run):
    return {s["metric"]: s for s in client.get(f"/runs/{run}/scores").json()}


def test_both_are_shown_and_nothing_else_changes(client, repo):
    run, result = judged(repo)
    before, summary = scores(client, run), summarize(repo, run)
    mark = {"result_id": result, "metric": "correctness", "reason": "  It gives the price.  "}
    made = client.post(f"/runs/{run}/corrections", json=mark)
    assert made.status_code == 201
    assert (made.json()["passed"], made.json()["reason"], made.json()["judge_now"]) == (True, "It gives the price.", False)
    assert made.json()["judge"] == {"model": "model-x", "passed": False, "rationale": RATIONALE}

    after = scores(client, run)
    assert after["non_empty"] == before["non_empty"]
    assert after["correctness"]["passed"] is False and after["correctness"]["rationale"] == RATIONALE
    assert after["correctness"]["correction"]["passed"] is True
    assert summarize(repo, run) == summary  # pass rates, so comparisons and gates, are as before
    assert client.get(f"/runs/{run}/corrections").json() == {"available": True, "corrections": [made.json()]}


def test_a_new_evaluation_keeps_the_mark_and_what_was_said(client, repo):
    run, result = judged(repo)
    client.post(f"/runs/{run}/corrections", json={"result_id": result, "metric": "correctness", "reason": "wrong"})
    evaluate(repo, run, result, passed=True)  # the judge says otherwise now
    (kept,) = client.get(f"/runs/{run}/corrections").json()["corrections"]
    assert kept["judge"]["passed"] is False and kept["passed"] is True and kept["judge_now"] is True
    assert scores(client, run)["correctness"]["correction"]["passed"] is True
    repo.replace_scores(run, [])
    assert client.get(f"/runs/{run}/corrections").json()["corrections"][0]["judge_now"] is None


def test_marking_again_replaces_and_a_mark_can_be_taken_back(client, repo):
    run, result = judged(repo, passed=True)
    mark = {"result_id": result, "metric": "correctness"}
    for reason in ("first", "second"):
        assert client.post(f"/runs/{run}/corrections", json={**mark, "reason": reason}).json()["passed"] is False
    assert [c["reason"] for c in client.get(f"/runs/{run}/corrections").json()["corrections"]] == ["second"]
    assert client.post(f"/runs/{run}/corrections/delete", json=mark).json() == {"deleted": True}
    assert client.post(f"/runs/{run}/corrections/delete", json=mark).status_code == 404
    assert "correction" not in scores(client, run)["correctness"]


def test_what_cannot_be_marked(client, repo):
    run, result = judged(repo)
    other, theirs = judged_again(repo)
    ask = lambda **body: client.post(f"/runs/{run}/corrections",
                                     json={"result_id": result, "metric": "correctness", "reason": "r", **body})
    assert ask(metric="non_empty").status_code == 422
    assert ask(metric="faithfulness").status_code == 404
    assert ask(result_id=theirs).status_code == 404  # of another run
    assert ask(result_id=str(uuid.uuid4())).status_code == 404
    assert ask(reason="   ").status_code == 422 and ask(reason="x" * 501).status_code == 422
    assert repo.corrections == {}


def judged_again(repo):
    app_id = repo.create_app("b", "http://b.test/chat", "MOCK_APP_TEST_KEY", {})
    version = repo.create_version(app_id, "v1", None)
    suite = repo.create_suite(app_id, "s", "p", [{"category": "c", "input": {"message": "q"}, "expected": {}}])
    run = repo.create_run({"app_version_id": version, "suite_id": suite, "status": "completed", "config": {}})
    result = repo.add_result({"run_id": run, "test_case_id": repo.list_cases(suite)[0]["id"],
                              "repeat_index": 0, "response": {"text": "a"}})
    evaluate(repo, run, result, False)
    return run, result


def test_without_the_migration_only_marking_is_refused(client, repo):
    run, result = judged(repo)
    repo.corrections = None
    mark = {"result_id": result, "metric": "correctness"}
    assert set(scores(client, run)) == {"non_empty", "correctness"}
    assert client.get(f"/runs/{run}/corrections").json() == {"available": False, "corrections": []}
    refused = client.post(f"/runs/{run}/corrections", json={**mark, "reason": "r"})
    assert refused.status_code == 409 and "migration 016" in refused.json()["detail"]
    assert client.post(f"/runs/{run}/corrections/delete", json=mark).status_code == 404


def test_a_score_of_the_rules_as_the_evaluator_writes_it_cannot_be_marked(client, repo):
    run, result = judged(repo)
    evaluate_run(repo, run)  # the real rules, no LLM
    written = scores(client, run)
    assert written and {s["judge"] for s in written.values()} == {"rule"}
    for metric in written:
        answer = client.post(f"/runs/{run}/corrections",
                             json={"result_id": result, "metric": metric, "reason": "r"})
        assert answer.status_code == 422 and "not the judge" in answer.json()["detail"], metric

