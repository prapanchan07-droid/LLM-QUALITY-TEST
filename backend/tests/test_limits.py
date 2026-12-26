"""How much of a reply is read, and what other users may send (T36)."""

import asyncio
import gzip
import json
import zlib

import httpx
import pytest

from app.adapters.connection_check import try_out
from app.adapters.http_chat import MAX_REPLY_BYTES, TOO_LARGE, HttpChatAdapter
from app.core.evaluator import score_rules
from app.judge.rules import classify_error, nothing_answered

PIECE = 64 * 1024


async def no_wait(seconds):
    return None


class Body(httpx.AsyncByteStream):
    """A reply that arrives piece by piece, and counts the pieces that were taken."""

    def __init__(self, pieces):
        self.pieces, self.taken, self.closed = pieces, 0, False

    async def __aiter__(self):
        for piece in self.pieces:
            self.taken += 1
            yield piece

    async def aclose(self):
        self.closed = True


class Streams(httpx.AsyncBaseTransport):
    def __init__(self, body, status=200, headers=None):
        self.body, self.status, self.headers, self.requests = body, status, headers or {}, []

    async def handle_async_request(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, headers=self.headers, stream=self.body)


def reply_of(size):
    """A correct JSON reply of exactly `size` bytes."""
    empty = len(json.dumps({"reply": ""}))
    return json.dumps({"reply": "a" * (size - empty)}).encode()


def pieces(data):
    return [data[i:i + PIECE] for i in range(0, len(data), PIECE)]


def adapter(transport, **kwargs):
    one = HttpChatAdapter("http://app.test/chat", "QE_API_KEY", transport=transport, sleep=no_wait, **kwargs)
    one.read_key = lambda: "k-123456789"
    return one


def ask(transport, **kwargs):
    return asyncio.run(adapter(transport, **kwargs).send({"message": "hello", "language": "en"}))


def test_a_reply_at_the_limit_is_read():
    reply = ask(Streams(Body(pieces(reply_of(MAX_REPLY_BYTES)))))
    assert reply.error is None and reply.text.startswith("aaaa")


def test_one_byte_more_is_an_error():
    reply = ask(Streams(Body(pieces(reply_of(MAX_REPLY_BYTES + 1)))))
    assert reply.error == TOO_LARGE and reply.text == "" and reply.raw == {}


def test_the_rest_of_an_endless_reply_is_not_read():
    body = Body(b"x" * PIECE for _ in range(100_000))  # over 6 GB
    reply = ask(Streams(body))
    assert reply.error == TOO_LARGE and body.closed
    assert body.taken == MAX_REPLY_BYTES // PIECE + 1


def test_a_packed_reply_is_counted_after_unpacking():
    packed = gzip.compress(reply_of(50 * MAX_REPLY_BYTES))
    assert len(packed) < MAX_REPLY_BYTES
    reply = ask(Streams(Body(pieces(packed)), headers={"content-encoding": "gzip"}))
    assert reply.error == TOO_LARGE


@pytest.mark.parametrize("encoding,pack", [("gzip", gzip.compress), ("deflate", zlib.compress)])
def test_a_small_packed_reply_is_read(encoding, pack):
    data = pack(json.dumps({"reply": "30 days"}).encode())
    reply = ask(Streams(Body([data[:5], data[5:]]), headers={"content-encoding": encoding}))
    assert (reply.error, reply.text) == (None, "30 days")


def test_an_encoding_that_cannot_be_checked_is_not_read():
    body = Body([b"x"])
    reply = ask(Streams(body, headers={"content-encoding": "br"}))
    assert reply.error == "request failed: DecodingError" and body.taken == 0


def test_the_app_is_asked_not_to_pack_its_reply():
    transport = Streams(Body([b'{"reply": "hi"}']))
    ask(transport)
    assert transport.requests[0].headers["accept-encoding"] == "identity"


@pytest.mark.parametrize("status,error", [(400, "HTTP 400"), (403, "HTTP 403"), (500, "HTTP 500")])
def test_an_oversized_error_keeps_its_status(status, error):
    body = Body(b"x" * PIECE for _ in range(100_000))
    reply = ask(Streams(body, status=status), max_retries=0)
    assert reply.error == error and reply.raw == {"body": ""}
    assert body.taken == MAX_REPLY_BYTES // PIECE + 1


def test_the_warm_up_does_not_read_the_reply():
    bodies = []

    class Waking(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            bodies.append(Body(b"x" * PIECE for _ in range(100_000)))
            if request.method == "POST" and len(bodies) > 1:
                return httpx.Response(200, json={"reply": "hi"})
            return httpx.Response(503, stream=bodies[-1])

    reply = ask(Waking())
    assert reply.text == "hi"
    assert bodies[1].taken == 0 and bodies[1].closed  # the warm-up


def test_the_connection_test_names_the_problem():
    transport = Streams(Body(b"x" * PIECE for _ in range(100_000)))
    found = asyncio.run(try_out(adapter(transport), {"message": "hi", "language": "en"}))
    assert (found["ok"], found["problem"], found["reply"]) == (False, "reply_too_large", None)
    assert transport.body.taken == MAX_REPLY_BYTES // PIECE + 1


def test_an_oversized_reply_is_scored_as_a_failure():
    assert classify_error(TOO_LARGE) == "oversized"
    case = {"expected": {"contains": ["30 days"]}}
    result = {"error": TOO_LARGE, "response": {"text": ""}, "latency_ms": 5}
    assert [(s.metric, s.passed) for s in score_rules(result, case)] == [("availability", False)]
    assert not nothing_answered(["HTTP 403", TOO_LARGE])
