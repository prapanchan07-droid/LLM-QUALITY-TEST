"""The daily message limit and the pace, for runs (T17). For suites see test_generator.py,
for the count itself test_postgres_repository.py."""

import asyncio
import json
import logging
import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError
from psycopg_pool import PoolTimeout

from app.adapters.base import NotSent
from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.core import allowance
from app.core.allowance import Allowance, default_limit, estimate, limits
from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_run, summarize
from app.core.repository import NotCounted
from app.core.runner import continue_run, create_run, execute_run
from app.gate.gate import evaluate, make_policy
from app.main import app as platform_app
from fake_repo import FakeRepository

REMOTE, LOCAL = "https://bot.example/chat", "http://127.0.0.1:8001/chat"


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("BOT_TEST_KEY", "unit-test-key-1234567890")


@pytest.fixture
def repo():
    return FakeRepository()


class Bot:
    """An app that counts what it gets. `statuses` are its first answers."""

    def __init__(self, *statuses):
        self.statuses, self.got = list(statuses), []

    def __call__(self, request):
        self.got.append(request)
        status = self.statuses.pop(0) if self.statuses else 200
        return httpx.Response(status, json={"reply": "Hello there"})

    def factory(self, app):
        async def no_wait(_):
            return None

        return HttpChatAdapter(app["endpoint_url"], app["auth_env_var"], sleep=no_wait,
                               transport=httpx.MockTransport(self), max_concurrency=1)


def an_app(repo, url=REMOTE, limit=None, **settings):
    return repo.create_app("bot", url, "BOT_TEST_KEY", {"http": settings}, limit)


def a_run(repo, app_id, bot, cases=10, repeats=1):
    label = f"v{len(repo.versions)}"
    version = repo.create_version(app_id, label, None)
    suite = repo.find_suite(app_id, "s")
    suite_id = suite["id"] if suite else repo.create_suite(app_id, "s", "base", [
        {"category": "c", "input": {"message": f"q{i}", "language": "en"}, "expected": {"language": "en"}}
        for i in range(cases)])
    run_id = create_run(repo, version, suite_id, repeats=repeats)
    asyncio.run(execute_run(repo, run_id, bot.factory))
    return repo.get_run(run_id), repo.list_results(run_id)


# --- which limit

@pytest.mark.parametrize("url, limit", [
    ("http://localhost:8001/chat", None), ("http://127.0.0.1/chat", None), ("http://127.8.8.8/", None),
    ("http://[::1]:9/chat", None), ("http://shop.localhost/chat", None), ("HTTP://LOCALHOST/chat", None),
    ("https://bot.example/chat", 100), ("http://10.0.0.5/chat", 100), ("http://0.0.0.0/chat", 100),
    ("https://localhost.example.com/chat", 100), ("https://bot.example/?u=localhost", 100),
    ("https://localhost@bot.example/chat", 100),
])
def test_only_apps_on_this_machine_have_no_limit(url, limit):
    assert default_limit({"endpoint_url": url}) == limit


def test_a_limit_that_is_set_counts_everywhere(repo):
    local = repo.get_app(an_app(repo, LOCAL, 3))
    repo.add_messages(local["id"], 5)
    assert limits(repo, local) == {"daily_limit": 3, "sent_today": 5, "left_today": 0}
    assert limits(repo, repo.get_app(an_app(repo, REMOTE, 0)))["daily_limit"] == 0


# --- runs

@pytest.mark.parametrize("url", [REMOTE, LOCAL])
def test_a_run_ends_at_the_limit_and_unsent_questions_are_no_failures(repo, url):
    bot, app_id = Bot(), an_app(repo, url, limit=7)

    run, results = a_run(repo, app_id, bot)

    assert len(bot.got) == len(results) == 7 and all(r["error"] is None for r in results)
    assert run["status"] == "failed"
    assert run["error"].startswith("daily message limit reached: 7 of 7 messages to this app were sent today")
    summary = evaluated(repo, run["id"])
    assert summary["incomplete"] and summary["overall"]["pass_rate"] == 1
    assert summary["excluded"] == {"config_error": 0, "infra_error": 0}

    again, results = a_run(repo, app_id, bot)
    assert (again["status"], results, len(bot.got)) == ("failed", [], 7)
    assert evaluated(repo, again["id"])["incomplete"]

    repo.today += 1
    _, results = a_run(repo, app_id, bot)
    assert len(results) == 7 and repo.messages_today(app_id) == 7


def evaluated(repo, run_id):
    evaluate_run(repo, run_id, use_judge=False)
    return summarize(repo, run_id)


def test_new_apps_start_at_a_hundred(repo):
    bot = Bot()
    _, results = a_run(repo, an_app(repo), bot, cases=60, repeats=2)
    assert len(bot.got) == len(results) == 100


def test_retries_and_warm_ups_count(repo):
    bot, app_id = Bot(429, 200, 500, 200), an_app(repo, limit=50)
    run, results = a_run(repo, app_id, bot, cases=3)
    # 429, warm-up, 500 and its retry, then the other two questions.
    assert run["status"] == "completed" and len(results) == 3
    assert len(bot.got) == repo.messages_today(app_id) == 6


def test_a_question_whose_retry_is_not_allowed_has_no_result(repo):
    bot = Bot(200, 500, 500, 500)
    run, results = a_run(repo, an_app(repo, limit=3), bot, cases=2)
    assert (len(bot.got), len(results), run["status"]) == (3, 1, "failed")
    assert results[0]["error"] is None


def test_a_limit_lowered_during_a_run_stops_it(repo):
    app_id = an_app(repo, limit=50)

    class Lowering(Bot):
        def __call__(self, request):
            if len(self.got) == 3:
                repo.update_app(app_id, {"daily_limit": 2})
            return super().__call__(request)

    bot = Lowering()
    run, results = a_run(repo, app_id, bot)
    assert len(bot.got) == len(results) == 4 and "4 of 2 messages" in run["error"]


def test_apps_on_this_machine_are_only_counted_once_at_the_end(repo, monkeypatch):
    monkeypatch.setattr(repo, "claim_messages", lambda *a: pytest.fail("asked before a message"))
    calls = []
    add = repo.add_messages
    monkeypatch.setattr(repo, "add_messages", lambda *a: (calls.append(a), add(*a)))
    app_id = an_app(repo, LOCAL)
    run, results = a_run(repo, app_id, Bot(503), cases=150)
    assert run["status"] == "completed" and len(results) == 150
    assert calls == [(app_id, 152)] and repo.messages_today(app_id) == 152


def test_a_local_run_survives_a_failed_count(repo, monkeypatch, caplog):
    def broken(*args):
        raise RuntimeError("postgresql://user:secret@db/x")

    monkeypatch.setattr(repo, "add_messages", broken)
    with caplog.at_level(logging.WARNING):
        run, results = a_run(repo, an_app(repo, LOCAL), Bot())
    assert run["status"] == "completed" and len(results) == 10
    assert "10 messages not counted: RuntimeError" in caplog.text and "secret" not in caplog.text


# --- what cannot be counted is not sent

def test_a_deleted_app_gets_nothing(repo):
    app = dict(repo.get_app(an_app(repo)))
    del repo.apps[app["id"]]
    with pytest.raises(NotSent, match="deleted"):
        asyncio.run(Allowance(repo, app).take())


# --- several waiting at once, and the pace

def test_those_who_wait_together_ask_the_database_together(repo, monkeypatch):
    app = repo.get_app(an_app(repo, limit=7))
    wanted, claim, all_ask = [], repo.claim_messages, threading.Event()

    def slow(*args):
        wanted.append(args[1])
        assert all_ask.wait(10)  # otherwise the first can be done before the second asks
        return claim(*args)

    monkeypatch.setattr(repo, "claim_messages", slow)

    async def ten():
        own = Allowance(repo, app)
        asking = [asyncio.create_task(own.take()) for _ in range(10)]
        await asyncio.sleep(0)  # now each of them has asked
        all_ask.set()
        return await asyncio.gather(*asking, return_exceptions=True)

    outcomes = asyncio.run(ten())
    assert wanted == [1, 9] and repo.messages_today(app["id"]) == 7  # the first did not wait
    assert [type(o) for o in outcomes] == [type(None)] * 7 + [NotSent] * 3


def test_requests_per_minute_are_spread_over_all_jobs(repo):
    """Two jobs at once, 5 a minute: never more than 5 in any 60 seconds."""
    app = repo.get_app(an_app(repo, requests_per_minute=5))
    sent = []

    async def sleep(seconds):
        sent.append(repo.now + seconds)

    async def job(messages):
        own = Allowance(repo, app, sleep=sleep, clock=lambda: repo.now)
        for _ in range(messages):
            before = len(sent)
            await own.take()
            if len(sent) == before:  # no wait
                sent.append(repo.now)

    async def both():
        await asyncio.gather(job(6), job(6))

    asyncio.run(both())
    sent.sort()
    gaps = [b - a for a, b in zip(sent, sent[1:])]
    assert len(sent) == 12 and min(gaps) == pytest.approx(allowance.PACE_SECONDS / 5)
    assert all(b - a > 60 for a, b in zip(sent, sent[5:]))


def test_requests_that_wait_together_are_spread_too(repo):
    app = repo.get_app(an_app(repo, LOCAL, requests_per_minute=5))
    waits = []

    async def sleep(seconds):
        waits.append(round(seconds, 1))

    async def four():
        own = Allowance(repo, app, sleep=sleep, clock=lambda: 0.0)
        await asyncio.gather(*(own.take() for _ in range(4)))

    asyncio.run(four())
    assert waits == [12.4, 24.8, 37.2]  # the first may go at once
    assert repo.messages_today(app["id"]) == 4 and limits(repo, app)["daily_limit"] is None


# --- the estimate

def test_the_estimate(repo):
    app = repo.get_app(an_app(repo, limit=50, requests_per_minute=5))
    repo.add_messages(app["id"], 20)
    assert estimate(repo, app, 30) == {
        "messages": 30, "daily_limit": 50, "sent_today": 20, "left_today": 30, "fits_today": True,
        "minutes_at_least": 6.0}
    assert estimate(repo, app, 31)["fits_today"] is False and estimate(repo, app, 0)["minutes_at_least"] == 0
    free = estimate(repo, repo.get_app(an_app(repo, LOCAL)), 5000)
    assert (free["fits_today"], free["left_today"], free["minutes_at_least"]) == (True, None, None)


@pytest.fixture
def api(repo):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    yield TestClient(platform_app)
    platform_app.dependency_overrides.clear()


def test_the_estimate_endpoint_sends_nothing(repo, api):
    app_id = an_app(repo)
    case = lambda i, excluded: {"category": "c", "input": {"message": f"q{i}"}, "expected": {},
                                "excluded": excluded}
    suite_id = repo.create_suite(app_id, "s", "base", [])
    repo.add_cases(suite_id, [case(i, excluded=i > 24) for i in range(30)])

    assert api.get(f"/estimate?app_id={app_id}").json()["messages"] == 240
    assert api.get(f"/estimate?app_id={app_id}&size=20").json()["fits_today"] is True
    assert api.get(f"/estimate?suite_id={suite_id}").json()["messages"] == 75  # 3 repeats if left out
    assert api.get(f"/estimate?suite_id={suite_id}&repeats=1").json()["messages"] == 25
    three = api.get(f"/estimate?suite_id={suite_id}&repeats=5").json()
    assert (three["messages"], three["left_today"], three["fits_today"]) == (125, 100, False)
    assert repo.messages_today(app_id) == 0 and not repo.runs and "bot.example" not in json.dumps(three)


@pytest.mark.parametrize("query, status", [
    ("", 422), ("app_id={a}&suite_id={s}", 422), ("app_id={a}&size=19", 422), ("app_id={a}&size=1001", 422),
    ("suite_id={s}&repeats=0", 422), ("app_id={s}", 404), ("suite_id={a}", 404)])
def test_wrong_estimates(repo, api, query, status):
    app_id = an_app(repo)
    suite_id = repo.create_suite(app_id, "s", "base", [])
    assert api.get("/estimate?" + query.format(a=app_id, s=suite_id)).status_code == status


# --- a run that ended early, further on

def test_the_gate_says_why_a_run_is_incomplete(repo):
    app_id = an_app(repo, limit=17)
    baseline, _ = a_run(repo, app_id, Bot())
    candidate, results = a_run(repo, app_id, Bot())
    assert baseline["status"] == "completed" and len(results) == 7
    for run in (baseline, candidate):
        evaluated(repo, run["id"])
    report = compare_runs(repo, baseline["id"], candidate["id"])
    assert "error" not in report["runs"]["baseline"]
    outcome = evaluate(report, make_policy({}))
    reason = next(r for r in outcome["reasons"] if r["code"] == "incomplete_run")
    assert outcome["verdict"] == "block"
    assert "candidate run is incomplete: daily message limit reached: 17 of 17" in reason["message"]


# --- a database that is away for a short time (T92)

def _away(repo, monkeypatch, failures, error):
    claim, calls = repo.claim_messages, []

    def flaky(*args):
        calls.append(1)
        if len(calls) <= failures:
            raise error
        return claim(*args)

    monkeypatch.setattr(repo, "claim_messages", flaky)
    monkeypatch.setattr(allowance, "COUNT_WAITS_S", (0, 0, 0, 0, 0))
    return calls


@pytest.mark.parametrize("error", [PoolTimeout("no connection"), NotCounted("not sent")])
def test_a_short_outage_does_not_stop_a_run_and_nothing_is_counted_twice(repo, monkeypatch, error):
    _away(repo, monkeypatch, 4, error)
    bot, app = Bot(), an_app(repo)
    run, _ = a_run(repo, app, bot)
    assert run["status"] == "completed" and len(bot.got) == 10
    assert repo.messages_today(app) == 10


def test_a_long_outage_stops_the_run_which_can_be_continued(repo, monkeypatch):
    calls = _away(repo, monkeypatch, 5, PoolTimeout("postgresql://user:secret@db/x"))
    bot = Bot()
    run, _ = a_run(repo, an_app(repo), bot)
    assert (run["status"], len(calls), len(bot.got)) == ("failed", 5, 0)
    assert "could not count the messages (PoolTimeout)" in run["error"] and "continued" in run["error"]
    assert "secret" not in run["error"]

    assert continue_run(repo, run) == 10


def test_a_count_that_may_have_reached_the_database_is_not_tried_again(repo, monkeypatch):
    calls = _away(repo, monkeypatch, 5, OperationalError("the reply was lost"))
    bot = Bot()
    run, _ = a_run(repo, an_app(repo), bot)
    assert (run["status"], len(calls), len(bot.got)) == ("failed", 1, 0)
