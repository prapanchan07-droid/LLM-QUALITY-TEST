"""Background jobs whose server has stopped (T14), with the fake repository.
A real killed process is in test_postgres_repository.py."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.adapters.base import AdapterResponse
from app.api.routes import get_repository
from app.core import jobs
from app.core.evaluator import evaluate_run
from app.core.jobs import MISSED_CHECKS, Watcher, working_on
from app.core.runner import create_run, run_suite
from app.generator.build import Options, create_suite_shell, fill_suite
from app.generator.learn import learn
from app.main import app as platform_app
from drafting import Drafter, llm
from fake_repo import FakeRepository

SEED = "## Facts\n### en\nQ: How long do refunds take?\nA: Refunds take 5 days.\nKey: 5\n"


class Echo:
    async def send(self, case_input):
        return AdapterResponse(text="hello", latency_ms=1)

    async def aclose(self):
        pass


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def ids(repo):
    app = repo.create_app("shop", "http://app.test/chat", "MOCK_APP_TEST_KEY", {})
    cases = [{"category": "c", "input": {"message": f"q{n}"}, "expected": {}} for n in range(3)]
    return SimpleNamespace(app=app, version=repo.create_version(app, "v1", None),
                           suite=repo.create_suite(app, "suite", "base", cases))


def start_run(repo, ids):
    return create_run(repo, ids.version, ids.suite), "/runs/{}", "status", "error"


def start_evaluation(repo, ids):
    run_id = create_run(repo, ids.version, ids.suite)
    repo.set_run_status(run_id, "completed")
    repo.set_evaluation(run_id, "running")
    return run_id, "/runs/{}/summary", "evaluation_status", "evaluation_error"


def start_generation(repo, ids):
    suite_id = create_suite_shell(repo, ids.app, None, Options(seed_text=SEED))
    return suite_id, "/suites/{}/generation", "status", "error"


def start_profile(repo, ids):
    assert repo.start_draft(ids.app)
    return ids.app, "/apps/{}/profile", "status", "error"


@pytest.mark.parametrize("start", [start_run, start_evaluation, start_generation, start_profile])
def test_an_interrupted_job_ends_as_failed_with_a_reason(repo, ids, start):
    """Each `start` leaves the database as a server does that stops right after
    its reply to the POST."""
    target, path, status, error = start(repo, ids)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        def read():
            shown = TestClient(platform_app).get(path.format(target)).json()
            return shown.get("draft", shown)

        watcher = Watcher(repo)
        for _ in range(MISSED_CHECKS):
            watcher.check()
        assert read()[status] in ("pending", "running")

        watcher.check()

        assert read()[status] == "failed"
        assert read()[error].startswith("interrupted: the server stopped")
        assert repo.jobs == {}
    finally:
        platform_app.dependency_overrides.clear()


def test_a_job_of_a_live_server_is_never_failed(repo, ids):
    run_id = create_run(repo, ids.version, ids.suite)
    watcher = Watcher(repo)
    for n in range(20 * MISSED_CHECKS):
        if n % MISSED_CHECKS == 0:  # slow, but alive
            repo.renew_job("run", run_id)
        watcher.check()
    assert repo.get_run(run_id)["status"] == "pending"


def test_a_renewal_after_the_last_look_wins(repo, ids, monkeypatch):
    run_id = create_run(repo, ids.version, ids.suite)
    watcher = Watcher(repo)
    for _ in range(MISSED_CHECKS):
        watcher.check()
    looked = repo.list_jobs()
    repo.renew_job("run", run_id)
    monkeypatch.setattr(repo, "list_jobs", lambda: looked)

    watcher.check()

    assert repo.get_run(run_id)["status"] == "pending"
    assert ("run", run_id) in repo.jobs


def broken():
    raise ConnectionError("host=secret.example")


def test_checks_without_an_answer_do_not_count(repo, ids, monkeypatch):
    run_id = create_run(repo, ids.version, ids.suite)
    watcher = Watcher(repo)
    watcher.check()
    with monkeypatch.context() as patch:
        patch.setattr(repo, "list_jobs", broken)
        for _ in range(10 * MISSED_CHECKS):
            with pytest.raises(ConnectionError):
                watcher.check()
    watcher.check()  # the live server has not had time to renew yet
    assert repo.get_run(run_id)["status"] == "pending"


def test_the_watcher_waits_longer_while_the_database_is_away(repo, monkeypatch, caplog):
    watcher, waits = Watcher(repo), []

    def wait(seconds):
        waits.append(seconds)
        return len(waits) == 9

    monkeypatch.setattr(watcher, "_stop", SimpleNamespace(wait=wait))
    monkeypatch.setattr(repo, "list_jobs", broken)
    watcher._loop()

    assert waits[:3] == [20, 40, 80] and max(waits) == jobs.MAX_WAIT_S
    assert "ConnectionError" in caplog.text and "secret" not in caplog.text


def wait_until(condition, seconds=5):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def test_work_renews_its_row_until_it_ends(repo, ids, monkeypatch, caplog):
    monkeypatch.setattr(jobs, "BEAT_S", 0.01)
    run_id = create_run(repo, ids.version, ids.suite)
    renew, failures = repo.renew_job, [1]

    def flaky(*key):
        if failures:
            failures.pop()
            broken()
        renew(*key)

    monkeypatch.setattr(repo, "renew_job", flaky)
    beat = lambda: repo.jobs["run", run_id]
    with working_on(repo, "run", run_id):
        first = beat()
        wait_until(lambda: beat() != first)  # also after one renewal failed
    assert "ConnectionError" in caplog.text and "secret" not in caplog.text

    time.sleep(0.05)  # one renewal may have been under way
    last = beat()
    time.sleep(0.1)
    assert beat() == last


def test_a_kind_of_a_newer_server_is_left_alone(repo, ids, caplog):
    """Several servers share the database, and one of them may be updated first."""
    repo.jobs["something new", ids.app] = repo._clock()
    watcher = Watcher(repo)
    for _ in range(MISSED_CHECKS + 2):
        watcher.check()
    assert list(repo.jobs) == [("something new", ids.app)]


@pytest.mark.parametrize("kind", ["run", "evaluation", "generation", "profile"])
def test_every_kind_of_work_shows_that_it_is_alive(repo, ids, monkeypatch, tmp_path, kind):
    monkeypatch.setattr(jobs, "BEAT_S", 0.01)
    renewed = []

    def slow_step():
        key = next(key for key in repo.jobs if key[0] == kind)
        first = repo.jobs[key]
        wait_until(lambda: repo.jobs[key] != first)
        renewed.append(key)

    class Slow(Echo):
        async def send(self, case_input):
            if not renewed:
                await asyncio.to_thread(slow_step)
            return await super().send(case_input)

    if kind == "generation":
        options = Options(seed_text=SEED, use_llm=False)
        suite_id = create_suite_shell(repo, ids.app, None, options)
        asyncio.run(fill_suite(repo, suite_id, options, adapter_factory=lambda app: Slow()))
    elif kind == "profile":
        assert repo.start_draft(ids.app)
        asyncio.run(learn(repo, repo.get_app(ids.app), None, 5, 4, client=llm(tmp_path, Drafter()),
                          adapter_factory=lambda app: Slow()))
    else:
        run_id = asyncio.run(run_suite(ids.version, ids.suite, repo=repo, adapter_factory=lambda
                                       app: Slow() if kind == "run" else Echo()))
        if kind == "evaluation":
            replace = repo.replace_scores
            monkeypatch.setattr(repo, "replace_scores", lambda *a: slow_step() or replace(*a))
            evaluate_run(repo, run_id, use_judge=False)
    assert renewed and repo.jobs == {}


def test_finished_work_leaves_no_row(repo, ids):
    run_id = asyncio.run(run_suite(ids.version, ids.suite, repo=repo,
                                   adapter_factory=lambda app: Echo()))
    evaluate_run(repo, run_id, use_judge=False)

    run = repo.get_run(run_id)
    assert (run["status"], run["error"], run["evaluation_status"]) == ("completed", None, "done")
    assert repo.jobs == {}


def test_a_failed_run_says_why(repo, ids):
    def broken(app):
        raise ValueError("cannot build the adapter")

    run_id = asyncio.run(run_suite(ids.version, ids.suite, repo=repo, adapter_factory=broken))

    run = repo.get_run(run_id)
    assert (run["status"], run["error"]) == (
        "failed", "stopped: the platform ran into an error (ValueError during the run). Stored replies "
                  "are kept, and the run can be continued")
    assert repo.jobs == {}
