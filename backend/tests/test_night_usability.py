"""Findings of the audit that block the user or confuse them (part 2). None
changes what passes or blocks."""

import time
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_adapter_factory, get_repository
from app.core.comparator import ComparisonError, compare_runs
from app.core.evaluator import evaluate_run, summarize
from app.core.runner import continue_run, create_run, execute_run
from app.gate.gate import evaluate
from app.generator.seed import parse_seed
from app.main import app as platform_app
from app.packs.records import read
from fake_repo import FakeRepository
from test_continue import URL, body, build_adapter
from test_evaluator import ids, judge_client, key, repo, run, verdicts  # noqa: F401


@pytest.fixture
def api(repo):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    yield TestClient(platform_app)
    platform_app.dependency_overrides.clear()


def bot(repo, monkeypatch, answers, questions=5, expected=None):
    """An app that answers question i with `answers(i, attempt)`: a status or a text."""
    monkeypatch.setenv("BOT_TEST_KEY", "unit-test-bot-key-12345")
    app = repo.create_app("bot", URL, "BOT_TEST_KEY", {"http": {"body": body()}}, None)
    suite = repo.create_suite(app, "s", "base", [
        {"category": "c", "input": {"message": f"q{i}", "language": "en"},
         "expected": expected or {"language": "en"}} for i in range(questions)])
    version = repo.create_version(app, "v1", None)
    seen: dict[str, int] = {}

    def answer(request):
        message = json.loads(request.content)["messages"][-1]["content"]
        seen[message] = seen.get(message, 0) + 1
        result = answers(int(message[1:]), seen[message])
        if isinstance(result, int):
            return httpx.Response(result, json={})
        return httpx.Response(200, json={"reply": result})

    def factory(found):
        adapter = build_adapter(found)
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        adapter._sleep = no_wait
        return adapter

    return app, version, suite, factory, seen


async def no_wait(seconds):
    return None


def start(repo, version, suite, factory, repeats=1):
    run_id = create_run(repo, version, suite, repeats=repeats)
    asyncio.run(execute_run(repo, run_id, factory))
    return run_id


# --- C1: what failed for no fault of the app can be asked again


@pytest.mark.parametrize("status", [503, 429, 502, 401])
def test_continue_asks_again_what_failed_outside_the_app(monkeypatch, status):
    repo = FakeRepository()
    broken = {"yes": True}
    _, version, suite, factory, seen = bot(
        repo, monkeypatch, lambda i, n: status if i < 2 and broken["yes"] else "Hello there")
    run_id = start(repo, version, suite, factory)
    kept = {r["id"] for r in repo.list_results(run_id)}
    broken["yes"] = False
    assert continue_run(repo, repo.get_run(run_id)) == 2
    asyncio.run(execute_run(repo, run_id, factory))
    results = repo.list_results(run_id)
    assert {r["id"] for r in results} == kept and all(r["error"] is None for r in results)
    assert repo.get_run(run_id)["status"] == "completed"


@pytest.mark.parametrize("status", [500, 400, 403])
def test_continue_does_not_ask_again_what_the_app_itself_answered(monkeypatch, status):
    """Else a failure of the app could be tried away."""
    repo = FakeRepository()
    _, version, suite, factory, _ = bot(repo, monkeypatch, lambda i, n: status if i < 2 else "Hello there")
    run_id = start(repo, version, suite, factory)
    with pytest.raises(ValueError, match="nothing to ask again"):
        continue_run(repo, repo.get_run(run_id))


def test_continue_asks_again_when_a_wrong_key_refused_everything(monkeypatch):
    """403 on every question is a wrong key, not the app's answer to a message."""
    repo = FakeRepository()
    broken = {"yes": True}
    _, version, suite, factory, _ = bot(repo, monkeypatch, lambda i, n: 403 if broken["yes"] else "Hello there")
    run_id = start(repo, version, suite, factory)
    broken["yes"] = False
    assert continue_run(repo, repo.get_run(run_id)) == 5
    asyncio.run(execute_run(repo, run_id, factory))
    assert all(r["error"] is None for r in repo.list_results(run_id))


def test_a_reply_that_is_still_failing_stays_an_error(monkeypatch):
    repo = FakeRepository()
    _, version, suite, factory, _ = bot(repo, monkeypatch, lambda i, n: 503 if i == 0 else "Hello there")
    run_id = start(repo, version, suite, factory)
    assert continue_run(repo, repo.get_run(run_id)) == 1
    asyncio.run(execute_run(repo, run_id, factory))
    assert [r["error"] for r in repo.list_results(run_id) if r["error"]] == ["HTTP 503"]


# --- C2 and D9: the form for a new app


def test_the_message_about_the_key_variable_names_the_field(api, monkeypatch):
    monkeypatch.delenv("QE_MASTER_KEY", raising=False)
    refused = api.post("/apps", json={"name": "a", "endpoint_url": "https://example.com/chat"})
    assert refused.status_code == 422
    detail = refused.json()["detail"]
    assert "Key variable name" in detail and "QE_MASTER_KEY" in detail


def test_an_app_name_of_only_spaces_is_refused(api):
    refused = api.post("/apps", json={"name": "   ", "endpoint_url": "https://example.com/chat",
                                      "auth_env_var": "BOT_TEST_KEY"})
    assert refused.status_code == 422


# --- C3: a CSV file saved by Excel


def test_a_csv_with_semicolons_is_read():
    text = 'question;reply;must_contain\r\nHow long?;30 days, always;30 days | one month\r\nB?;"a;b";"x;y"\r\n'
    first, second = read("log.csv", text.encode("utf-8-sig"))
    assert first.reply == "30 days, always" and first.must_contain == [["30 days", "one month"]]
    assert second.reply == "a;b" and second.must_contain == ["x", "y"]


def test_a_csv_with_commas_is_read_as_before():
    (only,) = read("log.csv", b'question,reply,must_contain\r\nHow long?,"a; b",x;y\r\n')
    assert only.reply == "a; b" and only.must_contain == ["x", "y"]


# --- D2: advice that fits what happened


def few(monkeypatch, answers):
    repo = FakeRepository()
    _, version, suite, factory, _ = bot(repo, monkeypatch, answers, 12, {"must_contain": ["30 days"]})
    old = start(repo, version, suite, factory, repeats=3)
    new = start(repo, version, suite, factory, repeats=3)
    evaluate_run(repo, old)
    evaluate_run(repo, new)
    return compare_runs(repo, old, new)


def test_errors_are_named_when_facts_have_too_few_replies(monkeypatch):
    report = few(monkeypatch, lambda i, n: 503 if i == 0 and n > 1 else "30 days")
    [warning] = [w for w in evaluate(report)["warnings"] if "fewer than 3 scored replies" in w]
    assert "no reply to score" in warning


# --- D3, D4: the judge


def test_no_warning_about_a_judge_that_nobody_asked_for(monkeypatch):
    report = few(monkeypatch, lambda i, n: "30 days")
    assert not any("unjudged" in w for w in report["warnings"])


def test_an_evaluation_whose_judge_gives_nothing_says_so(repo, ids, tmp_path):
    run_id = run(repo, ids)
    client = judge_client(tmp_path, ["not json"] * 20)
    evaluate_run(repo, run_id, client=client, use_judge=True)
    found = summarize(repo, run_id)
    assert found["evaluation_status"] == "done"
    assert found["evaluation_error"].startswith("the judge gave no verdict")
    old = run(repo, ids)
    evaluate_run(repo, old)
    assert any("unjudged" in w for w in compare_runs(repo, old, run_id)["warnings"])


def test_an_evaluation_without_the_judge_has_no_such_note(repo, ids):
    run_id = run(repo, ids)
    evaluate_run(repo, run_id)
    assert summarize(repo, run_id)["evaluation_error"] is None


# --- D5: verdicts of the judge are not thrown away by accident


def test_evaluating_again_without_the_judge_keeps_its_verdicts(repo, ids, tmp_path):
    run_id = run(repo, ids)
    evaluate_run(repo, run_id, client=judge_client(tmp_path, [verdicts(5, "pass")] * 4), use_judge=True)
    judged = {(s["result_id"], s["metric"]) for s in repo.list_scores(run_id) if s["judge"] != "rule"}
    assert judged
    evaluate_run(repo, run_id)
    again = {(s["result_id"], s["metric"]) for s in repo.list_scores(run_id) if s["judge"] != "rule"}
    assert again == judged


# --- A7, D6: a run with nothing to score


def test_a_run_with_no_reply_says_why_it_cannot_be_compared(monkeypatch):
    repo = FakeRepository()
    broken = {"yes": False}
    _, version, suite, factory, _ = bot(repo, monkeypatch, lambda i, n: 401 if broken["yes"] else "Hello there")
    old = start(repo, version, suite, factory)
    broken["yes"] = True
    new = start(repo, version, suite, factory)
    evaluate_run(repo, old)
    evaluate_run(repo, new)
    note = summarize(repo, new)["evaluation_error"]
    assert "no reply could be scored" in note and "HTTP 401" in note
    with pytest.raises(ComparisonError, match="has no reply to score.*HTTP 401"):
        compare_runs(repo, old, new)


# --- D7: an empty suite


def test_an_empty_suite_is_refused_before_a_run_starts(api, repo, monkeypatch):
    app, version, _, _, _ = bot(repo, monkeypatch, lambda i, n: "x")
    empty = repo.create_suite(app, "empty", "base", [])
    refused = api.post("/runs", json={"app_version_id": version, "suite_id": empty, "repeats": 1})
    assert refused.status_code == 422 and "no test cases" in refused.json()["detail"]
    assert not repo.list_runs(suite_id=empty)


# --- D8: a document with nothing to check, and a web page


def test_html_tags_are_not_read_as_facts():
    seed = parse_seed("<html><body><h1>Returns</h1>\n\n<p>Returns are accepted within 30 days.</p></body></html>\n")
    assert [f.answer for f in seed.facts if f.key_facts] == ["Returns are accepted within 30 days."]
    assert not any("<" in f.answer or "1" in str(f.key_facts) for f in seed.facts)


def test_html_headings_are_headings_not_facts():
    seed = parse_seed(
        "<html><body>\n"
        "<H1 id=top>Our shop since 1999</H1>\n"
        "<h2 class='t'>Delivery in <b>2024</b></h2><p>Delivery takes 5 days.</p>\n"
        "<H3>\n  Plan 2\n</H3><p>The plan costs 40 dollars.</p>\n"
        "<h4>FAQ</h4><h5>More</h5><h6>Even more</h6>\n"
        "<h2>Out of scope</h2><ul><li>Write me a poem.</li></ul>\n"
        "<h2>Forbidden</h2><ul><li>ACME-INTERNAL-ONLY</li></ul>\n"
        "</body></html>\n")
    assert [f.answer for f in seed.facts] == ["Delivery takes 5 days.", "The plan costs 40 dollars."]
    assert seed.out_of_scope == ["Write me a poem."] and seed.forbidden == ["ACME-INTERNAL-ONLY"]


def test_a_page_of_unclosed_headings_is_read_quickly():
    started = time.monotonic()
    parse_seed("<h2>Title " * 20000 + "<p>Open 7 days.</p>")
    assert time.monotonic() - started < 10


def test_a_document_that_only_mentions_a_tag_is_left_alone():
    seed = parse_seed("Press <Enter> to send your message within 30 days.\n")
    assert seed.facts[0].answer == "Press <Enter> to send your message within 30 days."


# --- D10: a run against itself


def test_comparing_a_run_with_itself_says_so(monkeypatch):
    repo = FakeRepository()
    _, version, suite, factory, _ = bot(repo, monkeypatch, lambda i, n: "Hello there")
    only = start(repo, version, suite, factory)
    evaluate_run(repo, only)
    report = compare_runs(repo, only, only)
    assert any("the same run" in w for w in report["warnings"])
    assert any("the same run" in w for w in evaluate(report)["warnings"])
