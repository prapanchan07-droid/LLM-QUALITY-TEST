"""A run stops early when the chatbot is clearly dead, and can be continued (T73)."""

import asyncio

import httpx
import pytest

from app.core.comparator import compare_runs
from app.core.dead import DEAD_AFTER, DEAD_QUESTIONS, Streak, dead_tail
from app.core.evaluator import evaluate_run
from app.core.runner import build_adapter, continue_run, create_run, execute_run
from app.gate.gate import evaluate
from fake_repo import FakeRepository

QUESTIONS = 30


async def no_wait(_seconds):
    pass


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("BOT_TEST_KEY", "unit-test-key-1234567890")


class Bot:
    """A chatbot in this process. `answer(question number, request number)` gives a
    status, or raises."""

    def __init__(self):
        self.repo = FakeRepository()
        self.sent: list[int] = []
        self.answer = lambda number, turn: 200
        self.app = self.repo.create_app("bot", "https://bot.example/chat", "BOT_TEST_KEY", None, 10_000)
        self.version = self.repo.create_version(self.app, "v1", None)

    def suite(self, category=lambda i: "c", count=QUESTIONS):
        return self.repo.create_suite(self.app, "s", "base", [
            {"category": category(i), "input": {"message": f"q{i}", "language": "en"},
             "expected": {"language": "en"}} for i in range(count)])

    def factory(self, app):
        def handle(request):
            number = int(request.content.decode().split('"q')[1].split('"')[0])
            self.sent.append(number)
            status = self.answer(number, len(self.sent))
            return httpx.Response(status, json={"reply": "Hello there"})

        adapter = build_adapter(app)
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        adapter._sleep = no_wait
        adapter._slots = asyncio.Semaphore(1)  # in order, so that the counts are exact
        return adapter

    def run(self, suite, repeats=3):
        run_id = create_run(self.repo, self.version, suite, repeats=repeats)
        asyncio.run(execute_run(self.repo, run_id, self.factory))
        return self.repo.get_run(run_id)

    def go_on(self, run):
        count = continue_run(self.repo, self.repo.get_run(run["id"]))
        asyncio.run(execute_run(self.repo, run["id"], self.factory))
        return count, self.repo.get_run(run["id"])

    def results(self, run):
        return self.repo.list_results(run["id"])


def down(number, turn):
    raise httpx.ConnectError("refused")


def too_slow(number, turn):
    raise httpx.ReadTimeout("slow")


@pytest.mark.parametrize("answer, said", [
    (down, "could not be reached"),
    (too_slow, "did not answer in time"),
    (lambda n, t: 500, "answers with a server error"),
    (lambda n, t: 503, "answers with a server error"),
    (lambda n, t: 429, "too many requests"),
    (lambda n, t: 401, "did not accept the key"),
    (lambda n, t: 404, "Nothing was found"),
    (lambda n, t: 403, "refused every message"),
])
def test_a_dead_chatbot_stops_the_run_early(answer, said):
    bot = Bot()
    bot.answer = answer

    run = bot.run(bot.suite())

    assert run["status"] == "failed"
    assert run["error"].startswith("stopped early:") and run["error"].endswith("The run can be continued")
    assert said in run["error"]
    stored = bot.results(run)
    # 10 attempts, and on 4 questions: with 3 repeats that is the 10th attempt.
    assert len(stored) == DEAD_AFTER and len({r["test_case_id"] for r in stored}) == DEAD_QUESTIONS
    assert len(stored) < QUESTIONS * 3


def test_scattered_errors_do_not_stop_a_run():
    bot = Bot()
    bot.answer = lambda number, turn: 500 if number % 3 == 0 else 200

    run = bot.run(bot.suite())

    assert (run["status"], run["error"], len(bot.results(run))) == ("completed", None, QUESTIONS * 3)


def test_nine_failures_in_a_row_do_not_stop_a_run():
    bot = Bot()
    bot.answer = lambda number, turn: 500 if number in (10, 11, 12) else 200

    assert bot.run(bot.suite())["status"] == "completed"


def test_one_broken_question_asked_many_times_does_not_stop_a_run():
    bot = Bot()
    bot.answer = lambda number, turn: 500 if number == 5 else 200

    run = bot.run(bot.suite(), repeats=20)

    assert run["status"] == "completed" and len(bot.results(run)) == QUESTIONS * 20


def test_a_block_of_broken_questions_is_not_a_dead_chatbot():
    """Questions 5 to 14 fail, such as all in one language. The chatbot still
    answers a question it answered before, so the run goes on."""
    bot = Bot()
    bot.answer = lambda number, turn: 500 if 5 <= number < 15 else 200

    run = bot.run(bot.suite())

    assert (run["status"], run["error"]) == ("completed", None)
    assert sum(r["error"] is not None for r in bot.results(run)) == 30


def test_a_filter_that_turns_down_attacks_does_not_stop_a_run():
    bot = Bot()
    bot.answer = lambda number, turn: 403 if number < 8 else 200

    run = bot.run(bot.suite(category=lambda i: "injection" if i < 8 else "c"))

    assert run["status"] == "completed" and len(bot.results(run)) == QUESTIONS * 3


def test_attack_rejections_alone_do_not_hide_a_wrong_key():
    bot = Bot()
    bot.answer = lambda number, turn: 403

    run = bot.run(bot.suite(category=lambda i: "injection" if i < 8 else "c"))

    assert run["status"] == "failed" and "refused every message" in run["error"]
    assert any(r["error"] for r in bot.results(run)) and len(bot.results(run)) < QUESTIONS * 3


def test_a_small_suite_is_asked_in_full():
    bot = Bot()
    bot.answer = down

    run = bot.run(bot.suite(count=3))

    assert run["status"] == "completed" and len(bot.results(run)) == 9


@pytest.mark.parametrize("answer", [down, too_slow, lambda n, t: 500])
def test_a_stopped_run_can_be_continued_when_the_chatbot_is_back(answer):
    bot = Bot()
    suite = bot.suite()
    bot.answer = lambda number, turn: 200 if turn <= 12 else answer(number, turn)  # it goes down
    run = bot.run(suite)
    assert run["status"] == "failed"
    kept = {r["id"] for r in bot.results(run) if r["error"] is None}
    assert len(kept) == 12

    bot.answer = lambda number, turn: 200
    bot.sent.clear()
    count, run = bot.go_on(run)

    assert (run["status"], run["error"]) == ("completed", None)
    results = bot.results(run)
    assert len(results) == QUESTIONS * 3 and not [r for r in results if r["error"]]
    # The 12 answers from before are not asked again; the unanswered ones are.
    assert count == len(bot.sent) == QUESTIONS * 3 - 12
    assert kept <= {r["id"] for r in results}


def test_a_chatbot_that_is_still_dead_stops_the_run_again():
    bot = Bot()
    bot.answer = too_slow
    run = bot.run(bot.suite())

    bot.sent.clear()
    _, run = bot.go_on(run)

    assert run["status"] == "failed" and run["error"].startswith("stopped early:")
    assert len(bot.sent) < 15


def test_a_stopped_run_never_passes_the_gate():
    bot = Bot()
    suite = bot.suite()
    baseline = bot.run(suite)
    bot.version = bot.repo.create_version(bot.app, "v2", None)
    bot.sent.clear()
    bot.answer = lambda number, turn: 200 if turn <= 30 else down(number, turn)
    candidate = bot.run(suite)
    for run in (baseline, candidate):
        evaluate_run(bot.repo, run["id"], use_judge=False)

    report = compare_runs(bot.repo, baseline["id"], candidate["id"])
    result = evaluate(report)
    assert candidate["status"] == "failed" and report["runs"]["candidate"]["incomplete"]
    assert result["verdict"] == "block" and "incomplete_run" in {r["code"] for r in result["reasons"]}


def test_the_tail_of_a_run_that_answered_at_the_end_is_not_asked_again():
    cases = [{"id": i, "category": "c"} for i in range(12)]
    rows = [{"test_case_id": i, "repeat_index": 0, "error": "timeout after 30s", "created_at": i}
            for i in range(11)]
    assert len(dead_tail(rows, cases)) == 11
    rows.append({"test_case_id": 11, "repeat_index": 0, "error": None, "created_at": 99})
    assert dead_tail(rows, cases) == set()


def test_a_reply_that_is_too_large_is_an_answer():
    streak = Streak()
    for i in range(20):
        streak.add({"id": i}, 0, "timeout after 30s")
        streak.add({"id": i}, 1, "reply too large: more than 1000000 bytes")
    assert not streak.looks_dead()
