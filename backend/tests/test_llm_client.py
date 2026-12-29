"""FakeProvider and a fake clock: no real waiting. Only the last tests use HTTP, on this machine."""

import json
import threading
import time
from dataclasses import replace

import pytest

from app.config import get_settings
from app.core import providers
from app.core.llm_client import (
    CONFIG_PATH,
    AllProvidersFailed,
    Budget,
    BudgetExceeded,
    InvalidJSON,
    LLMClient,
    NotCached,
    TokenLimiter,
    build_client,
)
from app.core.providers import FakeProvider, ProviderError, Request

SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}},
    "required": ["score"],
}
limited = FakeProvider.rate_limited


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make(tmp_path, clock):
    def _make(*providers, per_run=100, per_day=100, **kwargs):
        budget = Budget(tmp_path / "budget.sqlite", per_run, per_day)
        return LLMClient(
            list(providers), budget, tmp_path / "cache",
            clock=clock, sleep=clock.sleep, **kwargs,
        )

    return _make


def test_returns_text_and_metadata(make):
    fake = FakeProvider(["hello"])

    result = make(fake).complete("hi", system="s", purpose="generate", seed=7)

    assert (result.text, result.data, result.provider) == ("hello", None, "fake")
    assert (result.model, result.cached, result.input_tokens) == ("fake-generate", False, 1)
    assert (fake.calls[0].system, fake.calls[0].seed, fake.calls[0].temperature) == ("s", 7, 0.7)


def test_429_backs_off_then_falls_through(make, clock):
    first = FakeProvider([limited(), limited(), limited()], name="first")
    second = FakeProvider(["ok"], name="second")

    result = make(first, second).complete("hi")

    assert result.provider == "second"
    assert (len(first.calls), len(second.calls)) == (3, 1)
    assert clock.sleeps == [1.0, 2.0]


def test_retry_after_is_respected(make, clock):
    fake = FakeProvider([limited(retry_after=12), "ok"])

    assert make(fake).complete("hi").text == "ok"
    assert clock.sleeps == [12]


def test_long_retry_after_or_fatal_error_skips_waiting(make, clock):
    slow = FakeProvider([limited(retry_after=3600)], name="slow")
    bad_key = FakeProvider([ProviderError("HTTP 401", retryable=False)], name="bad")
    good = FakeProvider(["ok"], name="good")

    assert make(slow, bad_key, good).complete("hi").provider == "good"
    assert clock.sleeps == []


def test_all_providers_failing_raises(make):
    fake = FakeProvider([ProviderError("HTTP 400", retryable=False)])

    with pytest.raises(AllProvidersFailed, match="HTTP 400"):
        make(fake).complete("hi")


def test_cache_hit_makes_no_provider_call(make):
    fake = FakeProvider(['{"score": 4}'])
    first = make(fake).complete("hi", json_schema=SCHEMA)
    other = FakeProvider()  # the same provider in a new client, with no reply left

    second = make(other).complete("hi", json_schema=SCHEMA)

    assert other.calls == []
    assert second.cached and second.data == first.data == {"score": 4}
    assert second.provider == "fake"


def test_cached_only_sends_nothing(make):
    fake = FakeProvider(["a"])
    client = make(fake)

    with pytest.raises(NotCached):
        client.complete("hi", cached_only=True)
    assert fake.calls == []
    client.complete("hi")
    assert client.complete("hi", cached_only=True).text == "a"


def test_cache_key_covers_system_schema_and_seed(make):
    fake = FakeProvider(["a", "b", '{"score": 1}', "d"])
    client = make(fake)

    client.complete("hi")
    client.complete("hi", system="s")
    client.complete("hi", json_schema=SCHEMA)
    client.complete("hi", seed=1)

    assert len(fake.calls) == 4


def test_run_budget_raises(make):
    fake = FakeProvider(["a", "b"])
    client = make(fake, per_run=1)
    client.complete("one")

    with pytest.raises(BudgetExceeded, match="run budget"):
        client.complete("two")
    assert len(fake.calls) == 1
    client.budget.reset_run()
    assert client.complete("two").text == "b"


def test_daily_budget_persists_across_clients(make):
    make(FakeProvider(["a"]), per_day=1).complete("one")
    fake = FakeProvider(["b"])

    with pytest.raises(BudgetExceeded, match="daily budget"):
        make(fake, per_day=1).complete("two")
    assert fake.calls == []


def test_retries_count_against_the_budget(make):
    fake = FakeProvider([limited(), "ok"])

    with pytest.raises(BudgetExceeded):
        make(fake, per_run=1).complete("hi")
    assert len(fake.calls) == 1


def test_provider_daily_cap_falls_through(make):
    first = FakeProvider(["a"], name="first", requests_per_day=1)
    second = FakeProvider(["b"], name="second")
    client = make(first, second)

    assert client.complete("one").provider == "first"
    assert client.complete("two").provider == "second"


def test_rate_limiter_waits(make, clock):
    client = make(FakeProvider(["a", "b", "c"], requests_per_minute=2))

    for prompt in ("1", "2", "3"):
        client.complete(prompt)

    assert clock.sleeps == [60]


@pytest.mark.parametrize("bad", ["not json", '{"score": "high"}'])
def test_invalid_json_is_retried_once(make, bad):
    fake = FakeProvider([bad, '```json\n{"score": 3}\n```'])

    assert make(fake).complete("hi", json_schema=SCHEMA).data == {"score": 3}
    assert len(fake.calls) == 2


def test_invalid_json_twice_raises_and_is_not_cached(make, tmp_path):
    fake = FakeProvider(["no", "still no"])

    with pytest.raises(InvalidJSON):
        make(fake).complete("hi", json_schema=SCHEMA)
    assert len(fake.calls) == 2
    assert list((tmp_path / "cache").glob("*.json")) == []


# --- providers per purpose (T06d)

def test_each_purpose_has_its_own_providers(make):
    gemini, groq = FakeProvider(["g1", "g2"], "gemini"), FakeProvider(["q1"], "groq")
    client = make(gemini, groq, order={"judge": ["gemini", "groq"], "generate": ["groq"]})

    assert client.complete("a", purpose="judge").provider == "gemini"
    assert client.complete("b", purpose="generate").provider == "groq"
    # Generation gives up rather than spend the judge's quota.
    groq.replies = [ProviderError("groq: HTTP 401", retryable=False)]
    with pytest.raises(AllProvidersFailed):
        client.complete("c", purpose="generate")
    assert len(gemini.calls) == 1


def test_the_order_decides_not_the_list_of_providers(make):
    gemini, groq = FakeProvider(["g"], "gemini"), FakeProvider(["q"], "groq")
    client = make(gemini, groq, order={"generate": ["groq", "gemini"]})
    assert client.complete("a", purpose="generate").provider == "groq"
    # The calibration keeps one judge by leaving only Gemini in the list.
    client.providers = [gemini]
    assert client.complete("b", purpose="generate").provider == "gemini"


def test_a_cached_reply_counts_only_while_its_provider_serves_the_purpose(make):
    gemini, groq = FakeProvider(["g"], "gemini"), FakeProvider(["q"], "groq")
    make(gemini, groq, order={"judge": ["groq"]}).complete("a")
    client = make(gemini, groq, order={"judge": ["gemini"]})

    first, second = client.complete("a"), client.complete("a")

    assert (first.provider, first.cached) == ("gemini", False)
    assert (second.provider, second.cached) == ("gemini", True)


def config(tmp_path, change=lambda text: text):
    path = tmp_path / "models.yaml"
    path.write_text(change(CONFIG_PATH.read_text(encoding="utf-8")), encoding="utf-8")
    return build_client(path, tmp_path / "cache")


def test_the_judge_uses_only_gemini_and_generation_never_does(tmp_path):
    client = config(tmp_path)
    names = lambda purpose: [p.name for p in client._providers_for(purpose)]
    assert names("judge") == ["gemini"]
    assert names("generate") == ["groq", "openrouter"]


def test_a_misspelt_provider_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="grok"):
        config(tmp_path, lambda text: text.replace("[groq, openrouter]", "[grok]"))


# --- real HTTP, against a server on this machine

@pytest.fixture
def groq(monkeypatch):
    """A Groq provider whose server sends (status, parts of the body) for each request."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    answers = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            status, parts = answers.pop(0)
            self.send_response(status)
            self.end_headers()
            try:
                for part in parts:
                    self.wfile.write(part)
                    self.wfile.flush()
            except OSError:
                pass  # the client gave up

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(providers.GroqProvider, "url", f"http://127.0.0.1:{server.server_port}/")
    provider = providers.GroqProvider({"judge": "m", "generate": "m"}, 1000, api_key="k-secret")
    provider.answers = answers
    yield provider
    server.shutdown()
    server.server_close()


GOOD = json.dumps({"choices": [{"message": {"content": '{"ok": 1}'}}], "model": "m",
                   "usage": {"prompt_tokens": 3, "completion_tokens": 4}}).encode()


def test_an_answer_over_http(groq):
    groq.answers.append((200, [b"  \n", GOOD[:20], GOOD[20:]]))  # blanks first, as OpenRouter does
    reply = groq.generate(Request("p", "m", json_schema={"type": "object"}))
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"ok": 1}', 3, 4)


def test_signs_of_life_do_not_keep_a_request_open(groq, monkeypatch):
    monkeypatch.setattr(providers, "TIMEOUT_S", 0.3)

    def blanks():
        for _ in range(200):  # long enough
            time.sleep(0.02)
            yield b" "

    groq.answers.append((200, blanks()))
    started = time.monotonic()
    with pytest.raises(ProviderError, match="no answer within") as failure:
        groq.generate(Request("p", "m"))
    assert time.monotonic() - started < 3 and not failure.value.retryable


@pytest.mark.parametrize("body, status, retryable", [
    (b'{"error": {"code": "json_validate_failed", "failed_generation": "k-secret text"}}', 400, True),
    (b'{"error": {"code": "context_length_exceeded"}}', 400, False),
    (b'{"error": "text"}', 400, False), (b"[]", 400, False), (b"<html>", 400, False), (b"<html>", 502, True),
])
def test_only_broken_json_of_the_model_is_tried_again(groq, body, status, retryable):
    groq.answers.append((status, [body]))
    with pytest.raises(ProviderError) as failure:
        groq.generate(Request("p", "m"))
    assert failure.value.retryable is retryable
    assert f"HTTP {status}" in str(failure.value) and "secret" not in str(failure.value)


# --- tokens per minute

def test_requests_wait_for_free_tokens(clock):
    limiter = TokenLimiter(6000, clock, clock.sleep)  # 100 a second
    limiter.acquire(5000)
    limiter.spent(4000)
    limiter.acquire(2000)  # 4000 + 2000 fit
    assert clock.sleeps == []
    limiter.spent(2000)
    limiter.acquire(3000)  # 3000 have to run out first
    assert clock.sleeps == [30]
    limiter.spent(3000)
    limiter.acquire(9000)  # more than a minute allows: wait until nothing counts
    assert clock.sleeps == [30, 60]


def test_an_answer_uses_up_tokens(make, clock):
    fake = FakeProvider(["one", "two", "three"], tokens_per_minute=6000)
    generate, used = fake.generate, iter((5900, None, None))
    fake.generate = lambda request: replace(generate(request), input_tokens=0, output_tokens=next(used))
    client = make(fake)
    client.complete("a")
    assert clock.sleeps == []
    client.complete("b")
    booked = fake.calls[1].prompt_tokens + 3000
    assert clock.sleeps == [pytest.approx((5900 + booked - 6000) / 100)]
    client.complete("c")  # the second reply did not say what it used, so what was booked counts
    assert clock.sleeps[1:] == [pytest.approx(booked / 100)]


def test_the_temperature_can_be_given(make):
    fake = FakeProvider(["a", "b", "c"])
    client = make(fake)
    for number, temperature in enumerate((None, 0.2, 0.0)):
        client.complete(str(number), purpose="generate", temperature=temperature)
    assert [request.temperature for request in fake.calls] == [0.7, 0.2, 0.0]


def test_what_groq_is_told():
    groq = providers.GroqProvider({}, 10, tokens_per_minute=8000, max_output_tokens=6000)
    assert groq.options(Request("p", "openai/gpt-oss-120b", effort="low")) == {
        "max_completion_tokens": 6000, "reasoning_effort": "low"}
    assert groq.options(Request("p", "qwen/qwen3.8-27b", effort="low")) == {"max_completion_tokens": 6000}
    assert "reasoning_effort" not in groq.options(Request("p", "openai/gpt-oss-120b"))
    # A long prompt leaves less room for the answer.
    for size, most in ((9000, 5000), (30_000, 500)):
        assert groq.options(Request("p" * size, "m"))["max_completion_tokens"] == pytest.approx(most, abs=2)


def test_after_broken_json_the_model_thinks_less_and_its_tokens_count(make, clock):
    """An answer that was cut off has used all of its tokens for nothing."""
    broken = ProviderError("fake: HTTP 400 (the model wrote broken JSON)", broken=True)
    fake = FakeProvider([broken, '{"score": 1}'], tokens_per_minute=6000)
    fake.max_output_tokens = 5000
    assert make(fake).complete("p", json_schema=SCHEMA, effort="medium").data == {"score": 1}
    assert [request.effort for request in fake.calls] == ["medium", "low"]
    booked = fake.calls[0].prompt_tokens + fake.output_tokens(fake.calls[0])
    # The second request waits until there is room for both.
    assert sum(clock.sleeps) == pytest.approx((2 * booked - 6000) / 100)


def test_another_failure_changes_nothing(make):
    fake = FakeProvider([limited(1), "ok"], tokens_per_minute=6000)
    make(fake).complete("p", effort="medium")
    assert [request.effort for request in fake.calls] == ["medium", "medium"]


# --- NVIDIA: off without a key, and only when a caller names it (N2) ---

OK_SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "integer"}}}


def nvidia(tmp_path, monkeypatch, key="nvapi-made-up", change=lambda text: text):
    """The client of models.yaml with a made-up key, and the requests that leave it."""
    monkeypatch.setenv("NVIDIA_API_KEY", key)
    get_settings.cache_clear()
    sent = []

    def post(name, url, headers, body):
        sent.append((name, url, headers, body))
        return {"choices": [{"message": {"content": '{"ok": 1}'}}]}

    monkeypatch.setattr(providers, "_post", post)
    try:
        return config(tmp_path, change), sent
    finally:
        get_settings.cache_clear()


def test_nvidia_is_in_no_order(tmp_path, monkeypatch):
    client, _ = nvidia(tmp_path, monkeypatch)
    for purpose in ("judge", "generate"):
        assert "nvidia" not in [p.name for p in client._providers_for(purpose)]



def test_nvidia_stays_unused_also_when_it_is_put_into_an_order(tmp_path, monkeypatch):
    client, _ = nvidia(tmp_path, monkeypatch,
                       change=lambda text: text.replace("[groq, openrouter]", "[nvidia, groq]"))
    assert [p.name for p in client._providers_for("generate")] == ["groq"]


def test_nvidia_named_by_a_caller(tmp_path, monkeypatch):
    client, sent = nvidia(tmp_path, monkeypatch)
    result = client.complete("Write one.", json_schema=OK_SCHEMA, purpose="generate", provider="nvidia", seed=7)
    assert (result.provider, result.model, result.data) == ("nvidia", "qwen/qwen4-35b-a3b", {"ok": 1})
    name, url, headers, body = sent[0]
    assert url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert headers == {"Authorization": "Bearer nvapi-made-up"}
    assert set(body) == {"model", "messages", "temperature", "max_tokens"} and body["max_tokens"] == 4000
    assert "JSON Schema" in body["messages"][0]["content"]


def test_nvidia_is_never_a_judge(tmp_path, monkeypatch):
    client, sent = nvidia(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="nvidia is not used to judge"):
        client.complete("Is it right?", purpose="judge", provider="nvidia")
    assert sent == []


def test_nvidia_without_a_key_sends_nothing(tmp_path, monkeypatch):
    client, sent = nvidia(tmp_path, monkeypatch, key="")
    assert not client.ready("nvidia")
    with pytest.raises(AllProvidersFailed, match="nvidia: no API key"):
        client.complete("Write one.", purpose="generate", provider="nvidia")
    assert sent == []
