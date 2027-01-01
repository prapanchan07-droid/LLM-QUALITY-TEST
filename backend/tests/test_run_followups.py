"""T91: timeouts on every question can be retried, a run that a restart left
"failed" with all replies saved is finished, HTTP 500 stays the chatbot's own
error, and people's names are hidden in a chatbot's error message."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.error_text import error_detail, rate_limited
from app.core.jobs import MISSED_CHECKS, Watcher
from app.core.runner import continue_run, create_run, execute_run
from app.main import app as platform_app
from app.api.routes import get_adapter_factory, get_repository
from fake_repo import FakeRepository
from test_run_stops import no_wait


def setup(handler, questions=3):
    repo = FakeRepository()
    app = repo.create_app("bot", "http://bot.test/chat", "T91_TEST_KEY", None, 10_000)
    suite = repo.create_suite(app, "s", "base", [
        {"category": "c", "input": {"message": f"question {i}", "language": "en"},
         "expected": {"non_empty": True}} for i in range(questions)])
    version = repo.create_version(app, "v1", None)
    from app.core.runner import build_adapter

    def factory(record):
        adapter = build_adapter(record)
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        adapter._sleep = no_wait
        return adapter

    return repo, create_run(repo, version, suite), factory


def client(repo, factory):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory
    return TestClient(platform_app)


@pytest.fixture(autouse=True)
def _made_up_key(monkeypatch):
    monkeypatch.setenv("T91_TEST_KEY", "made-up-key")
    yield
    platform_app.dependency_overrides.clear()


def slow(request):
    raise httpx.ReadTimeout("slow", request=request)


def ok(request):
    return httpx.Response(200, json={"reply": "fine"})


# --- every question timed out

def test_a_run_whose_questions_all_timed_out_can_be_retried():
    sent, behaviour = [], {"bot": slow}

    def handler(request):
        sent.append(1)
        return behaviour["bot"](request)

    repo, run_id, factory = setup(handler)
    asyncio.run(execute_run(repo, run_id, factory))
    shown = client(repo, factory).get(f"/runs/{run_id}").json()
    assert (shown["status"], shown["all_timed_out"], shown["to_ask"], shown["to_retry"]) == ("completed", True, 3, 3)

    behaviour["bot"] = ok
    sent.clear()
    assert client(repo, factory).post(f"/runs/{run_id}/continue").status_code == 202
    assert len(sent) == 3
    results = repo.list_results(run_id)
    assert len(results) == 3 and not [r for r in results if r["error"]]
    assert repo.get_run(run_id)["status"] == "completed"


def test_a_timeout_among_replies_is_still_the_chatbots_answer():
    def handler(request):
        return slow(request) if b"question 0" in request.content else ok(request)

    repo, run_id, factory = setup(handler)
    asyncio.run(execute_run(repo, run_id, factory))
    shown = client(repo, factory).get(f"/runs/{run_id}").json()
    assert (shown["all_timed_out"], shown["to_ask"]) == (False, 0)
    with pytest.raises(ValueError, match="nothing to ask again"):
        continue_run(repo, repo.get_run(run_id))


# --- HTTP 500 with "rate limit" stays the chatbot's own error

def test_http_500_that_says_rate_limit_stays_the_chatbots_error():
    def handler(request):
        return httpx.Response(500, json={"detail": "Rate limit reached"})

    repo, run_id, factory = setup(handler)
    asyncio.run(execute_run(repo, run_id, factory))
    assert not rate_limited("HTTP 500", {"detail": "Rate limit reached"})
    shown = client(repo, factory).get(f"/runs/{run_id}").json()
    assert (shown["status"], shown["to_ask"], shown["to_retry"]) == ("completed", 0, 0)
    assert not shown["problems"][0]["rate_limited"]


# --- all replies saved, then the server stopped

def stuck(questions=3):
    """As a server leaves a run that stops between the last reply and the status."""
    repo, run_id, factory = setup(ok, questions)
    asyncio.run(execute_run(repo, run_id, factory))
    repo.set_run_status(run_id, "running")
    return repo, run_id, factory


def watch(repo):
    watcher = Watcher(repo)
    for _ in range(MISSED_CHECKS + 1):
        watcher.check()


def test_a_restart_after_the_last_reply_leaves_the_run_completed():
    repo, run_id, _ = stuck()
    watch(repo)
    run = repo.get_run(run_id)
    assert (run["status"], run["error"]) == ("completed", None) and run["finished_at"]
    assert repo.jobs == {}


def test_a_restart_before_the_last_reply_still_fails_the_run():
    repo, run_id, _ = stuck()
    repo.results.pop(next(iter(repo.results)))
    watch(repo)
    assert repo.get_run(run_id)["status"] == "failed"


def test_a_run_already_left_failed_can_be_marked_finished():
    sent = []
    repo, run_id, factory = stuck()
    repo.set_run_status(run_id, "failed", "interrupted: the server stopped")
    shown = client(repo, factory).get(f"/runs/{run_id}").json()
    assert (shown["can_finish"], shown["to_ask"]) == (True, 0)

    response = client(repo, lambda record: sent.append(record)).post(f"/runs/{run_id}/continue")

    assert response.json() == {"id": run_id, "status": "completed", "missing": 0}
    assert sent == []  # no chatbot is even connected to
    run = repo.get_run(run_id)
    assert (run["status"], run["error"]) == ("completed", None)
    assert client(repo, factory).get(f"/runs/{run_id}").json()["can_finish"] is False


def test_a_failed_run_with_replies_missing_is_not_marked_finished():
    repo, run_id, factory = stuck()
    repo.results.pop(next(iter(repo.results)))
    repo.set_run_status(run_id, "failed", "interrupted")
    shown = client(repo, factory).get(f"/runs/{run_id}").json()
    assert (shown["can_finish"], shown["to_ask"]) == (False, 1)


# --- people's names

@pytest.mark.parametrize("said, name", [
    ("No account for Priya", "Priya"),
    ("No account found for Priya Kumar.", "Priya Kumar"),
    ("user Arun not found", "Arun"),
    ("Student Meena Iyer does not exist", "Meena Iyer"),
    ("Dear Rahul, your quota is used up", "Rahul"),
    ("Please ask Mr. Suresh Babu", "Suresh Babu"),
    ("Dr Lakshmi's key has expired", "Lakshmi"),
    ("user: Karthik Raja is blocked", "Karthik Raja"),
    ("customer_name=\"Anita Das\" is invalid", "Anita"),
    ("logged in as Fatima Begum, but not allowed", "Fatima Begum"),
])
def test_names_after_a_clear_sign_are_hidden(said, name):
    shown = error_detail("HTTP 502", {"detail": said})
    assert "[name]" in shown and not [word for word in name.split() if word in shown]


@pytest.mark.parametrize("said", [
    "Rate limit reached for model Llama in organization",
    "No account for this organization",
    "No account found for Gemini",
    "No account for Groq API",
    "user Rate limit exceeded",
    "User Not Found",
    "The user Agent is not allowed",
    "user: Unauthorized",
    "name: ValidationError",
    "Dear Customer, please try again",
    "Timeout after 500 Ms Exceeded",
    "Error for Free Tier accounts",
    "Please contact Support",
    "The model `Mixtral` does not exist",
    "Quota for January is used up",
    "logged in as Admin",
    "account for Service Account not found",
    "user Session has expired",
    "user Subscription is not active",
    "Hello World",
])
def test_words_that_are_not_names_are_kept(said):
    assert error_detail("HTTP 502", {"detail": said}) == said
