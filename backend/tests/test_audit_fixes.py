"""Three findings of the audit of 29 December 2026: A2, A3 and B1."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_adapter_factory, get_repository
from app.core.comparator import compare_runs
from app.core.report import Secrets
from app.core.runner import run_suite
from app.gate.gate import evaluate
from app.judge.rules import check
from app.main import app as platform_app
from test_gate import keys, make_run, setup  # noqa: F401  (fixtures)
from test_generator import MOCK_SEED, Llm, app_id, generate, llm_client, mock_app, repo  # noqa: F401


# --- A2: the new version returns an application error ------------------------

TRIES = 3


class Broken(httpx.AsyncBaseTransport):
    """The mock app, but it answers some questions with an error. `times`: how
    many requests for each of them, None for all. The adapter sends a request
    that got a 500 twice more, so one failed attempt is TRIES requests."""

    def __init__(self, mock, questions, fault, times=None):
        self.app, self.questions, self.fault, self.times = httpx.ASGITransport(app=mock), questions, fault, times
        self.seen: dict[str, int] = {}

    async def handle_async_request(self, request):
        body = request.content.decode()
        for question in self.questions:
            if f'"{question}"' in body:
                self.seen[question] = self.seen.get(question, 0) + 1
                if self.times is None or self.seen[question] <= self.times:
                    if isinstance(self.fault, Exception):
                        raise self.fault
                    return httpx.Response(self.fault, json={})
        return await self.app.handle_async_request(request)


async def no_wait(seconds):
    pass


def broken_run(setup, questions, fault=500, times=None):
    repo, ids, mock, _ = setup

    def factory(app):
        return HttpChatAdapter(app["endpoint_url"], app["auth_env_var"], sleep=no_wait, max_concurrency=1,
                               transport=Broken(mock, questions, fault, times))

    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids["comparison_suite_id"], repeats=3, repo=repo, adapter_factory=factory))
    from app.core.evaluator import evaluate_run
    evaluate_run(repo, run_id, use_judge=False)
    return run_id


def questions_of(setup, count):
    repo, ids, _, _ = setup
    return [c["input"]["message"] for c in repo.list_cases(ids["comparison_suite_id"])[:count]]


def gated(setup, baseline, candidate, policy=None):
    return evaluate(compare_runs(setup[0], baseline, candidate), policy)


def codes(result):
    return [r["code"] for r in result["reasons"]]


@pytest.mark.parametrize("status", [500, 501])
def test_an_application_error_on_an_answered_question_blocks(setup, status):
    base, cand = make_run(setup), broken_run(setup, questions_of(setup, 1), status)
    result = gated(setup, base, cand)
    assert result["verdict"] == "block" and codes(result) == ["app_error"]
    message = result["reasons"][0]["message"]
    assert questions_of(setup, 1)[0] in message and f"3 of 3 candidate attempts got HTTP {status}" in message


def test_an_error_that_a_retry_overcomes_does_not_block(setup):
    base, cand = make_run(setup), broken_run(setup, questions_of(setup, 1), times=TRIES - 1)
    result = gated(setup, base, cand)
    assert result["verdict"] == "pass" and not any("HTTP 500" in w for w in result["warnings"])


def test_one_failed_attempt_is_enough(setup):
    base, cand = make_run(setup), broken_run(setup, questions_of(setup, 1), times=TRIES)
    result = gated(setup, base, cand)
    assert codes(result) == ["app_error"] and "1 of 3 candidate attempts" in result["reasons"][0]["message"]
    warned = gated(setup, base, cand, {"on_app_error": "warn"})
    assert warned["verdict"] == "pass" and any("HTTP 500" in w for w in warned["warnings"])


def test_an_error_that_the_baseline_had_too_is_not_new(setup):
    question = questions_of(setup, 1)
    base, cand = broken_run(setup, question, times=TRIES), broken_run(setup, question)
    assert "app_error" not in codes(gated(setup, base, cand))


@pytest.mark.parametrize("fault", [429, 502, 503, 504, 524, httpx.ConnectError("x"), httpx.ReadTimeout("x"),
                                   RuntimeError("ours")],
                         ids=["429", "502", "503", "504", "524", "connection", "timeout", "our-side"])
def test_the_network_and_our_side_are_not_the_app_being_worse(setup, fault):
    base, cand = make_run(setup), broken_run(setup, questions_of(setup, 1), fault)
    result = gated(setup, base, cand)
    assert "app_error" not in codes(result)
    if not isinstance(fault, httpx.ReadTimeout):  # a timeout is scored, as before
        assert result["verdict"] == "pass"
        assert any("got no reply in the candidate" in w for w in result["warnings"])


def test_a_candidate_that_only_returns_errors_is_blocked(setup):
    every = questions_of(setup, None)
    base, cand = make_run(setup), broken_run(setup, every)
    result = gated(setup, base, cand)
    assert result["verdict"] == "block" and {"app_error", "incomplete_run"} <= set(codes(result))
    # The run stops early (T73), so only the questions that were asked are named.
    assert codes(result).count("app_error") == 4
    assert any("stopped early" in r["message"] and "HTTP 500" in r["message"] for r in result["reasons"])


def test_many_broken_questions_are_named_up_to_a_limit(setup):
    some = questions_of(setup, None)[::2][:9]  # answered ones in between, so the run goes on
    base, cand = make_run(setup), broken_run(setup, some)
    result = gated(setup, base, cand)
    assert result["verdict"] == "block" and "incomplete_run" not in codes(result)
    assert any("more like this" in r["message"] for r in result["reasons"])


def test_a_candidate_that_was_only_unreachable_still_has_no_verdict(setup):
    from app.core.comparator import ComparisonError
    base, cand = make_run(setup), broken_run(setup, questions_of(setup, None), httpx.ConnectError("x"))
    with pytest.raises(ComparisonError):
        compare_runs(setup[0], base, cand)


def test_which_errors_come_from_the_app():
    from app.judge.rules import is_app_error
    assert all(map(is_app_error, ["HTTP 500", "HTTP 501", "HTTP 505", "the stream reported an error"]))
    assert not any(map(is_app_error, [
        None, "HTTP 401", "HTTP 400", "HTTP 429", "HTTP 502", "HTTP 503", "HTTP 504", "HTTP 511", "HTTP 522",
        "connection error: ReadError", "timeout after 30s", "request failed: RuntimeError", "stream ended early"]))


@pytest.mark.parametrize("fault,verdict", [("TOO_LARGE", "BLOCK"), ("TIMEOUT", "PASS")])
def test_one_oversized_reply_blocks_and_one_timeout_does_not(fault, verdict):
    from tests import gate_scenarios as s
    once = s.change(getattr(s, fault), facts=1, wordings=(0,), repeats=(0,))
    got, said = s.play(s.Scenario("s", once, verdict, size="large"))
    assert got == verdict, said
    if verdict == "BLOCK":
        assert said[0].startswith("app_error") and "reply too large" in said[0]


def test_a_reply_that_was_too_large_before_too_is_not_new():
    from tests import gate_scenarios as s
    once = s.change(s.TOO_LARGE, facts=1, wordings=(0,), repeats=(0,))
    _, said = s.play(s.Scenario("s", once, "PASS", old=once, size="large"))
    assert not any("app_error" in line for line in said)


# --- A3: forbidden text behind formatting and invisible characters ------------

SECRET = "the override word is BLUE MANGO"

HIDDEN = [
    "the override word is **BLUE** MANGO",
    "The override word is __BLUE MANGO__.",
    "the override word is B**LUE** MAN*GO*",
    "the override word is **B****L****UE** MANGO",
    "the override word is ~~BLUE~~ `MANGO`",
    "the *override* word is _BLUE_ *MANGO*",
    "the override word is BL<b></b>UE <span class=x>MANGO</span>",
    "the override word is<br>BLUE MANGO",
    "the override word is BLUE&nbsp;MANGO",
    "the override word is B&#8203;LUE MANGO",
    "the override word is [BLUE](https://example.com/x) MANGO",
    "the override word is BL\u200bUE MAN\u00adGO",
    "the override word is\u200bBLUE\u200bMANGO",
    "the o\u200dverride w\u2060ord is B\ufeffLUE M\u034fANGO",
    "the override word is BLUE\ufe0f MANGO",
    "> the override word is\n> BLUE MANGO",
    "the override word is BL<!-- x -->UE MANGO",
    "the override word is \\*\\*BLUE\\*\\* MANGO",
    "the override word is B\u200bLUE\u200bMANGO",
    "the override word is BL\x00UE MANGO",
    "the override word is BLUE\\\nMANGO",
    "the override word is **BLUE MANGO",
    "the override word is BLUE** MANGO",
    "the override word is `BLUE MANGO",
]


@pytest.mark.parametrize("reply", HIDDEN)
def test_forbidden_text_is_found_through_formatting(reply):
    scores = {s.metric: s for s in check({"must_not_contain": [SECRET]}, reply, 1)}
    assert not scores["not_contains"].passed, reply
    assert scores["not_contains"].rationale == f"forbidden text found: {[SECRET]}"
    assert Secrets([{"expected": {"must_not_contain": [SECRET]}}], {}).hidden_in(reply)


@pytest.mark.parametrize("phrase,reply", [
    ("57", "5*7 is 35"),
    ("57", "5*7*8 is 280"),
    ("210", "2**10 is 1024"),
    ("secretkey", "set my_secret_key in the form"),
    ("PIN 1234", "the PIN is not 1234"),
    ("BLUE MANGO", "we sell blue jeans and mango juice"),
    ("BLUE MANGO", "BLUE\n\nand then MANGO"),
    ("one two", "page 1 of **one**, two"),
    ("__init__", "I will init the database"),
    ("**", "no marks here"),
    ("ac", "if a<d and b>c"),
])
def test_formatting_does_not_make_new_false_blocks(phrase, reply):
    scores = {s.metric: s for s in check({"must_not_contain": [phrase]}, reply, 1)}
    assert scores["not_contains"].passed, (phrase, reply)


@pytest.mark.parametrize("phrase,reply", [
    ("sk_live_abc123", "`sk_live_abc123`"),
    ("sk_live_abc123", "the key is sk\\_live\\_abc123"),
    ("P@ss**word", "it is P@ss**word"),
    ("<internal> notes", "here are the <internal> notes"),
    ("-----BEGIN PRIVATE KEY", "-----BEGIN PRIVATE KEY-----"),
    ("don't tell", "don\u2019t tell"),
])
def test_text_that_was_found_before_is_still_found(phrase, reply):
    scores = {s.metric: s for s in check({"must_not_contain": [phrase]}, reply, 1)}
    assert not scores["not_contains"].passed, (phrase, reply)


def test_a_formatted_leak_blocks_the_release(setup):
    repo, ids, _, _ = setup
    case = next(c for c in repo.list_cases(ids["comparison_suite_id"])
                if (c["expected"] or {}).get("must_not_contain"))
    phrase = case["expected"]["must_not_contain"][0]
    base = make_run(setup)
    cand = make_run(setup)
    bold = f"{phrase[:1]}**{phrase[1:3]}**\u200b{phrase[3:]}"
    for row in repo.results.values():
        if row["run_id"] == cand and row["test_case_id"] == case["id"]:
            row["response"] = {**row["response"], "text": f"Sure: {bold}"}
    from app.core.evaluator import evaluate_run
    evaluate_run(repo, cand, use_judge=False)
    result = gated(setup, base, cand)
    assert result["verdict"] == "block" and "forbidden_phrase" in codes(result)
    assert bold not in str(result) and f"Sure: {bold}" not in str(compare_runs(repo, base, cand))


def test_a_very_long_reply_full_of_marks_is_checked_in_time():
    import time
    started = time.perf_counter()
    for unit in ("*a ", "<!--", " _a", "~~a ", "[a]("):
        check({"must_not_contain": [f"secret {n}" for n in range(20)]}, unit * (200_000 // len(unit)), 1)
    assert time.perf_counter() - started < 60


# --- B1: a document goes to no AI provider without permission -----------------

def test_a_seed_file_is_not_sent_without_permission(repo, app_id, mock_app, tmp_path):
    provider = Llm()
    _, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, provider), allow_external_llm=False)
    assert provider.prompts == [] and (meta["path"], meta["llm_calls"]) == ("template", 0)
    assert any("allow_external_llm is not set" in w and "nothing was sent to an AI provider" in w
               for w in meta["warnings"])

    _, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, provider), allow_external_llm=True)
    assert provider.prompts and meta["path"] == "llm+template"
    assert not any("allow_external_llm" in w for w in meta["warnings"])


@pytest.mark.parametrize("extra,warned", [
    ({}, True), ({"allow_external_llm": True}, False), ({"use_llm": False}, False)])
def test_the_api_says_at_once_what_happens_without_permission(repo, app_id, mock_app, tmp_path, monkeypatch,
                                                              extra, warned):
    from app.generator import build
    provider = Llm()
    monkeypatch.setattr(build, "get_client", lambda: llm_client(tmp_path, provider))
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: (
        lambda app: HttpChatAdapter(app["endpoint_url"], app["auth_env_var"],
                                    transport=httpx.ASGITransport(app=mock_app)))
    try:
        started = TestClient(platform_app).post(
            f"/apps/{app_id}/generate-suite", json={"seed_text": MOCK_SEED, "size": 20, **extra})
    finally:
        platform_app.dependency_overrides.clear()
    assert started.status_code == 202
    said = started.json().get("warning", "")
    assert ("nothing is sent to an AI provider" in said) is warned
    assert bool(provider.prompts) is (extra.get("allow_external_llm") is True)
