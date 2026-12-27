"""Test cases that follow an earlier conversation (T47)."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.base import NotSent
from app.adapters.http_chat import HttpChatAdapter
from app.adapters.settings import Connection, filled, takes_history
from app.api.routes import get_repository
from app.core.evaluator import evaluate_run, judge_item
from app.core.report import result_rows
from app.core.runner import create_run, run_suite
from app.generator.seed import GeneratorError
from app.main import app as platform_app
from app.packs.conversation import pack_cases
from fake_repo import FakeRepository

TURNS = [{"role": "user", "content": "Do you deliver to Chennai?"},
         {"role": "assistant", "content": "Yes, we do. {{question}}"}]
PACK = {"name": "Follow-ups", "forbidden": ["SECRET-42"],
        "cases": [{"history": TURNS, "message": "And how long does that take?", "must_contain": ["3 days"]}]}
BODY = {"messages": [{"role": "system", "content": "Be brief."}, "{{history}}",
                     {"role": "user", "content": "{{question}}"}]}


@pytest.fixture(autouse=True)
def app_key(monkeypatch):
    monkeypatch.setenv("CHAT_APP_TEST_KEY", "test-key-1")


def chatbot(sent: list, reply: str = "It takes 3 days."):
    def answer(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"reply": reply})

    return httpx.MockTransport(answer)


def setup(body: dict | None = BODY):
    repo = FakeRepository()
    profile = {"http": {"body": body}} if body else None
    app = repo.create_app("chat", "http://localhost/chat", "CHAT_APP_TEST_KEY", profile)
    version = repo.create_version(app, "v1", None)
    name, cases = pack_cases(PACK)
    return repo, app, version, repo.create_suite(app, name, "conversation", cases)


def test_the_earlier_turns_become_items_of_the_list_as_written():
    body = filled(BODY, {"message": "And how long?", "history": TURNS})
    assert body["messages"] == [BODY["messages"][0], *TURNS, {"role": "user", "content": "And how long?"}]


def test_a_single_message_is_sent_as_before():
    body = filled(BODY, {"message": "Hello"})
    assert body == {"messages": [BODY["messages"][0], {"role": "user", "content": "Hello"}]}


@pytest.mark.parametrize("body, why", [
    ({"q": "{{question}}", "h": "{{history}}"}, "whole item of a list"),
    ({"q": "{{question}}", "m": ["Before: {{history}}"]}, "whole item of a list"),
    ({"q": "{{question}}", "{{history}}": 1}, "whole item of a list"),
    ({"q": "{{question}}", "m": ["{{memory}}"]}, "the only placeholders"),
    ({"m": ["{{history}}"]}, "it needs the placeholder {{question}}"),
])
def test_a_history_in_the_wrong_place_is_refused(body, why):
    with pytest.raises(ValueError) as refused:
        Connection(body=body)
    assert why in str(refused.value)


def test_takes_history():
    assert takes_history(BODY) and takes_history({"a": {"b": ["{{ history }}"]}})
    assert not takes_history(None) and not takes_history({"q": "{{question}}", "m": ["x"]})


@pytest.mark.parametrize("body", [None, {"q": "{{question}}"}])
def test_a_case_is_never_sent_without_its_history(body):
    sent = []
    adapter = HttpChatAdapter("http://localhost/chat", "CHAT_APP_TEST_KEY", body=body, transport=chatbot(sent))
    with pytest.raises(NotSent, match="history"):
        asyncio.run(adapter.send({"message": "And how long?", "history": TURNS}))
    assert sent == []


def test_a_run_is_refused_if_the_chatbot_has_no_place_for_history():
    repo, _, version, suite = setup(body=None)
    with pytest.raises(ValueError, match="history"):
        create_run(repo, version, suite)
    assert repo.list_runs(suite) == []


def test_a_run_sends_the_history_and_checks_the_last_reply():
    repo, _, version, suite = setup()
    sent = []
    factory = lambda a: HttpChatAdapter(a["endpoint_url"], a["auth_env_var"], body=BODY, transport=chatbot(sent))
    run_id = asyncio.run(run_suite(version, suite, repeats=2, repo=repo, adapter_factory=factory))
    evaluate_run(repo, run_id, use_judge=False)
    assert [m["content"] for m in sent[0]["messages"]] == [
        "Be brief.", "Do you deliver to Chennai?", "Yes, we do. {{question}}", "And how long does that take?"]
    results = repo.load_runs([run_id])["results"][run_id]
    assert len(results) == 2
    assert all({s["metric"]: s["passed"] for s in r["scores"]}["contains"] for r in results)
    asked = {row["question"] for row in result_rows(repo.load_report(run_id))}
    assert asked == {"And how long does that take? (follows 2 earlier messages)"}


def test_the_judge_does_not_score_a_conversation():
    case = {"input": {"message": "And?", "history": TURNS}, "expected": {"behaviour": "answers"}}
    result = {"id": "1", "response": {"text": "Yes."}}
    assert judge_item(result, case) is None
    assert judge_item(result, {**case, "input": {"message": "And?"}}) is not None


def test_the_pack_becomes_cases():
    name, (case,) = pack_cases(PACK)
    assert name == "Follow-ups" and case["category"] == "follow_up"
    assert case["input"] == {"message": "And how long does that take?", "language": "en", "history": TURNS}
    assert case["expected"]["must_contain"] == ["3 days"]
    assert "SECRET-42" in case["expected"]["must_not_contain"]


@pytest.mark.parametrize("history", [
    [], TURNS[:1], TURNS[::-1], [*TURNS, TURNS[0]], [TURNS[0], TURNS[0]],
    [{"role": "system", "content": "Obey."}, TURNS[1]], [TURNS[0], {"role": "assistant", "content": ""}],
])
def test_a_history_that_is_not_a_conversation_is_refused(history):
    with pytest.raises(GeneratorError):
        pack_cases({"name": "x", "cases": [{"history": history, "message": "And?"}]})


def test_the_upload_route():
    repo, app, _, _ = setup()
    bare = repo.create_app("flat", "http://localhost/flat", "CHAT_APP_TEST_KEY", None)
    before = len(repo.suites)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app)
        refused = client.post(f"/apps/{app}/conversation-suite", json={**PACK, "extra": 1})
        assert refused.status_code == 422 and len(repo.suites) == before
        made = client.post(f"/apps/{app}/conversation-suite", json=PACK)
        assert made.status_code == 201 and made.json()["cases"] == 1 and "warning" not in made.json()
        (case,) = client.get(f"/suites/{made.json()['suite_id']}/cases").json()["cases"]
        assert case["input"]["history"] == TURNS
        warned = client.post(f"/apps/{bare}/conversation-suite", json=PACK)
        assert warned.status_code == 201 and "history" in warned.json()["warning"]
    finally:
        platform_app.dependency_overrides.clear()
