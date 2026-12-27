"""Connection settings per app, and the test that explains a wrong one (T17)."""

import asyncio
import json
import socket
import ssl
from functools import partial

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.base import NotSent
from app.adapters.connection_check import text_fields, try_out
from app.adapters.http_chat import HttpChatAdapter
from app.adapters.settings import Connection, changed, connection, filled
from app.api.routes import get_adapter_factory, get_repository
from app.core import runner
from app.main import app as platform_app
from fake_repo import FakeRepository

KEY = "unit-test-adapter-key-123"
QUESTION = {"message": "hi", "language": "en"}
OPENAI = {
    "body": {"model": "m-1", "stream": False, "temperature": 0.2,
             "messages": [{"role": "system", "content": "Answer in {{language}}."},
                          {"role": "user", "content": "{{question}}"}]},
    "response": {"reply": "choices.0.message.content"},
}


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("UNIT_TEST_KEY", KEY)


# --- settings

def test_the_defaults_are_how_apps_were_always_called():
    for profile in (None, {}, {"http": None}, {"http": {}}, {"forbidden": ["x"]}):
        own = connection({"profile": profile})
        assert own == Connection()
    assert (own.body, own.request, own.response) == (
        None, {"message": "message", "language": "language"}, {"reply": "reply", "debug": "debug"})
    assert (own.key_header, own.key_prefix, own.headers) == ("Authorization", "Bearer", {})
    assert (own.max_parallel, own.requests_per_minute, own.timeout_s) == (4, None, 30)


def test_a_template_is_filled_in_one_pass():
    body = {"a": [1, None, True, {"b": "Q: {{question}} ({{ language }})"}], "n": 0.2}
    tricky = 'He said "no"\n{{language}} {{question}} \\ ரிட்டர்ன்'
    assert filled(body, {"message": tricky, "language": "ta"}) == {
        "a": [1, None, True, {"b": f"Q: {tricky} (ta)"}], "n": 0.2}
    assert filled("{{question}}|{{language}}", {"message": "hi"}) == "hi|"


@pytest.mark.parametrize("wrong", [
    {"body": {"q": "no placeholder"}},
    {"body": {"q": "{{question}}", "k": "{{api_key}}"}},
    {"body": {"q": "{{question}}" + "x" * 20_000}},
    {"body": ["{{question}}"]},
    {"request": {"language": "lang"}},
    {"request": {"message": "q", "user": "u"}},
    {"response": {"answer": "text"}},
    {"response": {"reply": ""}},
    {"key_header": "two words"},
    {"key_header": "Host"},
    {"key_prefix": "Bearer\r\nX-Evil: 1"},
    {"headers": {"X-Note": "line\nbreak"}},
    {"headers": {"X-Note": "é"}},
    {"headers": {"Content-Length": "5"}},
    {"headers": {"X-A": "1", "x-a": "2"}},
    {"headers": {"X-Tenant": "a"}, "key_header": "x-tenant"},
    {"max_parallel": 0}, {"max_parallel": 21},
    {"requests_per_minute": 0}, {"timeout_s": 0}, {"timeout_s": 601},
    {"health_url": "ftp://x"},
    {"api_key": "sk-secret-value"},
])
def test_wrong_settings_are_refused_without_repeating_them(wrong):
    with pytest.raises(ValueError) as refused:
        changed({}, wrong)
    text = str(refused.value)
    assert text and "sk-secret" not in text and "X-Evil" not in text


@pytest.mark.parametrize("name", [
    "Authorization", "X-Api-Key", "apikey", "Ocp-Apim-Subscription-Key", "X-Auth-Token", "Cookie",
    "Client-Secret", "x_password"])
def test_only_the_key_may_be_secret(name):
    with pytest.raises(ValueError, match="looks like a secret"):
        changed({}, {"headers": {name: "value"}, "key_header": "X-Mine"})


@pytest.mark.parametrize("name", ["anthropic-version", "X-Tenant", "X-Title", "OpenAI-Organization", "X-Monkey"])
def test_ordinary_headers_are_accepted(name):
    assert changed({}, {"headers": {name: "2024-01-01"}}) == {"headers": {name: "2024-01-01"}}


def test_a_change_keeps_the_other_settings_and_none_resets():
    stored = changed({}, {**OPENAI, "timeout_s": 60, "max_parallel": 2})
    assert stored["response"] == {"reply": "choices.0.message.content", "debug": "debug"}
    stored = changed(stored, {"timeout_s": None, "max_parallel": 3})
    assert stored["body"] == OPENAI["body"] and stored["max_parallel"] == 3
    assert "timeout_s" not in stored and Connection(**stored).timeout_s == 30


# --- the adapter

async def no_wait(_):
    return None


def adapter(handler, **settings):
    app = {"endpoint_url": "http://app.test/v1/chat", "auth_env_var": "UNIT_TEST_KEY",
           "profile": {"http": changed({}, settings)}}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "HttpChatAdapter", partial(
            HttpChatAdapter, transport=httpx.MockTransport(handler), sleep=no_wait))
        return runner.build_adapter(app)


def send(handler, **settings):
    return asyncio.run(adapter(handler, **settings).send(QUESTION))


def recorder(reply=None, status=200):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json=reply if reply is not None else {"reply": "ok"})

    return seen, handler


def test_an_openai_style_app():
    seen, handler = recorder({"choices": [{"message": {"role": "assistant", "content": "Hello!"}}]})
    assert send(handler, **OPENAI).text == "Hello!"
    assert json.loads(seen[0].content) == {
        "model": "m-1", "stream": False, "temperature": 0.2,
        "messages": [{"role": "system", "content": "Answer in en."}, {"role": "user", "content": "hi"}]}
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize("settings, header, value", [
    ({}, "Authorization", f"Bearer {KEY}"),
    ({"key_header": "x-api-key", "key_prefix": ""}, "x-api-key", KEY),
    ({"key_prefix": "Token"}, "Authorization", f"Token {KEY}"),
    ({"key_prefix": "key="}, "Authorization", f"key={KEY}"),
])
def test_how_the_key_is_sent(settings, header, value):
    seen, handler = recorder()
    assert send(handler, **settings).error is None
    assert [v for v in seen[0].headers.values() if KEY in v] == [value]
    assert seen[0].headers[header] == value


def test_extra_headers_go_everywhere_and_the_key_not_to_the_warm_up():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"reply": "ok"}) if len(seen) == 3 else httpx.Response(503)

    reply = send(handler, headers={"X-Tenant": "shop"}, key_header="x-api-key", key_prefix="",
                 health_url="http://app.test/up")
    assert (reply.text, reply.tries) == ("ok", 2)
    assert [r.method for r in seen] == ["POST", "GET", "POST"] and seen[1].url.path == "/up"
    assert [r.headers["x-tenant"] for r in seen] == ["shop"] * 3
    assert ["x-api-key" in r.headers for r in seen] == [True, False, True]


def test_any_success_status_is_a_reply():
    assert send(recorder(status=201)[1]).text == "ok"
    assert send(recorder(status=302)[1]).error == "HTTP 302"


@pytest.mark.parametrize("limit", [1, 3])
def test_parallel_requests_and_time_limit(limit):
    now, most = 0, 0

    async def handler(request):
        nonlocal now, most
        now, most = now + 1, max(most, now + 1)
        await asyncio.sleep(0.01)
        now -= 1
        return httpx.Response(200, json={"reply": "ok"})

    async def eight():
        built = adapter(handler, max_parallel=limit, timeout_s=45)
        await asyncio.gather(*(built.send(QUESTION) for _ in range(8)))
        return built.timeout_s

    assert asyncio.run(eight()) == 45 and most == limit


def test_every_request_is_announced_before_it_is_sent():
    seen, handler = recorder(status=429)
    announced = []

    async def before_request():
        assert len(seen) == len(announced)  # the one before it was sent, this one was not
        announced.append(1)

    built = adapter(handler)
    built.before_request = before_request
    assert asyncio.run(built.send(QUESTION)).tries == 4
    assert len(announced) == len(seen) == 5  # four tries and the warm-up


def test_nothing_is_sent_once_a_request_is_refused():
    seen, handler = recorder(status=503)

    async def twice():
        if len(seen) == 2:
            raise NotSent("used up")

    built = adapter(handler)
    built.before_request = twice
    with pytest.raises(NotSent):
        asyncio.run(built.send(QUESTION))
    assert len(seen) == 2


# --- the connection test

def check(handler, **settings):
    """The outcome, and how many requests the app got."""
    count = 0

    async def counting(request):
        nonlocal count
        count += 1
        outcome = handler(request)
        return await outcome if asyncio.iscoroutine(outcome) else outcome

    outcome = asyncio.run(try_out(adapter(counting, **settings), QUESTION))
    assert set(outcome) == {
        "ok", "problem", "message", "http_status", "latency_ms", "reply", "sources", "fields", "answer"}
    assert KEY not in json.dumps(outcome) and "UNIT_TEST_KEY" not in json.dumps(outcome)
    assert "app.test" not in json.dumps(outcome)
    return outcome, count


def answer(status=200, **kwargs):
    return lambda request: httpx.Response(status, **kwargs)


def broken(error, cause=None):
    def handler(request):
        raise error from cause

    return handler


def test_a_working_connection():
    outcome, count = check(answer(json={"reply": " Hello there "}))
    assert (outcome["ok"], outcome["problem"], outcome["reply"], count) == (True, None, " Hello there ", 1)
    assert outcome["message"].startswith("The connection works.") and outcome["http_status"] == 200


@pytest.mark.parametrize("handler, problem, says", [
    (answer(401, json={"error": "bad key"}), "wrong_key", "Authorization: Bearer <key>"),
    (answer(403), "wrong_key", "HTTP 403"),
    (answer(404), "wrong_address", "nothing at this path"),
    (answer(410), "wrong_address", "HTTP 410"),
    (answer(405), "wrong_address", "does not take messages"),
    (answer(308, headers={"location": "https://app.test/x"}), "wrong_address", "leads to another one"),
    (answer(text="<!DOCTYPE html><html><body>Hi</body></html>"), "wrong_address", "web page"),
    (broken(httpx.ConnectError("x"), socket.gaierror(11001, "x")), "wrong_address", "no server with this name"),
    (broken(httpx.ConnectError("x"), ssl.SSLCertVerificationError("x")), "wrong_address", "secure connection"),
    (broken(httpx.ConnectError("x")), "wrong_address", "Nothing answers"),
    (broken(httpx.ConnectTimeout("x")), "wrong_address", "could not be reached within 10 s"),
    (answer(429, headers={"retry-after": "60"}), "busy", "requests_per_minute"),
    (answer(503), "app_error", "HTTP 503"),
    (answer(422, json={"detail": "messages missing"}), "format_refused", "body template"),
    (broken(httpx.RemoteProtocolError("x")), "app_error", "closed the connection"),
    (broken(httpx.ReadTimeout("x")), "too_slow", "raise timeout_s"),
    (answer(text='data: {"delta": "He"}\n\ndata: [DONE]\n\n'), "streamed_reply", "piece by piece"),
    (answer(text='{"delta": "He"}\n{"delta": "llo"}\n'), "streamed_reply", "stream"),
    (answer(text="Hello!"), "not_json", "not with JSON"),
    (answer(json={"reply": "  "}), "empty_reply", "is empty"),
])
def test_each_problem_in_plain_words_after_one_message(handler, problem, says):
    outcome, count = check(handler)
    assert (outcome["ok"], outcome["problem"], count) == (False, problem, 1)
    assert says in outcome["message"] and outcome["reply"] is None


def test_the_apps_own_explanation_is_shown_but_not_after_a_refused_key():
    assert "messages missing" in check(answer(422, json={"detail": "messages missing"}))[0]["answer"]
    assert check(answer(401, json={"error": "bad key"}))[0]["answer"] is None


@pytest.mark.parametrize("handler, something", [
    (answer(500, text="Out of memory"), True), (answer(500), False), (answer(401, text="bad key"), False),
    (answer(text="Hello!"), True), (answer(text=""), False), (answer(json={"n": 1}), True),
    (answer(500, text=f"no such key: {KEY}"), False)])
def test_the_message_mentions_the_answer_only_if_there_is_one(handler, something):
    outcome, _ = check(handler)
    assert ("is in answer" in outcome["message"]) == bool(outcome["answer"]) == something


def test_a_missing_reply_field_lists_the_texts_that_are_there():
    reply = {"id": "a1", "choices": [{"message": {"role": "assistant", "content": "We are open until nine."}}],
             "usage": {"total": 12}}
    outcome, _ = check(answer(json=reply))
    assert outcome["problem"] == "reply_not_found"
    assert outcome["fields"] == ["choices.0.message.content", "choices.0.message.role", "id"]
    assert "choices.0.message.content" in outcome["message"]
    assert check(answer(json=reply), response={"reply": outcome["fields"][0]})[0]["ok"]
    assert "no other text" in check(answer(json={"n": 1}))[0]["message"]


def test_only_paths_that_can_be_used_are_listed():
    data = {"a.b": "not reachable", "a": {"c": "short"}, "list": ["one longer text"], "empty": " "}
    assert text_fields(data) == ["list.0", "a.c"]


def test_an_endless_stream_is_noticed_at_once():
    async def forever():
        while True:
            yield b"data: x\n\n"
            await asyncio.sleep(0.01)

    outcome, _ = check(lambda request: httpx.Response(
        200, headers={"content-type": "text/event-stream; charset=utf-8"}, content=forever()))
    assert outcome["problem"] == "streamed_reply" and outcome["latency_ms"] < 1000


def test_connecting_has_its_own_shorter_limit():
    limits = []

    def handler(request):
        limits.append(request.extensions["timeout"])
        return httpx.Response(200, json={"reply": "ok"})

    assert check(handler, timeout_s=300)[0]["ok"]
    assert (limits[0]["connect"], limits[0]["read"]) == (10, 300)


def test_the_time_limit_covers_the_whole_reply():
    async def slowly(request):
        await asyncio.sleep(5)

    outcome, count = check(slowly, timeout_s=1)
    assert (outcome["problem"], count) == ("too_slow", 1) and "within 1 s" in outcome["message"]


def test_without_a_key_nothing_is_sent(monkeypatch):
    monkeypatch.setenv("UNIT_TEST_KEY", "")
    outcome, count = check(answer(json={"reply": "ok"}))
    assert (outcome["problem"], count) == ("key_not_set", 0)


def test_a_key_that_cannot_be_sent(monkeypatch):
    monkeypatch.setenv("UNIT_TEST_KEY", "schlüssel-123")
    assert check(answer())[0]["problem"] == "wrong_key"


@pytest.mark.parametrize("echo", [KEY, KEY[:10], KEY[-9:], f"Incorrect key: {KEY[4:14]}..."])
def test_an_answer_with_a_part_of_the_key_is_not_shown(echo):
    for handler in (answer(400, json={"error": echo}), answer(json={"note": echo})):
        assert check(handler)[0]["answer"] is None
    shown = check(answer(json={"reply": f"your key is {KEY}"}))[0]["reply"]
    assert shown == "your key is [REDACTED]"


# --- the endpoints

@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def seen():
    return []


@pytest.fixture
def api(repo, seen):
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"reply": "ok"})

    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.MockTransport(handler))
    yield TestClient(platform_app)
    platform_app.dependency_overrides.clear()


def new_app(api, **fields):
    body = {"name": "shop", "endpoint_url": "https://bot.example/chat", "auth_env_var": "UNIT_TEST_KEY"}
    response = api.post("/apps", json={**body, **fields})
    assert response.status_code == 201, response.text
    return f"/apps/{response.json()['id']}/connection"


def test_the_settings_are_shown_without_address_or_key(api):
    path = new_app(api, profile={"http": {"health_url": "https://bot.example/up"}, "note": "n"})
    response = api.get(path)
    assert response.json() == {
        "body": None, "request": {"message": "message", "language": "language"},
        "response": {"reply": "reply", "debug": "debug"}, "key_header": "Authorization",
        "key_prefix": "Bearer", "headers": {}, "max_parallel": 4, "requests_per_minute": None,
        "timeout_s": 30.0, "stream_path": None, "stream_end": "marker", "key_is_set": True, "key_saved_at": None, "daily_limit": 100, "sent_today": 0, "left_today": 100}
    for private in ("bot.example", "UNIT_TEST_KEY", KEY, "health"):
        assert private not in response.text


def test_settings_can_be_changed_later(api, repo):
    path = new_app(api, profile={"forbidden": ["X-1"], "http": {"timeout_s": 60}})
    app = next(iter(repo.apps.values()))
    changed = api.post(path, json={
        **OPENAI, "daily_limit": 250, "endpoint_url": "https://other.example/v1/chat",
        "auth_env_var": "OTHER_TEST_KEY", "requests_per_minute": 5}).json()
    assert (changed["body"], changed["timeout_s"], changed["daily_limit"]) == (OPENAI["body"], 60, 250)
    assert changed["key_is_set"] is False  # the new variable is empty
    assert (app["endpoint_url"], app["auth_env_var"]) == ("https://other.example/v1/chat", "OTHER_TEST_KEY")
    assert app["profile"]["forbidden"] == ["X-1"]

    reset = api.post(path, json={"body": None, "timeout_s": None, "daily_limit": None}).json()
    assert (reset["body"], reset["timeout_s"], reset["daily_limit"]) == (None, 30, 100)
    assert reset["requests_per_minute"] == 5 and api.get(path).json() == reset
    assert api.post(path, json={}).json() == reset


@pytest.mark.parametrize("wrong", [
    {"timeout_s": 0}, {"speed": 5}, {"endpoint_url": None}, {"auth_env_var": None}, {"endpoint_url": "x"},
    {"auth_env_var": "DATABASE_URL"}, {"daily_limit": -1}, {"headers": {"X-Api-Key": "abc"}}])
def test_a_wrong_change_changes_nothing(api, repo, wrong):
    path = new_app(api, profile={"http": {"timeout_s": 60}})
    before = json.dumps(repo.apps, default=str)
    assert api.post(path, json={"max_parallel": 2, **wrong}).status_code == 422
    assert json.dumps(repo.apps, default=str) == before


def test_the_key_is_never_stored_in_the_settings(api, repo, monkeypatch):
    monkeypatch.setenv("OTHER_TEST_KEY", "another-key-456")
    path = new_app(api)
    both = {"auth_env_var": "OTHER_TEST_KEY", "headers": {"X-Note": "another-key-456"}}
    assert api.post(path, json=both).status_code == 422
    for settings in ({"headers": {"X-Note": f"a {KEY}"}}, {"key_prefix": KEY},
                     {"body": {"q": "{{question}}", "k": KEY}}):
        refused = api.post(path, json=settings)
        assert refused.status_code == 422 and KEY not in refused.text
        body = {"name": "b", "endpoint_url": "https://bot.example/c", "auth_env_var": "UNIT_TEST_KEY",
                "profile": {"http": settings}}
        assert api.post("/apps", json=body).status_code == 422
    assert KEY not in json.dumps(repo.apps, default=str) and len(repo.apps) == 1


def test_apps_with_wrong_settings_are_not_created(api, repo):
    body = {"name": "b", "endpoint_url": "https://bot.example/c", "auth_env_var": "UNIT_TEST_KEY"}
    for extra in ({"profile": {"http": {"timeout_s": 0}}}, {"profile": {"http": ["x"]}}, {"daily_limit": -1}):
        assert api.post("/apps", json={**body, **extra}).status_code == 422
    assert repo.apps == {}


def test_the_connection_test_sends_exactly_one_counted_message(api, seen):
    path = new_app(api, daily_limit=2)
    assert api.post(f"{path}/test").json()["ok"]
    assert json.loads(seen[0].content) == {"message": "Hello", "language": "en"}
    assert api.post(f"{path}/test", json={"message": "வணக்கம்", "language": "ta"}).json()["ok"]
    assert json.loads(seen[1].content) == {"message": "வணக்கம்", "language": "ta"}

    third = api.post(f"{path}/test").json()
    assert (third["ok"], third["problem"], len(seen)) == (False, "limit_reached", 2)
    assert "Nothing was sent: daily message limit reached: 2 of 2" in third["message"]
    assert api.get(path).json()["left_today"] == 0


def test_unknown_apps(api):
    missing = "/apps/00000000-0000-0000-0000-000000000000/connection"
    for response in (api.get(missing), api.post(missing, json={}), api.post(f"{missing}/test")):
        assert response.status_code == 404
