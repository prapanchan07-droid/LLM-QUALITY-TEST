"""Claude as a second judge (T44). Every reply here is made up: nothing is sent."""

import json

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_repository
from app.config import get_settings
from app.core.llm_client import (
    CONFIG_PATH,
    AllProvidersFailed,
    Budget,
    BudgetExceeded,
    LLMClient,
    ModelRefused,
    build_client,
)
from app.core.providers import ClaudeProvider, FakeProvider
from app.judge.llm_judge import CALIBRATED, JudgeItem, _prompt, judge
from app.main import app as platform_app
from test_evaluator import ids, key, repo, run  # noqa: F401  (fixtures and the mock-app run)

PRICES = {"claude-opus-5-6": [4.0, 20.0]}
ITEMS = [JudgeItem(f"r{n}", f"question {n}", "the reply", "says hello", ["hello"]) for n in range(6)]
SCHEMA = {"type": "object", "properties": {"score": {"type": "integer", "minimum": 0}},
          "required": ["score"], "additionalProperties": False}


def message(text: str, stop: str = "end_turn", used=(1000, 200), model="claude-opus-5-6") -> dict:
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": text}], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": used[0], "output_tokens": used[1]}}


def verdicts(body: dict) -> str:
    """A pass for every metric of every item that was asked about."""
    items = json.loads(body["messages"][0]["content"])["items"]
    return json.dumps({"judgements": [
        {"item": i["item"], "metric": m, "verdict": "pass", "score": 1, "reason": "ok"}
        for i in items for m in i["metrics"]]})


class Anthropic:
    """A stand-in for the API. `answers` holds, for each request: a dict (the
    message), an (status, headers) pair, or an exception. When they run out, every
    item is passed."""

    def __init__(self, *answers):
        self.answers, self.sent, self.headers = list(answers), [], []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.sent.append(body)
        self.headers.append(dict(request.headers))
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        answer = self.answers.pop(0) if self.answers else message(verdicts(body))
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, tuple):
            status, headers = answer
            return httpx2.Response(status, headers=headers, json={
                "type": "error", "error": {"type": "x", "message": "SECRET TEXT OF THE REQUEST"}})
        return httpx2.Response(200, json=answer)


def claude(api: Anthropic, cap=5.0, max_output_tokens=16000, key="sk-test") -> ClaudeProvider:
    return ClaudeProvider(
        {"judge": "claude-opus-5-6"}, requests_per_minute=1000, api_key=key,
        max_output_tokens=max_output_tokens, prices_usd_per_mtok=PRICES, spend_cap_usd=cap,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api)))


def client_of(tmp_path, *providers, **kwargs) -> LLMClient:
    budget = Budget(tmp_path / "budget.sqlite", 100, 100)
    return LLMClient(list(providers), budget, tmp_path / "cache", sleep=lambda seconds: None, **kwargs)


def test_the_request_and_the_label_of_a_verdict(tmp_path):
    api = Anthropic()
    client = client_of(tmp_path, claude(api))

    scores = judge(client, ITEMS[:2], provider="claude")

    assert [s.judge for s in scores["r0"]] == ["claude:claude-opus-5-6"] * 2
    sent = api.sent[0]
    assert sent["model"] == "claude-opus-5-6" and sent["max_tokens"] == 16000
    # Current Claude models refuse a temperature, and have no seed.
    assert not {"temperature", "seed", "thinking", "tools"} & set(sent)
    assert sent["system"].startswith("You are a strict grader")
    assert sent["output_config"]["effort"] == "medium"
    schema = sent["output_config"]["format"]["schema"]
    text = json.dumps(schema)
    assert '"minimum":' not in text and '"minItems":' not in text  # Claude knows no such limits
    assert client.budget.spent_usd("claude") == pytest.approx((1000 * 4 + 200 * 20) / 1e6)


def test_stored_verdicts_are_kept_apart_from_those_of_gemini(tmp_path):
    gemini = FakeProvider(name="gemini", replies=[verdicts({"messages": [{"content": json.dumps(
        {"items": [{"item": 1, "metrics": ["correctness", "faithfulness"]}]})}]})])
    api = Anthropic()
    client = client_of(tmp_path, gemini, claude(api), order={"judge": ["gemini"]})

    first = judge(client, ITEMS[:1])
    second = judge(client, ITEMS[:1], provider="claude")
    again = judge(client, ITEMS[:1])  # Gemini's verdict is still stored

    assert first["r0"][0].judge == again["r0"][0].judge == "gemini:gemini-judge"
    assert second["r0"][0].judge == "claude:claude-opus-5-6"
    assert len(gemini.calls) == 1 and len(api.sent) == 1
    judge(client, ITEMS[:1], provider="claude")
    assert len(api.sent) == 1  # its own verdict is stored too


@pytest.mark.parametrize("order", [None, {"judge": ["claude", "gemini"]}, {"judge": ["gemini", "claude"]}])
def test_claude_is_never_used_unless_named(tmp_path, order):
    api = Anthropic()
    gemini = FakeProvider(name="gemini", replies=[FakeProvider.rate_limited(retry_after=999)])
    client = client_of(tmp_path, claude(api), gemini, order=order)

    with pytest.raises(AllProvidersFailed):
        client.complete("x")

    assert api.sent == [] and len(gemini.calls) == 1


def test_a_named_provider_is_asked_alone(tmp_path):
    gemini = FakeProvider(name="gemini", replies=['{"score": 1}'])
    client = client_of(tmp_path, gemini, claude(Anthropic((500, {}), (500, {}), (500, {}))))

    with pytest.raises(AllProvidersFailed, match="claude: HTTP 500"):
        client.complete("x", json_schema=SCHEMA, provider="claude")

    assert gemini.calls == []  # no falling back to another model
    with pytest.raises(ValueError, match="unknown provider"):
        client.complete("x", provider="nobody")


def test_the_spending_cap_stops_before_a_request_could_pass_it(tmp_path):
    api = Anthropic()
    client = client_of(tmp_path, claude(api, cap=0.015, max_output_tokens=500))
    judge(client, ITEMS[:1], provider="claude")  # 0.008 spent
    assert client.budget.spent_usd("claude") == pytest.approx(0.008)

    with pytest.raises(BudgetExceeded, match=r"spending cap of \$0.01"):
        client.complete("another prompt", provider="claude")

    assert len(api.sent) == 1 and client.budget.spent_usd("claude") == pytest.approx(0.008)
    # The total is kept on disk, so a new process does not start at zero.
    assert Budget(tmp_path / "budget.sqlite", 1, 1).spent_usd("claude") == pytest.approx(0.008)
    # The judge leaves the rest unjudged instead of failing.
    assert set(judge(client, ITEMS, provider="claude")) <= {"r0"}
    assert len(api.sent) == 1


@pytest.mark.parametrize("answer, sent, spent", [
    ((429, {"retry-after": "1"}), 2, 0.008),  # tried again; a refusal at the door costs nothing
    ((500, {}), 2, 0.008),
    ((401, {}), 1, 0.0),  # a wrong key: not tried again
])
def test_errors_of_the_api(tmp_path, caplog, answer, sent, spent):
    api = Anthropic(answer)
    client = client_of(tmp_path, claude(api))

    if sent == 1:
        with pytest.raises(AllProvidersFailed) as error:
            client.complete("x", json_schema=None, provider="claude")
        assert str(error.value) == "claude: HTTP 401"
    else:
        api.answers.append(message("fine"))
        assert client.complete("x", provider="claude").text == "fine"

    assert len(api.sent) == sent
    assert client.budget.spent_usd("claude") == pytest.approx(spent)
    assert "SECRET TEXT" not in caplog.text and "sk-test" not in caplog.text


def test_without_an_answer_the_money_stays_counted(tmp_path):
    api = Anthropic(httpx2.ConnectTimeout("t"), httpx2.ReadTimeout("t"), httpx2.ReadTimeout("t"))
    client = client_of(tmp_path, claude(api, max_output_tokens=500))

    with pytest.raises(AllProvidersFailed, match="APITimeoutError"):
        client.complete("x", provider="claude")

    # Nobody knows whether these were charged, so they count at their highest price.
    assert len(api.sent) == 3 and client.budget.spent_usd("claude") >= 3 * 500 * 20 / 1e6


def test_a_refusal_is_not_a_verdict_and_does_not_stop_the_judge(tmp_path):
    refusal = message("", stop="refusal", used=(1000, 0))
    api = Anthropic(refusal, refusal)
    client = client_of(tmp_path, claude(api))
    with pytest.raises(ModelRefused):
        client.complete("attack", provider="claude")
    assert client.budget.spent_usd("claude") == pytest.approx(0.004)  # charged, and not tried again
    assert len(api.sent) == 1

    api.answers = [refusal, refusal]
    items = [JudgeItem(f"r{n}", f"q {n}", "reply", "says hello") for n in range(15)]  # three batches
    scores = judge(client, items, provider="claude")

    # Two refusals in a row would stop the judge if they were counted like a used-up quota.
    assert set(scores) == {f"r{n}" for n in range(10, 15)}


def test_a_cut_off_answer_is_tried_again_with_less_thinking(tmp_path):
    api = Anthropic(message('{"sco', stop="max_tokens", used=(10, 16000)), message('{"score": 1}'))
    client = client_of(tmp_path, claude(api))

    assert client.complete("x", json_schema=SCHEMA, provider="claude").data == {"score": 1}

    assert [s["output_config"]["effort"] for s in api.sent] == ["medium", "low"]
    assert client.budget.spent_usd("claude") == pytest.approx((10 * 4 + 16000 * 20 + 1000 * 4 + 200 * 20) / 1e6)


def test_a_model_without_a_price_is_an_error():
    with pytest.raises(ValueError, match="no price"):
        ClaudeProvider({"judge": "claude-next"}, 10, api_key="k", prices_usd_per_mtok=PRICES, spend_cap_usd=1)


@pytest.mark.parametrize("name, value, on", [
    ("QE_ANTHROPIC_KEY", "sk-test", True), ("QE_ANTHROPIC_KEY", "", False),
    ("ANTHROPIC_API_KEY", "sk-of-another-tool", False),
])
def test_claude_is_off_without_its_own_key(tmp_path, monkeypatch, name, value, on):
    monkeypatch.setenv("QE_ANTHROPIC_KEY", "")
    monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        client = build_client(CONFIG_PATH, tmp_path / "cache")
    finally:
        get_settings.cache_clear()
    assert client.ready("claude") is on
    assert [p.name for p in client._providers_for("judge")] == ["gemini"]  # the default stays
    assert client._providers_for("judge", "claude")[0].spend_cap_usd == 5.0


def test_the_calibrated_judges():
    assert CALIBRATED == ("gemini:gemini-3.6-flash", "claude:claude-haiku-5-5")


def test_the_default_claude_model_gives_verdicts_of_a_calibrated_judge(tmp_path, monkeypatch):
    """The shipped models.yaml: what is sent, what it costs and what a verdict is called."""
    monkeypatch.setenv("QE_ANTHROPIC_KEY", "sk-test")
    get_settings.cache_clear()
    try:
        client = build_client(CONFIG_PATH, tmp_path / "cache")
    finally:
        get_settings.cache_clear()
    api = Anthropic()
    api.answers = [message(verdicts({"messages": [{"content": _prompt(ITEMS[:1])}]}), model="claude-haiku-5-5")]
    provider = client._providers_for("judge", "claude")[0]
    provider._http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))

    scores = judge(client, ITEMS[:1], provider="claude")

    assert api.sent[0]["model"] == "claude-haiku-5-5"
    assert api.sent[0]["output_config"]["effort"] == "medium" and api.sent[0]["max_tokens"] == 16000
    assert {s.judge for s in scores["r0"]} == {"claude:claude-haiku-5-5"} <= set(CALIBRATED)
    assert provider.spend_cap_usd == 5.0
    assert client.budget.spent_usd("claude") == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6)


@pytest.mark.parametrize("query, status, said", [
    ("?judge=true&judge_by=claude", 422, "Claude"),
    ("?judge=true&judge_by=claude&allow_external_llm=true", 422, "allow_claude"),
    ("?judge=true&judge_by=claude&allow_claude=true", 422, "Claude"),
    ("?judge=true&judge_by=other&allow_external_llm=true", 422, ""),
])
def test_claude_needs_a_consent_that_names_it(repo, ids, monkeypatch, query, status, said):
    monkeypatch.setattr("app.core.evaluator.get_client", lambda: pytest.fail("nothing may be sent"))
    run_id = run(repo, ids)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        answer = TestClient(platform_app).post(f"/runs/{run_id}/evaluate{query}")
    finally:
        platform_app.dependency_overrides.clear()
    assert answer.status_code == status and said in json.dumps(answer.json())
    assert repo.get_run(run_id).get("evaluation_status") is None


@pytest.mark.parametrize("claude_key, status", [("sk-test", 202), (None, 409)])
def test_evaluating_with_claude(repo, ids, tmp_path, monkeypatch, claude_key, status):
    api = Anthropic()
    client = client_of(tmp_path, FakeProvider(name="gemini"), claude(api, key=claude_key), order={"judge": ["gemini"]})
    monkeypatch.setattr("app.core.evaluator.get_client", lambda: client)
    run_id = run(repo, ids)
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        answer = TestClient(platform_app).post(
            f"/runs/{run_id}/evaluate?judge=true&judge_by=claude&allow_external_llm=true&allow_claude=true")
    finally:
        platform_app.dependency_overrides.clear()

    assert answer.status_code == status
    if status == 409:
        assert "QE_ANTHROPIC_KEY" in answer.json()["detail"]
        assert repo.get_run(run_id).get("evaluation_status") is None and api.sent == []
        return
    assert answer.json() == {"id": run_id, "judge": True, "judge_by": "claude"}
    assert {s["judge"] for s in repo.list_scores(run_id)} == {"rule", "claude:claude-opus-5-6"}
    assert repo.get_run(run_id)["evaluation_status"] == "done"
