"""How much of a reply is read, and what other users may send (T36)."""

import asyncio
import gzip
import json
import uuid
import zlib

import httpx
import pytest

from app.adapters.base import NotSent
from app.adapters.connection_check import try_out
from app.adapters.http_chat import MAX_REPLY_BYTES, TOO_LARGE, HttpChatAdapter
from app.core.allowance import USER_DAILY_LIMIT, Allowance, limits
from app.core.evaluator import score_rules
from app.core.repository import TooManyGenerations, TooManyRuns
from app.core.runner import create_run
from app.generator.build import Options, create_suite_shell
from app.judge.rules import classify_error, nothing_answered
from test_access import ANNA, OWNER, as_admin, as_user, repo, sign_in  # noqa: F401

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


# What a user who is not the operator may send.

def of_anna(repo, **kwargs):
    return repo.create_app("app", "https://annas.example.com/chat", None, {}, owner_id=ANNA, **kwargs)


def claim(repo, app_id, wanted):
    """What a job sends, and why the rest is not sent."""
    async def work():
        allowance, taken = Allowance(repo, repo.get_app(app_id), sleep=no_wait), 0
        try:
            for _ in range(wanted):
                await allowance.take()
                taken += 1
        except NotSent as exc:
            return taken, str(exc)
        return taken, None

    return asyncio.run(work())


def test_the_limit_of_an_app_that_names_none(sign_in, repo):
    hers, mine = of_anna(repo), repo.create_app("mine", "https://m.example.com", "QE_API_KEY", {}, owner_id=OWNER)
    assert limits(repo, repo.get_app(hers))["daily_limit"] == USER_DAILY_LIMIT == 2000
    assert limits(repo, repo.get_app(mine))["daily_limit"] == 100  # the operator's stays as it was


def test_a_stored_limit_above_the_cap_does_not_count(sign_in, repo):
    app = of_anna(repo, daily_limit=1_000_000)
    assert limits(repo, repo.get_app(app))["daily_limit"] == USER_DAILY_LIMIT
    taken, why = claim(repo, app, USER_DAILY_LIMIT + 1)
    assert taken == USER_DAILY_LIMIT and "All your apps together" in why


def test_a_second_app_does_not_give_more(sign_in, repo):
    first, second = of_anna(repo), of_anna(repo)
    repo.add_messages(first, USER_DAILY_LIMIT - 3)
    assert limits(repo, repo.get_app(second))["left_today"] == 3
    assert claim(repo, second, 10)[0] == 3
    assert claim(repo, first, 1)[0] == 0
    assert claim(repo, of_anna(repo), 1)[0] == 0  # nor does a new one


def test_the_cap_on_saving(sign_in, repo, monkeypatch):
    monkeypatch.setattr("app.api.routes.check_public_url", lambda url: None)
    body = {"name": "x", "endpoint_url": "https://x.example.com/chat", "daily_limit": USER_DAILY_LIMIT + 1}
    refused = as_user(ANNA).post("/apps", json=body)
    assert refused.status_code == 422 and "2000" in refused.json()["detail"]
    app = as_user(ANNA).post("/apps", json={**body, "daily_limit": 2000}).json()["id"]
    url = f"/apps/{app}/connection"
    assert as_user(ANNA).post(url, json={"daily_limit": 2001}).status_code == 422
    assert as_user(ANNA).post(url, json={"daily_limit": 5}).status_code == 200
    mine = {**body, "auth_env_var": "QE_API_KEY"}
    assert as_admin().post("/apps", json=mine).status_code == 201


def a_suite(repo, app_id):
    version = repo.create_version(app_id, str(uuid.uuid4()), None)
    case = {"category": "facts", "input": {"message": "q"}, "expected": {}, "excluded": False}
    return version, repo.create_suite(app_id, "s", "p", [case])


def test_two_runs_at_once_over_all_apps(sign_in, repo):
    # The runs are not executed, so they stay pending.
    one, two = a_suite(repo, of_anna(repo)), a_suite(repo, of_anna(repo))
    first = create_run(repo, *one)
    create_run(repo, *two)
    for version, suite in (one, two):
        with pytest.raises(TooManyRuns):
            create_run(repo, version, suite)
    answer = as_user(ANNA).post("/runs", json={"app_version_id": one[0], "suite_id": one[1]})
    assert answer.status_code == 429 and "2 runs going" in answer.json()["detail"]

    repo.set_run_status(first, "completed")
    third = create_run(repo, *two)
    answer = as_user(ANNA).post(f"/runs/{first}/continue")
    assert answer.status_code == 429
    assert repo.get_run(first)["status"] == "completed"  # nothing was changed
    repo.set_run_status(third, "completed")
    assert as_user(ANNA).post(f"/runs/{first}/continue").status_code == 202


def test_the_operator_may_start_more(sign_in, repo):
    app = repo.create_app("mine", "https://m.example.com", "QE_API_KEY", {}, owner_id=OWNER)
    version, suite = a_suite(repo, app)
    for _ in range(5):
        create_run(repo, version, suite)


def shell(repo, app_id):
    """A suite that stays "running", as nothing fills it."""
    return create_suite_shell(repo, app_id, None, Options(seed_text="Q: a?\nA: 1.", use_llm=False))


def test_one_suite_is_made_at_a_time_over_all_apps(sign_in, repo, monkeypatch):
    one, two = of_anna(repo), of_anna(repo)
    first = shell(repo, one)
    for app in (one, two):
        with pytest.raises(TooManyGenerations):
            shell(repo, app)
    refused = as_user(ANNA).post(f"/apps/{two}/generate-suite", json={"seed_text": "Q: a?\nA: 1."})
    assert refused.status_code == 429 and "1 test suite being made" in refused.json()["detail"]
    assert len(repo.suites) == 1  # a refused request leaves nothing behind

    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr("app.api.routes.fill_in_background", nothing)
    for status in ("done", "failed"):  # either way it is over
        repo.set_suite_generation(first, status)
        first = shell(repo, two)
    repo.set_suite_generation(first, "done")
    assert as_user(ANNA).post(f"/apps/{two}/generate-suite", json={"seed_text": "Q: a?\nA: 1."}).status_code == 202


def test_the_operator_may_make_several_suites(sign_in, repo):
    hers = of_anna(repo)
    shell(repo, hers)
    mine = repo.create_app("mine", "https://m.example.com", "QE_API_KEY", {}, owner_id=OWNER)
    for _ in range(3):  # hers do not count against the operator, and there is no cap
        shell(repo, mine)
