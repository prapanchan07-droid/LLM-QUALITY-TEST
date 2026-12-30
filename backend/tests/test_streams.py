"""Replies that are streamed (T48)."""

import asyncio
import json

import httpx
import pytest

from app.adapters.connection_check import try_out
from app.adapters.http_chat import MAX_REPLY_BYTES, MAX_STREAM_BYTES, HttpChatAdapter, lookup
from app.adapters.settings import Connection, changed
from app.core.run_settings import differences, snapshot
from app.core.runner import build_adapter
from app.judge.rules import classify_error

OPENAI = "choices.0.delta.content"


@pytest.fixture(autouse=True)
def app_key(monkeypatch):
    monkeypatch.setenv("CHAT_APP_TEST_KEY", "test-key-1")


def sse(*events, done=True) -> str:
    lines = [f"data: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events]
    return "".join(lines) + ("data: [DONE]\n\n" if done else "")


def delta(text=None, **more) -> dict:
    return {"choices": [{"delta": {} if text is None else {"content": text}, **more}]}


def adapter(body: str, path: str | None = OPENAI, status: int = 200, **kwargs) -> HttpChatAdapter:
    def answer(request):
        return httpx.Response(status, content=body.encode(), headers={"content-type": "text/event-stream"})

    return HttpChatAdapter("http://localhost/chat", "CHAT_APP_TEST_KEY", stream_path=path,
                           transport=httpx.MockTransport(answer), max_retries=0, **kwargs)


def ask(body: str, **kwargs):
    return asyncio.run(adapter(body, **kwargs).send({"message": "Hello"}))


def test_the_pieces_are_joined():
    reply = ask(sse(delta(""), delta("30 "), delta("days"), delta(finish_reason="stop")))
    assert (reply.text, reply.error) == ("30 days", None)
    assert reply.raw["stream_events"] == 4


@pytest.mark.parametrize("body, path", [
    (sse(delta("ஆம், "), delta("हाँ"), done=True), OPENAI),
    (sse(delta("ஆம், "), delta("हाँ", finish_reason="stop"), done=False), OPENAI),
    ('event: a\ndata: {"delta": {"text": "ஆம், "}}\n\nevent: a\ndata: {"delta": {"text": "हाँ"}}\n\n'
     'event: message_stop\ndata: {"type": "message_stop"}\n\n', "delta.text"),
    ('{"message": {"content": "ஆம், "}}\n{"message": {"content": "हाँ"}, "done": true}\n', "message.content"),
    (': ping\r\n\r\ndata: {"t":\r\ndata: "ஆம், हाँ"}\r\n\r\ndata: [DONE]\r\n\r\n', "t"),
])
def test_the_usual_forms_of_a_stream(body, path):
    reply = ask(body, path=path)
    assert (reply.text, reply.error) == ("ஆம், हाँ", None)


@pytest.mark.parametrize("body, error, kind", [
    (sse(delta("30 "), done=False), "stream ended early", "infra_error"),
    ("", "stream ended early", "infra_error"),
    (sse(delta("30 "), {"error": {"message": "overloaded"}}), "the stream reported an error", "infra_error"),
    (sse(delta("30 "), {"type": "error"}), "the stream reported an error", "infra_error"),
    ("data: not json\n\ndata: [DONE]\n\n", "stream could not be read", "infra_error"),
    (sse({"text": "30 days"}), "reply field missing in the stream", "config_error"),
])
def test_a_stream_that_is_not_whole_is_never_a_reply(body, error, kind):
    reply = ask(body)
    assert (reply.text, reply.error) == ("", error)
    assert classify_error(reply.error) == kind


def test_a_stream_without_an_end_marker_can_be_allowed():
    body = sse(delta("30 "), delta("days"), done=False)
    assert ask(body, stream_end="close").text == "30 days"


def test_the_other_fields_of_the_events_are_kept():
    body = sse({"debug": {"retrieved_chunks": ["Returns: 30 days."]}, **delta("30 ")},
               {"debug": None, **delta("days", finish_reason="stop")})
    reply = ask(body)
    assert reply.debug == {"retrieved_chunks": ["Returns: 30 days."]}
    assert lookup(reply.raw, "debug.retrieved_chunks.0") == "Returns: 30 days."


def test_the_key_is_removed_even_when_it_arrives_in_pieces():
    reply = ask(sse(delta("test-"), delta("key-1")))
    assert reply.text == "[REDACTED]"


def test_a_stream_and_its_text_have_a_limit():
    long_text = sse(delta("a" * (MAX_REPLY_BYTES + 1)))
    assert classify_error(ask(long_text).error) == "oversized"
    endless = sse({"pad": "x" * MAX_STREAM_BYTES, **delta("a")})
    assert classify_error(ask(endless).error) == "oversized"
    # More bytes than a plain reply may have, but little text.
    wordy = sse(*[{"pad": "x" * 1000, **delta("a")}] * 1500)
    assert ask(wordy).text == "a" * 1500


def test_an_error_status_is_handled_as_before():
    reply = ask('{"error": "no"}', status=400)
    assert reply.error == "HTTP 400"


def test_without_the_setting_a_stream_is_not_read_as_a_reply():
    reply = ask(sse(delta("30 days")), path=None)
    assert reply.error == "reply field missing in response"


def tried(body: str, **kwargs) -> dict:
    return asyncio.run(try_out(adapter(body, **kwargs), {"message": "Hello"}))


def test_the_connection_test_reads_a_stream():
    works = tried(sse(delta("Hi "), delta("there")))
    assert works["ok"] and works["reply"] == "Hi there"
    wrong_path = tried(sse(delta("Hi")), path="delta.text")
    assert wrong_path["problem"] == "reply_not_found" and OPENAI in wrong_path["fields"]
    cut = tried(sse(delta("Hi"), done=False))
    assert cut["problem"] == "bad_stream" and "stream_end" in cut["message"]
    unset = tried(sse(delta("Hi")), path=None)
    assert unset["problem"] == "streamed_reply" and "stream_path" in unset["message"]


def test_the_settings():
    assert Connection().stream_path is None and Connection().stream_end == "marker"
    assert changed(None, {"stream_path": OPENAI}) == {"stream_path": OPENAI}
    assert changed({"stream_path": OPENAI}, {"stream_path": None}) == {}
    with pytest.raises(ValueError):
        changed(None, {"stream_end": "never"})
    app = {"endpoint_url": "http://localhost/chat", "auth_env_var": "CHAT_APP_TEST_KEY",
           "profile": {"http": {"stream_path": OPENAI, "stream_end": "close"}}}
    built = build_adapter(app)
    assert (built.stream_path, built.stream_end) == (OPENAI, "close")


def test_only_a_stream_is_listed_in_the_settings_of_a_run():
    app = {"endpoint_url": "http://localhost/chat", "profile": None}
    plain = snapshot(app, None)
    assert "stream_path" not in plain and "stream_end" not in plain
    streamed = snapshot({**app, "profile": {"http": {"stream_path": OPENAI}}}, None)
    assert [d["setting"] for d in differences(plain, streamed)] == ["stream_path", "stream_end"]


# What a difficult chatbot showed (T76).

@pytest.mark.parametrize("body, path", [
    ("\ufeff" + sse(delta("30 "), delta("days")), OPENAI),
    ("\ufeff" + '{"message": {"content": "30 days"}, "done": true}\n', "message.content"),
])
def test_a_byte_order_mark_at_the_start_is_left_out(body, path):
    reply = ask(body, path=path)

    assert (reply.text, reply.error) == ("30 days", None)


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85"], ids=["2028", "2029", "85"])
def test_a_reply_may_hold_a_character_that_only_python_calls_a_line_end(separator):
    reply = ask(sse(delta("30 days." + separator), delta("Keep the bill.")))

    assert (reply.text, reply.error) == (f"30 days.{separator}Keep the bill.", None)


@pytest.mark.parametrize("start", ["\ufeff", ": keepalive\n\n"], ids=["mark", "comment"])
def test_the_connection_test_knows_such_a_stream(start):
    """Also when the app does not call it a stream."""
    def answer(request):
        return httpx.Response(200, content=(start + sse(delta("30 days"))).encode(),
                              headers={"content-type": "application/json"})

    unlabelled = HttpChatAdapter("http://localhost/chat", "CHAT_APP_TEST_KEY",
                                 transport=httpx.MockTransport(answer))
    tried = asyncio.run(try_out(unlabelled, {"message": "Hello"}))

    assert not tried["ok"] and "stream_path" in tried["message"], tried


def half_then_whole(failures: int):
    asked = []

    def answer(request):
        asked.append(request.method)
        whole = request.method == "POST" and asked.count("POST") > failures
        return httpx.Response(200, content=sse(delta("30 days"), done=whole).encode())

    async def no_wait(seconds):
        pass

    made = HttpChatAdapter("http://localhost/chat", "CHAT_APP_TEST_KEY", stream_path=OPENAI,
                           transport=httpx.MockTransport(answer), sleep=no_wait)
    return asyncio.run(made.send({"message": "Hello"})), asked.count("POST")


@pytest.mark.parametrize("failures, error, asked", [
    (1, None, 2), (2, None, 3), (9, "stream ended early", 3)])
def test_a_stream_that_stops_half_way_gets_two_more_tries(failures, error, asked):
    reply, requests = half_then_whole(failures)

    assert (reply.error, requests) == (error, asked)
