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
            transport=httpx.MockTransport(handler), **{"sleep": no_wait, **kwargs},
        )
        try:
            return await adapter.send({"message": "hi", "language": "en"})
        finally:
            await adapter.aclose()

    return asyncio.run(go())


def counting(status=None, error=None, headers=None):
    """Returns a handler, the chat requests and the warm-up requests."""
    calls, warm_ups = [], []

    def handler(request):
        if request.method == "GET":
            warm_ups.append(request)
            return httpx.Response(200)
        calls.append(request)
        if error:
            raise error("boom " + request.headers["authorization"])
        return httpx.Response(status, json={"reply": "ok"}, headers=headers or {})

    return handler, calls, warm_ups


@pytest.mark.parametrize("status, attempts, warmed", [
    (400, 1, 0), (401, 1, 0), (500, 3, 0), (501, 3, 0),
    (429, 4, 1), (502, 4, 1), (503, 4, 1), (504, 4, 1),
])
def test_which_statuses_are_retried_and_warmed_up(status, attempts, warmed):
    handler, calls, warm_ups = counting(status)

    reply = send(handler)

    assert (reply.error, reply.tries) == (f"HTTP {status}", attempts)
    assert (len(calls), len(warm_ups)) == (attempts, warmed)


def test_the_warm_up_goes_to_health_without_the_key():
    handler, _, warm_ups = counting(503)

    send(handler)

    assert str(warm_ups[0].url) == "http://app.test/health"
    assert "authorization" not in warm_ups[0].headers


def test_a_configured_health_url_is_used_and_its_failure_ignored():
    seen = []

    def handler(request):
        if request.method == "GET":
            seen.append(str(request.url))
            raise httpx.ConnectError("asleep")
        return httpx.Response(200, json={"reply": "ok"}) if seen else httpx.Response(429)

    reply = send(handler, health_url="http://app.test/ping")

    assert (reply.text, reply.tries, seen) == ("ok", 2, ["http://app.test/ping"])


def test_retries_connection_errors_without_leaking_the_key():
    handler, calls, warm_ups = counting(error=httpx.ConnectError)

    reply = send(handler)

    assert reply.error == "connection error: ConnectError"
    assert (len(calls), len(warm_ups), reply.tries) == (4, 1, 4)


def test_timeouts_are_not_retried():
    handler, calls, warm_ups = counting(error=httpx.ReadTimeout)

    reply = send(handler)

    assert reply.error.startswith("timeout") and reply.tries == 1
    assert (len(calls), len(warm_ups)) == (1, 0)


def delays(status, retry_after=None):
    waited = []

    async def record(seconds):
        waited.append(seconds)

    headers = {"Retry-After": retry_after} if retry_after is not None else None
    send(counting(status, headers=headers)[0], sleep=record)
    return waited


def test_backoff_grows_with_jitter():
    first = delays(429)
    for waited, base in zip(first, (1, 2, 4)):
        assert base <= waited <= base * 1.5
    assert first != delays(429)


@pytest.mark.parametrize("header, expected", [
    ("7", [7, 7, 7]), ("600", [30, 30, 30]), ("Fri, 01 Jan 2100 00:00:00 GMT", [30, 30, 30]),
])
def test_retry_after_is_honoured_and_capped(header, expected):
    assert delays(429, header) == expected


@pytest.mark.parametrize("header", ["soon", "-5", "Mon, 01 Jan 2001 00:00:00 GMT"])
def test_an_unusable_retry_after_falls_back_to_backoff(header):
    assert 1 <= delays(503, header)[0] <= 1.5


def test_recovers_after_a_5xx():
    replies = [httpx.Response(502), httpx.Response(200), httpx.Response(200, json={"reply": "ok"})]

    reply = send(lambda request: replies.pop(0))  # POST, warm-up GET, POST

    assert (reply.text, reply.error, reply.tries) == ("ok", None, 2)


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
