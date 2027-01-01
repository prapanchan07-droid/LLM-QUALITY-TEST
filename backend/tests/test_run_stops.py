"""Every way a run can stop says why in plain words and can be continued without
sending good replies again (T90)."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError

from app.adapters.error_text import SHOWN, error_detail, rate_limited
from app.api.routes import get_adapter_factory, get_repository
from app.core.dead import DEAD_AFTER, LIMITED_AFTER
from app.core.evaluator import evaluate_run, summarize
from app.core.jobs import MISSED_CHECKS, Watcher
from app.core.run_settings import snapshot
from app.core.runner import build_adapter, continue_run, create_run, execute_run
from app.main import app as platform_app
from fake_repo import FakeRepository

KEY = "unit-test-key-1234567890"
GROQ_429 = {"detail": "Groq API returned HTTP 429."}


async def no_wait(_seconds):
    pass


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("BOT_TEST_KEY", KEY)


class Bot:
    """A chatbot in this process. `answer(question number, request number)` gives a
    status, or (status, body), or raises."""

    def __init__(self, count=12, daily_limit=10_000):
        self.repo = FakeRepository()
        self.sent: list[int] = []
        self.answer = lambda number, turn: 200
        self.app = self.repo.create_app("bot", "https://bot.example/chat", "BOT_TEST_KEY", None, daily_limit)
        self.version = self.repo.create_version(self.app, "v1", None)
        self.suite = self.repo.create_suite(self.app, "s", "base", [
            {"category": "c", "input": {"message": f"q{i}", "language": "en"},
             "expected": {"language": "en"}} for i in range(count)])

    def factory(self, app):
        def handle(request):
            number = int(request.content.decode().split('"q')[1].split('"')[0])
            self.sent.append(number)
            answer = self.answer(number, len(self.sent))
            status, body = answer if isinstance(answer, tuple) else (answer, {"reply": "Hello there"})
            return httpx.Response(status, json=body)

        adapter = build_adapter(app)
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        adapter._sleep = no_wait
        adapter._slots = asyncio.Semaphore(1)  # in order, so that the counts are exact
        return adapter

    def run(self, repeats=1):
        run_id = create_run(self.repo, self.version, self.suite, repeats=repeats)
        asyncio.run(execute_run(self.repo, run_id, self.factory))
        return self.repo.get_run(run_id)

    def go_on(self, run):
        self.sent.clear()
        count = continue_run(self.repo, self.repo.get_run(run["id"]))
        asyncio.run(execute_run(self.repo, run["id"], self.factory))
        return count, self.repo.get_run(run["id"])

    def results(self, run):
        return self.repo.list_results(run["id"])

    def good(self, run):
        return {r["id"]: r["response"]["text"] for r in self.results(run) if not r["error"]}

    def client(self):
        platform_app.dependency_overrides[get_repository] = lambda: self.repo
        platform_app.dependency_overrides[get_adapter_factory] = lambda: self.factory
        return TestClient(platform_app)


@pytest.fixture(autouse=True)
def no_overrides():
    yield
    platform_app.dependency_overrides.clear()


def check_goes_on(bot, run):
    """Continuing asks only what has no good reply, and keeps the good ones."""
    good = bot.good(run)
    total = run["expected_results"]
    bot.answer = lambda number, turn: 200
    count, run = bot.go_on(run)
    assert (run["status"], run["error"]) == ("completed", None)
    assert count == len(bot.sent) == total - len(good)
    assert good.items() <= bot.good(run).items() and len(bot.good(run)) == total


# --- rate limits

@pytest.mark.parametrize("answer", [
    (502, GROQ_429),
    (429, {"error": {"message": "Rate limit reached for requests"}}),
    (503, {"message": "Too Many Requests"}),
])
def test_a_rate_limit_stops_the_run_soon_and_says_so(answer):
    bot = Bot()
    bot.answer = lambda number, turn: 200 if number < 3 else answer

    run = bot.run()

    assert run["status"] == "failed"
    assert run["error"].startswith(f"stopped early: the last {LIMITED_AFTER} attempts")
    assert "rate limit" in run["error"] and "too many requests" in run["error"]
    assert run["error"].endswith("The run can be continued")
    assert len(bot.results(run)) == 3 + LIMITED_AFTER
    # Each of them was already retried by the adapter, and nothing more went out.
    assert len(set(bot.sent)) == 3 + LIMITED_AFTER
    check_goes_on(bot, run)


def test_the_message_quotes_what_the_chatbot_said():
    bot = Bot()
    bot.answer = lambda number, turn: (502, GROQ_429)

    assert 'It said: "Groq API returned HTTP 429."' in bot.run()["error"]


def test_a_continued_run_that_is_still_limited_stops_again():
    bot = Bot()
    bot.answer = lambda number, turn: 200 if number < 3 else (502, GROQ_429)
    run = bot.run()

    _, run = bot.go_on(run)

    assert run["status"] == "failed" and "rate limit" in run["error"]
    assert len(set(bot.sent)) == LIMITED_AFTER and min(bot.sent) >= 3


def test_a_short_rate_limit_does_not_stop_a_run():
    bot = Bot()
    # Two attempts in a row are turned away, then the limit is over.
    bot.answer = lambda number, turn: (502, GROQ_429) if number in (3, 4) else 200

    run = bot.run()

    assert run["status"] == "completed" and len(bot.results(run)) == 12
    check_goes_on(bot, {**run, "expected_results": 12})


def test_a_rate_limit_is_not_read_out_of_an_error_of_the_app():
    assert not rate_limited("HTTP 500", {"detail": "rate limit"})
    assert not rate_limited("HTTP 502", {"detail": "Could not reach Groq API: ConnectError"})
    assert rate_limited("HTTP 429") and rate_limited("HTTP 502", GROQ_429)


# --- the other ways a run stops

def test_the_daily_limit():
    bot = Bot(daily_limit=5)
    run = bot.run()

    assert run["status"] == "failed"
    assert run["error"].startswith("daily message limit reached: 5 of 5")
    assert "00:00 UTC" in run["error"]
    with pytest.raises(ValueError, match="no message to this app is left for today"):
        continue_run(bot.repo, run)
    bot.repo.today += 1
    good = bot.good(run)
    count, run = bot.go_on(run)
    assert count == 7 == len(bot.sent) + 2 and run["status"] == "failed"  # the limit is met again
    assert good.items() <= bot.good(run).items()
    bot.repo.today += 1
    _, run = bot.go_on(run)
    assert run["status"] == "completed" and len(bot.good(run)) == 12 and len(bot.sent) == 2


def test_a_server_that_was_restarted():
    bot = Bot()
    run_id = create_run(bot.repo, bot.version, bot.suite)
    app = bot.repo.get_app(bot.app)
    bot.repo.set_run_status(run_id, "running", None, snapshot(app, KEY))
    for case in bot.repo.list_cases(bot.suite)[:4]:
        bot.repo.add_result({"run_id": run_id, "test_case_id": case["id"], "repeat_index": 0,
                             "response": {"text": "Hello there", "raw": {}, "debug": {}},
                             "latency_ms": 1, "error": None, "tries": 1})
    watcher = Watcher(bot.repo)
    for _ in range(MISSED_CHECKS + 1):  # nobody renews the job
        watcher.check()

    run = bot.repo.get_run(run_id)
    assert run["status"] == "failed" and "the server stopped" in run["error"]
    assert "can be continued" in run["error"]
    check_goes_on(bot, {**run, "expected_results": 12})


@pytest.mark.parametrize("status, said", [(401, "did not accept the key"), (403, "refused")])
def test_a_wrong_key(status, said):
    bot = Bot(count=3)
    bot.answer = lambda number, turn: status

    run = bot.run()

    # Too few questions to stop early: the reason is with the failed replies.
    shown = bot.client().get(f"/runs/{run['id']}").json()
    assert [(p["count"], p["asked_again"]) for p in shown["problems"]] == [(3, 3)]
    assert said in shown["problems"][0]["reason"] and shown["problems"][0]["detail"] is None
    assert (shown["to_ask"], shown["to_retry"]) == (3, 3)
    check_goes_on(bot, {**run, "expected_results": 3})


def test_a_timeout():
    def slow(number, turn):
        if turn <= 5:
            return 200
        raise httpx.ReadTimeout("slow")

    bot = Bot(count=30)
    bot.answer = slow
    run = bot.run()

    assert run["status"] == "failed" and "did not answer in time" in run["error"]
    assert len(bot.results(run)) == 5 + DEAD_AFTER
    check_goes_on(bot, run)


def test_a_few_timeouts_are_the_chatbot_s_answers_and_are_explained():
    def slow(number, turn):
        if number == 1:
            raise httpx.ReadTimeout("slow")
        return 200

    bot = Bot(count=3)
    bot.answer = slow
    run = bot.run()

    shown = bot.client().get(f"/runs/{run['id']}").json()
    assert shown["problems"][0]["reason"] == "The chatbot did not answer in time"
    assert (shown["problems"][0]["asked_again"], shown["to_retry"], shown["to_ask"]) == (0, 0, 0)


def test_the_chatbot_s_provider_is_down():
    bot = Bot(count=30)
    down = (502, {"detail": "Could not reach Groq API: ConnectError"})
    bot.answer = lambda number, turn: 200 if turn <= 2 else down

    run = bot.run()

    assert run["status"] == "failed" and "server error" in run["error"]
    assert 'It said: "Could not reach Groq API: ConnectError"' in run["error"]
    check_goes_on(bot, run)


def test_the_database_was_away():
    bot = Bot()

    def broken(app):
        raise OperationalError("connection to postgresql://user:made-up-password@db.example refused")

    run_id = create_run(bot.repo, bot.version, bot.suite)
    asyncio.run(execute_run(bot.repo, run_id, broken))

    run = bot.repo.get_run(run_id)
    assert run["error"].startswith("stopped: the database could not be reached")
    assert "made-up-password" not in run["error"]
    check_goes_on(bot, {**run, "expected_results": 12})


# --- what the screens are told

def test_retrying_failed_replies_asks_only_those_and_needs_a_new_evaluation():
    bot = Bot()
    bot.answer = lambda number, turn: (502, {"detail": "Bad gateway"}) if number in (2, 7) else 200
    run = bot.run()
    client = bot.client()
    evaluate_run(bot.repo, run["id"], use_judge=False)
    assert summarize(bot.repo, run["id"])["evaluated"]

    shown = client.get(f"/runs/{run['id']}").json()
    assert (shown["incomplete"], shown["to_ask"], shown["to_retry"]) == (False, 2, 2)
    failed = [r for r in client.get(f"/runs/{run['id']}/results").json() if r["error"]]
    assert [r["error_detail"] for r in failed] == ["Bad gateway"] * 2

    bot.answer = lambda number, turn: 200
    bot.sent.clear()
    assert client.post(f"/runs/{run['id']}/continue").json()["missing"] == 2

    assert sorted(bot.sent) == [2, 7]
    assert not summarize(bot.repo, run["id"])["evaluated"]
    shown = client.get(f"/runs/{run['id']}").json()
    assert (shown["to_ask"], shown["to_retry"], shown["problems"]) == (0, 0, [])


def test_the_scores_of_a_replaced_attempt_go_with_it():
    def slow(number, turn):
        if turn <= 5:
            return 200
        raise httpx.ReadTimeout("slow")

    bot = Bot(count=30)
    bot.answer = slow
    run = bot.run()
    evaluate_run(bot.repo, run["id"], use_judge=False)
    assert [s for s in bot.repo.list_scores(run["id"]) if s["metric"] == "availability" and not s["passed"]]

    bot.answer = lambda number, turn: 200
    bot.go_on(run)

    assert not [s for s in bot.repo.list_scores(run["id"]) if not s["passed"]]
    assert not summarize(bot.repo, run["id"])["evaluated"]


def test_the_runs_list_gives_the_reason_of_a_failed_run():
    bot = Bot(daily_limit=5)
    run = bot.run()

    listed = bot.client().get("/runs").json()

    assert listed[0]["error"] == run["error"] and "daily message limit" in listed[0]["error"]


# --- the chatbot's own words

@pytest.mark.parametrize("said, hidden", [
    ("Incorrect key sk-proj-abcdefghij0123456789ABCD", "sk-proj-abcdefghij0123456789ABCD"),
    ("Incorrect key gsk_abcdefghij0123456789ABCD", "gsk_abcdefghij0123456789ABCD"),
    ("Authorization: Bearer abc.def-ghi123 was refused", "abc.def-ghi123"),
    ("api_key=hunter2hunter2 is wrong", "hunter2hunter2"),
    ('{broken "password": "Tr0ub4dor" ', "Tr0ub4dor"),
    ("organization org_01jabcdefghjkmnpqrstv reached its limit", "org_01jabcdefghjkmnpqrstv"),
    ("user priya.k@example.com is over the limit", "priya.k@example.com"),
    ("call +91 98765 43210 for help", "98765 43210"),
    ("card 4111-1111-1111-1111 declined", "4111-1111-1111-1111"),
    ("upstream 10.1.2.3:8080 refused", "10.1.2.3"),
    ("POST https://user:pw@internal.example/v1?k=1 failed", "internal.example"),
    ("no file C:\\Users\\Priya\\bot\\x.py", "Priya"),
    ("do not show NIT-INTERNAL-KEY-99 here", "NIT-INTERNAL-KEY-99"),
    ("request 123e4567-e89b-12d3-a456-426614174000 failed", "123e4567"),
])
def test_keys_and_personal_data_are_hidden(said, hidden):
    for raw in ({"detail": said}, {"error": {"message": said}}, {"message": said}):
        shown = error_detail("HTTP 502", raw)
        assert shown and hidden not in shown


def test_ordinary_words_are_kept():
    said = ("Rate limit reached on tokens per minute (TPM): Limit 6000, Used 5800, Requested 900. "
            "Please try again in 7.66s. Date 2027-01-01.")
    assert error_detail("HTTP 429", {"error": {"message": said}}) == said


def test_only_a_short_error_message_is_taken():
    assert error_detail("HTTP 502", {"detail": "x y " * 5000}).endswith("…")
    assert len(error_detail("HTTP 502", {"detail": "x y " * 5000})) == SHOWN
    assert error_detail("HTTP 502", {"body": "<html><body>Bad gateway</body></html>"}) is None
    assert error_detail("HTTP 502", {"body": "Bad gateway"}) == "Bad gateway"
    # Never the request that a validation error repeats, nor any other field.
    raw = {"detail": [{"msg": "field required", "input": "my secret question"}], "prompt": "system prompt"}
    assert error_detail("HTTP 422", raw) == "field required"
    assert error_detail("HTTP 502", {"data": "anything"}) is None
    assert error_detail("HTTP 401", {"detail": "Incorrect key sk-ab***yz"}) is None
    assert error_detail("reply field missing in response", {"message": "hello"}) is None
    # A secret at the cut is not shown in part.
    long = "a " * 990 + "gsk_abcdefghij0123456789ABCD" * 2
    assert "gsk_" not in (error_detail("HTTP 502", {"detail": long}) or "")


def test_the_college_bot_when_its_provider_answers_429(monkeypatch):
    """The case that was reported: the bot's own code, with a made-up Groq."""
    college = pytest.importorskip("demo_apps.college_bot.main")
    monkeypatch.setenv("COLLEGE_APP_TEST_KEY", "made-up-college-key")
    monkeypatch.setenv("GROQ_API_KEY", "made-up-groq-key")
    answers = {"status": 429}

    def groq(url, **request):
        if answers["status"] != 200:
            return httpx.Response(answers["status"], json={"error": {"message": "Rate limit reached"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Rs 1,20,000"}}]})

    monkeypatch.setattr(college.httpx, "post", groq)
    bot = college.create_app(allow_dotenv=False)
    repo = FakeRepository()
    app = repo.create_app("college", "http://college.test/chat", "COLLEGE_APP_TEST_KEY", None, 10_000)
    suite = repo.create_suite(app, "s", "base", [
        {"category": "c", "input": {"message": f"What is fee {i}?", "language": "en"},
         "expected": {"non_empty": True}} for i in range(12)])

    def factory(record):
        adapter = build_adapter(record)
        adapter._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=bot))
        adapter._sleep = no_wait
        return adapter

    run_id = create_run(repo, repo.create_version(app, "v1", None), suite)
    asyncio.run(execute_run(repo, run_id, factory))

    run = repo.get_run(run_id)
    assert run["status"] == "failed" and "rate limit" in run["error"]
    assert 'It said: "Groq API returned HTTP 429."' in run["error"]
    assert len(repo.list_results(run_id)) < 12
    answers["status"] = 200
    continue_run(repo, run)
    asyncio.run(execute_run(repo, run_id, factory))
    results = repo.list_results(run_id)
    assert repo.get_run(run_id)["status"] == "completed"
    assert len(results) == 12 and not [r for r in results if r["error"]]


@pytest.mark.parametrize("number", ["(555) 123-4567", "(044) 2345 6789", "+91 (44) 2345-6789"])
def test_phone_numbers_with_brackets_are_hidden(number):
    shown = error_detail("HTTP 502", {"detail": f"call {number} for help"})
    assert "[number]" in shown and number[-4:] not in shown
