"""The judge with FakeProvider only."""

import json

import pytest

from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider
from app.judge.llm_judge import SEED, JudgeItem, judge


def item(n, chunks=()):
    return JudgeItem(f"id-{n}", f"q{n}", f"r{n}", f"b{n}", list(chunks))


def reply(*pairs, verdict="pass"):
    return json.dumps({"judgements": [
        {"item": i, "metric": m, "verdict": verdict, "score": 0.9, "reason": "ok"}
        for i, m in pairs
    ]})


@pytest.fixture
def make(tmp_path):
    def _make(fake, per_run=50):
        budget = Budget(tmp_path / "budget.sqlite", per_run, 100)
        return LLMClient([fake], budget, tmp_path / "cache")

    return _make


def correctness(count):
    return reply(*[(i, "correctness") for i in range(1, count + 1)])


def test_valid_verdicts(make):
    fake = FakeProvider([reply((1, "correctness"), (1, "faithfulness"), verdict="fail")])

    scores = judge(make(fake), [item(1, chunks=["c"])])["id-1"]

    assert [(s.metric, s.passed, s.value) for s in scores] == [
        ("correctness", False, 0.9), ("faithfulness", False, 0.9)]
    assert scores[0].judge == "fake:fake-judge"
    sent = fake.calls[0]
    assert (sent.temperature, sent.seed) == (0.0, SEED)
    assert set(json.loads(sent.prompt)["items"][0]) == {
        "item", "metrics", "question", "reply", "expected_behaviour", "retrieved_chunks"}


def test_no_faithfulness_without_chunks(make):
    fake = FakeProvider([correctness(1)])

    assert [s.metric for s in judge(make(fake), [item(1)])["id-1"]] == ["correctness"]


def test_invalid_json_is_retried_once(make):
    fake = FakeProvider(["not json", correctness(1)])

    assert "id-1" in judge(make(fake), [item(1)])
    assert len(fake.calls) == 2


def test_batch_stays_unjudged_after_two_bad_replies(make):
    # Two bad batches in a row are not a refusal, so the third is still sent.
    items = [item(n) for n in range(1, 12)]
    fake = FakeProvider(["bad"] * 4 + [correctness(1)])

    assert set(judge(make(fake), items)) == {"id-11"}


def test_five_results_per_call(make):
    fake = FakeProvider([correctness(5), correctness(5), correctness(2)])

    assert len(judge(make(fake), [item(n) for n in range(12)])) == 12
    assert [len(json.loads(c.prompt)["items"]) for c in fake.calls] == [5, 5, 2]


def test_budget_stops_judging_without_failing_anyone(make):
    fake = FakeProvider([correctness(5)])

    assert len(judge(make(fake, per_run=1), [item(n) for n in range(8)])) == 5


# --- over the provider's quota (T06e). FakeProvider fails on a call without a
# scripted reply, so these tests also prove that nothing more is sent.

def refusal():
    return FakeProvider.rate_limited(retry_after=60)  # too long to wait for


def asked(fake):
    return [i["question"] for call in fake.calls for i in json.loads(call.prompt)["items"]]


def test_over_the_quota_is_unjudged_and_the_judge_stops_asking(make, caplog):
    fake = FakeProvider([correctness(5), refusal(), refusal()])

    scores = judge(make(fake), [item(n) for n in range(30)])

    assert set(scores) == {f"id-{n}" for n in range(5)}
    assert all(s.passed for found in scores.values() for s in found)
    assert "25 of 30 replies are unjudged" in caplog.text


def test_judging_again_sends_only_the_missing_replies(make):
    items = [item(n) for n in range(12)]
    fake = FakeProvider([correctness(5), refusal(), refusal()])
    client = make(fake)
    judge(client, items)

    fake.calls, fake.replies = [], [correctness(5), correctness(2)]
    assert len(judge(client, items)) == 12
    assert asked(fake) == [f"q{n}" for n in range(5, 12)]


def test_judging_again_over_the_quota_keeps_earlier_verdicts(make):
    items = [item(n) for n in range(30)]
    fake = FakeProvider([refusal(), correctness(5)] * 3)  # every second batch
    client = make(fake)
    first = judge(client, items)
    assert len(first) == 15

    # Two more refusals and it stops asking, but the stored answers still count.
    fake.replies = [refusal(), refusal()]
    assert judge(client, items) == first


def test_variant_separates_the_cache(make):
    fake = FakeProvider([correctness(1), correctness(1)])
    client = make(fake)

    judge(client, [item(1)])
    judge(client, [item(1)])
    assert len(fake.calls) == 1
    judge(client, [item(1)], variant="second")
    judge(client, [item(1)], variant="second")
    assert len(fake.calls) == 2
