"""T07b: pool timeouts, failed evaluations, partial runs and the doctor."""

import asyncio
import importlib.util
import logging
from contextlib import contextmanager, nullcontext
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

from app import db
from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.core import repository
from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_in_background, evaluate_run, summarize
from app.core.runner import run_suite
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository

KEY = "unit-test-mock-key-0987654321"
SECRET = "postgresql://user:hunter2@db.invalid/postgres"
SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_demo, doctor = load("seed_demo"), load("doctor")


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", KEY)


class FlakyWrites(FakeRepository):
    """add_result raises PoolTimeout on the chosen call numbers."""

    def __init__(self, failing=()):
        super().__init__()
        self.failing, self.calls = set(failing), 0

    def add_result(self, fields):
        self.calls += 1
        if self.calls in self.failing:
            raise PoolTimeout("no connection")
        return super().add_result(fields)


def run(repo):
    ids = seed_demo.seed(repo)
    mock = create_app()
    return asyncio.run(run_suite(
        ids["app_version_id"], ids["suite_id"], repo=repo,
        adapter_factory=lambda app: HttpChatAdapter(
            app["endpoint_url"], app["auth_env_var"],
            transport=httpx.ASGITransport(app=mock),
        ),
    ))


def client(repo):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    return TestClient(platform_app)


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    platform_app.dependency_overrides.clear()


def test_a_result_write_is_retried_once_after_a_pool_timeout():
    repo = FlakyWrites(failing={3})
    run_id = run(repo)

    assert repo.get_run(run_id)["status"] == "completed"
    assert len(repo.list_results(run_id)) == 10


def test_a_failed_run_keeps_partial_results_and_says_so(caplog):
    # One worker's write and its retry both time out, whichever calls those are.
    class AlwaysFailsOneCase(FakeRepository):
        def add_result(self, fields):
            bad = self.list_cases(self.runs[fields["run_id"]]["suite_id"])[0]["id"]
            if fields["test_case_id"] == bad:
                raise PoolTimeout("no connection")
            return super().add_result(fields)

    repo = AlwaysFailsOneCase()
    run_id = run(repo)
    api = client(repo)

    body = api.get(f"/runs/{run_id}").json()
    assert (body["status"], body["counts"]["results"], body["expected_results"],
            body["incomplete"]) == ("failed", 9, 10, True)
    assert f"run {run_id} failed: PoolTimeout" in caplog.text

    assert api.post(f"/runs/{run_id}/evaluate?judge=false").status_code == 202
    summary = api.get(f"/runs/{run_id}/summary").json()
    assert summary["evaluated"] and summary["incomplete"]
    assert summary["evaluation_status"] == "done"

    warnings = compare_runs(repo, run_id, run_id)["warnings"]
    assert any("baseline run is incomplete" in w for w in warnings)
    assert any("candidate run is incomplete" in w for w in warnings)


def test_a_complete_run_is_not_incomplete():
    repo = FakeRepository()
    run_id = run(repo)
    evaluate_run(repo, run_id, use_judge=False)

    assert not client(repo).get(f"/runs/{run_id}").json()["incomplete"]
    assert not summarize(repo, run_id)["incomplete"]


def test_a_failed_evaluation_is_recorded_without_the_message(caplog):
    class Broken(FakeRepository):
        def replace_scores(self, run_id, rows):
            raise RuntimeError(SECRET)

    repo = Broken()
    run_id = run(repo)
    with caplog.at_level(logging.DEBUG):
        evaluate_in_background(repo, run_id, use_judge=False)

    summary = client(repo).get(f"/runs/{run_id}/summary").json()
    assert summary["evaluation_status"] == "failed"
    assert summary["evaluation_error"] == "RuntimeError during evaluation"
    assert f"evaluation of run {run_id} failed: RuntimeError" in caplog.text
    assert "hunter2" not in caplog.text


def test_a_pool_timeout_is_logged_with_numbers_only(monkeypatch, caplog):
    class Pool:
        @contextmanager
        def connection(self):
            raise PoolTimeout(SECRET)
            yield

        def get_stats(self):
            return {"pool_size": 5, "requests_waiting": 3}

    monkeypatch.setattr(db, "get_pool", Pool)
    with pytest.raises(PoolTimeout), db.connection():
        pass

    assert "pool_size=5" in caplog.text and "requests_waiting=3" in caplog.text
    assert "hunter2" not in caplog.text


def test_multi_statement_writes_run_in_a_transaction(monkeypatch):
    """Connections are autocommit, so these must ask for one."""
    events = []

    class Conn:
        @contextmanager
        def transaction(self):
            events.append("begin")
            yield
            events.append("commit")

        def execute(self, sql, params=()):
            events.append(sql.split()[0])

    monkeypatch.setattr(repository, "connection", lambda: nullcontext(Conn()))
    row = dict(result_id="r", metric="m", value=1, passed=True, judge="rule", rationale="")
    repository.PostgresRepository().replace_scores("run", [row])

    assert events == ["begin", "select", "delete", "insert", "commit"]


def test_doctor_names_empty_variables_and_never_prints_values():
    values = {"DATABASE_URL": SECRET}

    checks = doctor.check_variables(values.get)

    assert ("OK", "DATABASE_URL is set") in checks
    assert ("FAIL", doctor.MOCK_RULE) in checks
    assert ("WARN", "GEMINI_API_KEY is empty") in checks
    assert ("WARN", doctor.ADMIN_RULE) in checks
    assert "hunter2" not in str(checks)


def test_doctor_mock_check():
    def refused(url, timeout):
        raise httpx.ConnectError("refused")

    assert doctor.check_mock("http://x", lambda u, timeout: httpx.Response(200))[0] == "OK"
    assert doctor.check_mock("http://x", lambda u, timeout: httpx.Response(500))[0] == "FAIL"
    assert doctor.check_mock("http://x", refused)[0] == "FAIL"
