"""Held-out questions and the final check (T40)."""

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient

from app.adapters.base import Adapter, AdapterResponse
from app.api.routes import get_adapter_factory, get_repository
from app.core import final_check
from app.core.marks import is_final, is_held_out
from app.core.report import build_report
from app.core.runner import create_run
from app.generator.build import HELD_SHARE, Options, create_suite_shell, fill_suite, hold_out
from app.main import app
from fake_repo import FakeRepository
from test_generator import MOCK_SEED, factory, generate, mock_app  # noqa: F401

SECRET = "heldoutword"  # in every held-out question and in every reply to one


class Bot(Adapter):
    """Says the fact of the topic asked about, unless it is told to be wrong."""

    def __init__(self, state):
        self.state = state

    async def send(self, case_input):
        await self.before_request()
        message = case_input["message"]
        self.state["asked"].append(message)
        topic = int(re.search(r"topic (\d+)", message).group(1))
        number = topic + 1000 if topic in self.state["wrong"] else topic + 100
        said = f"{SECRET} " if SECRET in message else ""
        return AdapterResponse(text=f"{said}The answer is {number} days.", latency_ms=5)


@pytest.fixture
def state():
    return {"asked": [], "wrong": set()}


@pytest.fixture
def repo():
    fake = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(repo, state, monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "test-key-123")
    app.dependency_overrides[get_adapter_factory] = lambda: lambda row: Bot(state)
    return TestClient(app)


def case(topic, wording, held):
    hidden = f" {SECRET}" if held else ""
    return {"category": "grounded", "group_key": f"fact:{topic}",
            "input": {"message": f"Question{hidden} about topic {topic}, wording {wording}?", "language": "en"},
            "expected": {"language": "en", "must_contain": [f"{topic + 100} days"], **({"held_out": True} if held else {})},
            "excluded": held}


def made(repo, held_topics=10, wordings=3, seen_topics=2):
    app_id = repo.create_app("bot", "http://bot.test/chat", "MOCK_APP_TEST_KEY", {}, daily_limit=10_000)
    version = repo.create_version(app_id, "v1", None)
    cases = [case(t, w, held=True) for t in range(held_topics) for w in range(wordings)]
    cases += [case(t + 50, w, held=False) for t in range(seen_topics) for w in range(wordings)]
    suite = repo.create_suite(app_id, "s", "generated", cases)
    return app_id, version, suite


def check(client, suite, version, baseline=None, **body):
    """Start a check and read its result. The check runs before the response is returned."""
    started = client.post(f"/suites/{suite}/final-check",
                          json={"app_version_id": version, "baseline_check_id": baseline, **body})
    assert started.status_code == 202, started.text
    answer = client.get(f"/suites/{suite}/final-check/{started.json()['id']}")
    assert answer.status_code == 200, answer.text
    return answer.json()


def says_nothing(*responses):
    for given in responses:
        text = given if isinstance(given, str) else json.dumps(given)
        assert SECRET not in text and "wording" not in text and "days" not in text, text[:500]


def test_the_first_check_counts_and_the_next_one_is_judged(client, repo, state):
    _, version, suite = made(repo)
    first = check(client, suite, version)
    assert (first["status"], first["verdict"], first["held_out"], first["topics"]) == ("done", None, 30, 10)
    assert first["counts"]["candidate"] == {
        "attempts": 90, "passed": 90, "failed": 0, "not_scored": 0,
        "metrics": {m: {"passed": 90, "failed": 0} for m in ("availability", "contains", "language", "non_empty")}}
    assert "nothing to compare with" in first["note"]
    assert len(state["asked"]) == 90 and all(SECRET in q for q in state["asked"])

    same = check(client, suite, version, first["id"])
    assert (same["verdict"], same["baseline_check_id"]) == ("pass", first["id"])

    state["wrong"] = {0, 1, 2}
    broken = check(client, suite, version, first["id"])
    assert broken["verdict"] == "block"
    assert broken["counts"]["candidate"]["failed"] == 27 and broken["counts"]["baseline"]["failed"] == 0
    listed = client.get(f"/suites/{suite}/final-check").json()
    assert [c["id"] for c in listed["checks"]] == [broken["id"], same["id"], first["id"]]
    says_nothing(first, same, broken, listed)
    assert not repo.reports and not repo.gates  # their text would name the questions


def test_nothing_else_shows_a_check(client, repo, state):
    app_id, version, suite = made(repo)
    first = check(client, suite, version)["id"]
    second = check(client, suite, version, first)["id"]
    normal = client.post("/runs", json={"app_version_id": version, "suite_id": suite, "repeats": 1}).json()["id"]
    assert client.post(f"/runs/{normal}/evaluate").status_code == 202

    routes = [(method, path) for path, item in app.openapi()["paths"].items()
              for method in item if "{run_id}" in path]
    assert len(routes) >= 8
    for method, path in routes:
        # A route with a body must get one, or it is refused before the run is looked at.
        body = {"result_id": next(iter(repo.results)), "metric": "correctness", "reason": "r"}
        answer = client.request(method.upper(), path.format(run_id=first), json=body)
        assert answer.status_code == 404 and answer.json()["detail"] == "run not found", (method, path)
    for url in ("/comparisons", "/gate"):
        for pair in ((first, second), (normal, second), (first, normal)):
            answer = client.post(url, json={"baseline_run_id": pair[0], "candidate_run_id": pair[1]})
            assert answer.status_code == 404, (url, answer.text)
            says_nothing(answer.json())

    assert [r["id"] for r in client.get("/runs").json()] == [normal]
    for excluded in ("", "?excluded=true", "?excluded=false"):
        says_nothing({"ids": [c["input"]["message"] for c in client.get(f"/suites/{suite}/cases{excluded}").json()["cases"]
                              if SECRET in c["input"]["message"]]})
    assert client.get(f"/suites/{suite}/cases").json()["total"] == 6
    assert client.get(f"/apps/{app_id}/suites").json()[0]["cases"] == {"included": 6, "excluded": 0, "held_out": 30}
    for url in (f"/runs/{normal}/report", f"/runs/{normal}/report.html", f"/runs/{normal}/report.csv",
                f"/runs/{normal}/results", f"/runs/{normal}/scores", f"/runs/{normal}/summary"):
        answer = client.get(url)
        assert answer.status_code == 200 and SECRET not in answer.text, url
    assert SECRET not in json.dumps(build_report(repo.load_report(normal)), default=str)
    assert client.get(f"/estimate?suite_id={suite}&repeats=1").json()["messages"] == 6


def test_normal_runs_leave_them_out_and_cannot_ask_for_them(client, repo, state):
    _, version, suite = made(repo)
    body = {"app_version_id": version, "suite_id": suite, "repeats": 1,
            "config": {"final_check": {"baseline": None}}}
    run = client.post("/runs", json=body).json()["id"]
    assert not is_final(repo.get_run(run))
    assert len(state["asked"]) == 6 and not any(SECRET in q for q in state["asked"])


@pytest.mark.parametrize("held_topics, wordings", [(10, 2), (9, 5)])  # too few questions; too few topics
def test_too_few_to_judge(client, repo, state, held_topics, wordings):
    _, version, suite = made(repo, held_topics, wordings)
    listed = client.get(f"/suites/{suite}/final-check").json()
    assert listed["can_judge"] is False and listed["checks"] == []
    answer = client.post(f"/suites/{suite}/final-check", json={"app_version_id": version})
    assert answer.status_code == 200
    assert (answer.json()["verdict"], answer.json()["id"]) == ("too few to judge", None)
    assert state["asked"] == []


def test_what_cannot_be_a_baseline(client, repo):
    _, version, suite = made(repo)
    _, other_version, other_suite = made(repo)
    theirs = check(client, other_suite, other_version)["id"]
    normal = client.post("/runs", json={"app_version_id": version, "suite_id": suite}).json()["id"]
    for baseline in (theirs, normal):
        answer = client.post(f"/suites/{suite}/final-check",
                             json={"app_version_id": version, "baseline_check_id": baseline})
        assert answer.status_code == 422 and "not a final check of this suite" in answer.json()["detail"]
    assert client.get(f"/suites/{suite}/final-check/{theirs}").status_code == 404
    bad = client.post(f"/suites/{suite}/final-check", json={"app_version_id": version, "policy": {"nope": 1}})
    assert bad.status_code == 422


def test_a_verdict_shows_the_rules_it_was_asked_to_change(client, repo, state):
    _, version, suite = made(repo)
    first = check(client, suite, version)
    state["wrong"] = {0, 1, 2}
    loose = {name: "pass" for name in ("on_broken_fact", "on_inconclusive", "on_new_flaky")} | {"gated_metrics": ["non_empty"]}
    out = check(client, suite, version, first["id"], policy=loose)
    assert first["policy"] == {} and out["policy"] == loose and out["verdict"] == "pass"


def test_a_check_that_runs_out_of_messages_says_so(client, repo, state):
    app_id, version, suite = made(repo)
    repo.apps[app_id]["daily_limit"] = 40
    out = check(client, suite, version)
    assert (out["status"], out["verdict"], out["counts"]) == ("failed", None, None)
    assert "did not finish" in out["note"]
    says_nothing(out)


def test_a_check_scored_late_is_scored_when_it_is_read(client, repo):
    _, version, suite = made(repo)
    check_id = final_check.start(repo, suite, version, None)
    assert client.get(f"/suites/{suite}/final-check/{check_id}").json()["status"] == "running"
    asyncio.run(final_check.execute_run(repo, check_id, lambda row: Bot({"asked": [], "wrong": set()})))
    out = client.get(f"/suites/{suite}/final-check/{check_id}").json()
    assert out["status"] == "done" and out["counts"]["candidate"]["passed"] == 90


# Choosing the questions.

def questions(topics, wordings, category="grounded"):
    return [{"category": category, "group_key": f"fact:{category}{t}", "suspect": None,
             "input": {"message": f"{category} {t} {w}"}} for t in range(topics) for w in range(wordings)]


def held_after(cases, seed=7):
    hold_out(cases, seed)
    return [c for c in cases if c.get("held_out")]


def chosen(cases, seed=7):
    return [c["input"]["message"] for c in held_after(cases, seed)]


def test_with_many_topics_about_a_fifth_is_held_out_as_whole_topics():
    cases = questions(60, 4) + questions(5, 4, "injection") + questions(5, 4, "refusal")
    cases[0]["suspect"] = "it failed"
    held = held_after(cases)
    normal = [c for c in cases if c["category"] == "grounded" and not c["suspect"]]
    assert abs(len(held) - HELD_SHARE * len(normal)) <= 2
    assert {c["held_out"] for c in held} == {"topic"} and {c["category"] for c in held} == {"grounded"}
    topics = {c["group_key"] for c in held}
    assert len(topics) >= 10 and all(c.get("held_out") for c in normal if c["group_key"] in topics)
    assert chosen(questions(60, 4)) == chosen(questions(60, 4)) != chosen(questions(60, 4), seed=8)


def test_with_few_topics_some_wordings_of_each_are_held_out():
    cases = questions(20, 9)
    cases[0]["suspect"] = "it failed"
    held = held_after(cases)
    assert len(held) == round(179 * HELD_SHARE) and {c["held_out"] for c in held} == {"wording"}
    assert len({c["group_key"] for c in held}) == 20 and not cases[0].get("held_out")
    # Every topic is still asked about where everyone sees it.
    assert len({c["group_key"] for c in cases if not c.get("held_out")}) == 20
    assert chosen(questions(20, 9)) == chosen(questions(20, 9)) != chosen(questions(20, 9), seed=8)
    assert held_after(questions(10, 1)) == []  # the only wording of a topic is never taken


def test_a_question_inside_another_wording_is_never_held_out():
    wordings = ["When do you open?", "Hi. When do you open?", "When do you open? Thanks.", "Opening time, please?"]
    for seed in range(20):
        cases = questions(1, 4)
        for c, text in zip(cases, wordings):
            c["input"]["message"] = text
        assert "When do you open?" not in [c["input"]["message"] for c in held_after(cases, seed)]


def test_a_suite_made_with_held_out_questions_names_them_nowhere(repo, mock_app, monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "test-key-123")
    app_id = repo.create_app("mock", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)
    suite, meta = generate(repo, app_id, mock_app, held_out=True)
    held = repo.list_cases(suite, held_out=True)
    seen = repo.list_cases(suite)
    assert meta["held_out"] == len(held) > 0 and all(c["excluded"] and is_held_out(c) for c in held)
    normal = [c for c in seen + held if c["category"] in ("grounded", "consistency", "multilingual")
              and not c.get("suspect_reason")]
    assert 0.15 <= len(held) / len(normal) <= 0.25
    assert meta["held_out_by"] == "wording"  # the mock app has too few facts for whole topics
    assert final_check.size(repo, suite) == {"held_out": len(held), "topics": len({c["group_key"] for c in held}),
                                             "held_out_by": "wording", "can_judge": True}
    told = json.dumps(meta, ensure_ascii=False, default=str)
    for c in held:
        assert c["input"]["message"] not in told

    plain_app = repo.create_app("mock2", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)
    plain, plain_meta = generate(repo, plain_app, mock_app)
    assert "held_out" not in plain_meta and repo.list_cases(plain, held_out=True) == []

    # A copy keeps them held out.
    options = Options(seed_text=MOCK_SEED, use_llm=False, copy_of=suite)
    copy = create_suite_shell(repo, app_id, None, options)
    asyncio.run(fill_suite(repo, copy, options, None, factory(mock_app)))
    assert {c["input"]["message"] for c in repo.list_cases(copy, held_out=True)} \
        == {c["input"]["message"] for c in held}
