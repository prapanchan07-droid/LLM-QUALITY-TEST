"""All tests use FakeProvider and a fake clock: no network, no real waiting."""

import pytest

from app.core.llm_client import (
    CONFIG_PATH,
    AllProvidersFailed,
    Budget,
    BudgetExceeded,
    InvalidJSON,
    LLMClient,
    NotCached,
    build_client,
)
from app.core.providers import FakeProvider, ProviderError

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
