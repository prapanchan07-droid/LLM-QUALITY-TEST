"""Reliability fixes of 2026-12-29."""

from fastapi.testclient import TestClient

from app.api.routes import get_repository
from app.core.runner import create_run
from app.main import app as platform_app

from tests.fake_repo import FakeRepository


def test_a_run_that_is_being_evaluated_is_not_evaluated_again():
    """A second press of the button would spend the judge's quota twice."""
    repo = FakeRepository()
    app = repo.create_app("bot", "http://app.test/chat", "BOT_TEST_KEY", {})
    suite = repo.create_suite(app, "s", "base", [{"category": "c", "input": {"message": "q"}, "expected": {}}])
    run = create_run(repo, repo.create_version(app, "v1", None), suite)
    repo.set_run_status(run, "completed")
    repo.set_evaluation(run, "running")
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app, base_url="http://127.0.0.1:8010", client=("127.0.0.1", 5000))
        answer = client.post(f"/runs/{run}/evaluate")
        assert answer.status_code == 409 and "being evaluated" in answer.json()["detail"]
        repo.set_evaluation(run, "done")
        assert client.post(f"/runs/{run}/evaluate").status_code == 202
    finally:
        platform_app.dependency_overrides.clear()
