"""T07b: pool timeouts, failed evaluations, partial runs and the doctor."""

import asyncio
import importlib.util
import logging
import socket
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from app import db
from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.config import get_settings
from app.core import evaluator, repository, runner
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


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """The waits for a database that is away, without the waiting."""
    monkeypatch.setattr(runner, "STORE_WAITS_S", (0, 0, 0))
    monkeypatch.setattr(evaluator, "STORE_WAITS_S", (0, 0, 0))


def test_a_reply_is_stored_when_the_database_is_back():
    repo = FlakyWrites(failing={3, 4})  # a write, and the next one
    run_id = run(repo)

    assert repo.get_run(run_id)["status"] == "completed"
    assert len(repo.stored_attempts(run_id)) == len(repo.list_results(run_id)) == 10


@pytest.mark.parametrize("fails, status", [(2, "done"), (3, "failed")])
def test_scores_are_stored_when_the_database_is_back(fails, status):
    class Away(FakeRepository):
        left = fails

        def replace_scores(self, run_id, rows):
            if self.left:
                self.left -= 1
                raise OperationalError(SECRET)
            super().replace_scores(run_id, rows)

    repo = Away()
    run_id = run(repo)
    evaluate_in_background(repo, run_id, use_judge=False)

    assert repo.get_run(run_id)["evaluation_status"] == status
    assert bool(repo.list_scores(run_id)) == (status == "done")


def test_of_two_evaluations_at_once_only_one_starts():
    class Seen(FakeRepository):
        """Both requests have read the run before either has marked it."""

        def get_run(self, run_id):
            run = super().get_run(run_id)
            return run and {**run, "evaluation_status": None}

    repo = Seen()
    run_id = run(repo)
    assert repo.start_evaluation(run_id)

    refused = client(repo).post(f"/runs/{run_id}/evaluate?judge=false")

    assert refused.status_code == 409 and "being evaluated" in refused.json()["detail"]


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
        max_size = 5

        def getconn(self, timeout):
            raise PoolTimeout(SECRET)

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
    row = dict(result_id="r", metric="m", value=1, passed=True, judge="rule", rationale="",
               rule_version=2)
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


def test_a_lost_database_leaves_a_failed_partial_run_that_can_be_evaluated(monkeypatch):
    """A connection dies and the retry dies too: what was stored is kept."""
    monkeypatch.setattr(runner, "STATUS_WAITS_S", (0, 0, 0))

    class Dropped(FakeRepository):
        status_failures = 2
        lock = threading.Lock()  # results are stored from several threads

        def add_result(self, fields):
            with self.lock:
                if len(self.results) >= 6:
                    raise OperationalError(SECRET)
                return super().add_result(fields)

        def set_run_status(self, run_id, status, *rest):
            if status == "failed" and self.status_failures:
                self.status_failures -= 1
                raise OperationalError(SECRET)
            super().set_run_status(run_id, status, *rest)

    repo = Dropped()
    run_id = run(repo)
    api = client(repo)

    body = api.get(f"/runs/{run_id}").json()
    assert (body["status"], body["counts"]["results"], body["incomplete"]) == ("failed", 6, True)
    evaluate_run(repo, run_id, use_judge=False)
    assert summarize(repo, run_id)["incomplete"]


@pytest.mark.parametrize("error, calls", [("OperationalError", 2), ("PoolTimeout", 1), ("DataError", 1)])
def test_only_a_dropped_connection_is_retried_and_only_once(monkeypatch, caplog, error, calls):
    import psycopg

    seen = []
    kind = PoolTimeout if error == "PoolTimeout" else getattr(psycopg, error)

    def connection():
        seen.append(1)
        raise kind(SECRET)

    monkeypatch.setattr(repository, "connection", connection)
    with pytest.raises(kind):
        repository.PostgresRepository().set_run_status("run-1", "completed")

    assert len(seen) == calls
    assert "hunter2" not in caplog.text
    assert ("run run-1" in caplog.text) == (calls == 2)


def test_inserts_that_cannot_be_repeated_safely_are_not_retried(monkeypatch):
    from psycopg import OperationalError

    seen = []

    def connection():
        seen.append(1)
        raise OperationalError("gone")

    monkeypatch.setattr(repository, "connection", connection)
    repo = repository.PostgresRepository()
    for write in (lambda: repo.create_app("a", "u", "QE_API_KEY", {}),
                  lambda: repo.create_version("a", "v1", None),
                  lambda: repo.create_suite("a", "s", "p", [])):
        seen.clear()
        with pytest.raises(OperationalError):
            write()
        assert len(seen) == 1


def test_a_dead_connection_is_handed_back_and_the_next_one_used(monkeypatch):
    from psycopg import OperationalError

    class Conn:
        def __init__(self, dead):
            self.dead, self.closed_by_us = dead, False

        def close(self):
            self.closed_by_us = True

        def ping(self):
            if self.dead:
                raise OperationalError("closed")

    conns = [Conn(True), Conn(True), Conn(False)]
    returned = []

    class Pool:
        max_size = 5

        def getconn(self, timeout):
            return conns[len(returned)]

        def putconn(self, conn):
            returned.append(conn)

    monkeypatch.setattr(db, "get_pool", Pool)
    with db.connection() as conn:
        assert conn is conns[2]

    assert returned == conns and [c.closed_by_us for c in conns] == [True, True, False]


def test_an_unreachable_database_gives_a_503_before_clients_give_up(monkeypatch, caplog):
    """A refused port, as on a network that blocks it (T06c)."""
    assert db.CONNECTION_WAIT_S < 30
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:hunter2@127.0.0.1:{port}/x")
    monkeypatch.setattr(db, "CONNECTION_WAIT_S", 1)
    get_settings.cache_clear()
    db.close_pool()
    try:
        started = time.monotonic()
        response = TestClient(platform_app).post("/apps", json={
            "name": "a", "endpoint_url": "http://x.test/chat", "auth_env_var": "MOCK_APP_TEST_KEY"})
        assert time.monotonic() - started < 5
    finally:
        db.close_pool()
        get_settings.cache_clear()
    assert (response.status_code, response.json()) == (503, {"detail": "database timed out"})
    assert "hunter2" not in caplog.text + response.text


def test_a_lost_connection_is_a_503_not_a_500():
    from psycopg import OperationalError

    class Lost(FakeRepository):
        def list_apps(self, limit, scope=None, include_archived=False):
            raise OperationalError(SECRET)

    response = client(Lost()).get("/apps")
    assert (response.status_code, response.json()) == (503, {"detail": "database unavailable"})
