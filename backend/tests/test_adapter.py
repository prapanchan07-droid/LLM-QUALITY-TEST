import asyncio

import httpx
import pytest

from app.adapters.http_chat import HttpChatAdapter

KEY = "unit-test-adapter-key-123"


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("UNIT_TEST_KEY", KEY)


def send(handler, **kwargs):
    async def no_wait(_):
        return None

    async def go():
        adapter = HttpChatAdapter(
            "http://app.test/chat", "UNIT_TEST_KEY",
            transport=httpx.MockTransport(handler), sleep=no_wait, **kwargs,
        )
        try:
            return await adapter.send({"message": "hi", "language": "en"})
        finally:
            await adapter.aclose()

    return asyncio.run(go())


def counting(status=None, error=None):
    calls = []

    def handler(request):
        calls.append(request)
        if error:
            raise error("boom " + request.headers["authorization"])
        return httpx.Response(status, json={"reply": "ok"})

    return handler, calls


@pytest.mark.parametrize("status, attempts", [(400, 1), (401, 1), (429, 1), (500, 3), (503, 3)])
def test_retries_5xx_but_not_4xx(status, attempts):
    handler, calls = counting(status)

    assert send(handler).error == f"HTTP {status}"
    assert len(calls) == attempts


def test_retries_connection_errors_without_leaking_the_key():
    handler, calls = counting(error=httpx.ConnectError)

    reply = send(handler)

    assert reply.error == "connection error: ConnectError"
    assert len(calls) == 3


def test_recovers_after_a_5xx():
    replies = [httpx.Response(502), httpx.Response(200, json={"reply": "ok"})]

    reply = send(lambda request: replies.pop(0))

    assert (reply.text, reply.error) == ("ok", None)


def test_custom_field_mapping():
    def handler(request):
        assert request.read() == b'{"prompt":"hi"}'
        return httpx.Response(200, json={"choices": [{"text": "yo"}], "meta": {"a": 1}})

    reply = send(
        handler,
        request_map={"message": "prompt"},
        response_map={"reply": "choices.0.text", "debug": "meta"},
    )

    assert (reply.text, reply.debug) == ("yo", {"a": 1})


def test_key_echoed_by_the_app_is_redacted():
    def handler(request):
        echo = request.headers["authorization"]
        return httpx.Response(200, json={"reply": echo, "debug": {echo: [echo]}})

    reply = send(handler)

    assert KEY not in repr(reply)
    assert "[REDACTED]" in reply.text


@pytest.mark.parametrize("name", ["DATABASE_URL", "GEMINI_API_KEY", "PATH", ""])
def test_only_test_keys_can_be_sent(name):
    with pytest.raises(ValueError):
        HttpChatAdapter("http://app.test/chat", name)
