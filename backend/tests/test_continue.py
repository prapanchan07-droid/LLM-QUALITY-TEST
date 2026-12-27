"""Continue a run on another day, and the settings each run was sent with (T17b).
For the statements on Postgres see test_postgres_repository.py."""

import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_adapter_factory, get_repository
from app.core.comparator import ComparisonError, compare_runs
from app.core.evaluator import evaluate_run
from app.core.run_settings import CONTEXT, MAX_TEXT, as_started, differences, snapshot, why_not_again
from app.core.runner import build_adapter, continue_run, create_run, execute_run
from app.gate.gate import evaluate
from app.main import app as platform_app
from fake_repo import FakeRepository

GATE = Path(__file__).resolve().parents[2] / "scripts" / "qe_gate.py"
spec = importlib.util.spec_from_file_location("qe_gate_settings", GATE)
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

KEY, URL = "unit-test-key-1234567890", "https://bot.example/secret-path/chat"


def body(prompt="Be brief.", model="small-1"):
    return {"model": model, "messages": [{"role": "system", "content": prompt},
                                         {"role": "user", "content": "{{question}}"}]}


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("BOT_TEST_KEY", KEY)


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def sent():
    """The bodies of the questions, in order."""
    return []


@pytest.fixture
def factory(sent):
    """The platform's own adapter, with an app that answers in process."""
    def answer(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"reply": "Hello there"})

    def build(app):
        adapter = build_adapter(app)
        adapter._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        return adapter
    return build


@pytest.fixture
def bot(repo):
    """An app that may get 7 messages a day, a version and a suite with 5 questions."""
    app = repo.create_app("bot", URL, "BOT_TEST_KEY", {"http": {"body": body()}}, 7)
    suite = repo.create_suite(app, "s", "base", [
        {"category": "c", "input": {"message": f"q{i}", "language": "en"},
         "expected": {"language": "en"}} for i in range(5)])
    return {"app": app, "version": repo.create_version(app, "v1", None), "suite": suite}


def start(repo, bot, factory, repeats=2):
    run_id = create_run(repo, bot["version"], bot["suite"], repeats=repeats)
    asyncio.run(execute_run(repo, run_id, factory))
    return run_id


def go_on(repo, run_id, factory):
    count = continue_run(repo, repo.get_run(run_id))
    asyncio.run(execute_run(repo, run_id, factory))
    return count


def change(repo, bot, **settings):
    http = repo.get_app(bot["app"])["profile"]["http"]
    repo.update_app(bot["app"], {"profile": {"http": {**http, **settings}}})


# --- continue

def test_only_questions_without_a_result_are_sent(repo, bot, factory, sent):
    run_id = start(repo, bot, factory)
    first = repo.get_run(run_id)
    assert (first["status"], len(sent)) == ("failed", 7)
    assert first["error"].endswith("The run can be continued")
    kept = {r["id"]: r["created_at"] for r in repo.list_results(run_id)}

    repo.today += 1
    assert go_on(repo, run_id, factory) == 3

    run = repo.get_run(run_id)
    assert (run["status"], run["error"], run["started_at"]) == ("completed", None, first["started_at"])
    results = repo.list_results(run_id)
    assert len(sent) == len(results) == 10
    assert len({(r["test_case_id"], r["repeat_index"]) for r in results}) == 10
    assert kept.items() <= {r["id"]: r["created_at"] for r in results}.items()


def test_it_can_take_several_days(repo, bot, factory, sent):
    run_id = start(repo, bot, factory, repeats=4)
    for left in (13, 6):
        repo.today += 1
        assert go_on(repo, run_id, factory) == left
    assert repo.get_run(run_id)["status"] == "completed" and len(sent) == 20
    assert repo.count_results([run_id])[run_id]["days"] == ["2026-01-01", "2026-01-02", "2026-01-03"]


def test_replies_with_an_error_are_not_sent_again(repo, bot, factory, sent):
    run_id = start(repo, bot, factory)
    for result in repo.list_results(run_id):
        result["error"] = "HTTP 503"
    repo.today += 1
    assert go_on(repo, run_id, factory) == 3


@pytest.mark.parametrize("prepare, why", [
    (lambda repo, bot, run: run.update(status="running"), "has not finished"),
    (lambda repo, bot, run: run.update(status="pending"), "has not finished"),
    (lambda repo, bot, run: run.update(evaluation_status="running"), "is being evaluated"),
    (lambda repo, bot, run: repo.add_cases(bot["suite"], [{"category": "c", "input": {"message": "new"},
                                                           "expected": {}}]), "suite was changed"),
    (lambda repo, bot, run: repo.update_app(bot["app"], {"endpoint_url": "https://other.example/"}),
     "another address"),
    (lambda repo, bot, run: setattr(repo, "today", 0), "no message to this app is left for today: 7 of 7"),
    (lambda repo, bot, run: run["connection_settings"].update(key_prefix="[REDACTED]"), "held the app's key"),
    (lambda repo, bot, run: setattr(repo, "restart_run", lambda run_id: False), "by somebody else"),
])
def test_when_a_run_cannot_be_continued(repo, bot, factory, sent, prepare, why):
    run_id = start(repo, bot, factory)
    repo.today += 1
    prepare(repo, bot, repo.runs[run_id])
    before = dict(repo.runs[run_id])
    with pytest.raises(ValueError, match=why):
        continue_run(repo, repo.get_run(run_id))
    assert repo.runs[run_id] == before and len(sent) == 7


def test_a_complete_run_has_nothing_to_continue(repo, bot, factory):
    run_id = start(repo, bot, factory, repeats=1)
    with pytest.raises(ValueError, match="every question of the run has its result"):
        continue_run(repo, repo.get_run(run_id))


def test_the_endpoint(repo, bot, factory, sent):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory
    try:
        api = TestClient(platform_app)
        run_id = start(repo, bot, factory)
        refused = api.post(f"/runs/{run_id}/continue")
        assert refused.status_code == 409 and "is left for today" in refused.json()["detail"]
        assert api.get(f"/runs/{run_id}").json()["reply_days"] == ["2026-01-01"]

        repo.today += 1
        accepted = api.post(f"/runs/{run_id}/continue")
        assert (accepted.status_code, accepted.json()) == (
            202, {"id": run_id, "status": "pending", "missing": 3})

        run = api.get(f"/runs/{run_id}").json()
        assert (run["status"], run["incomplete"], run["counts"]) == (
            "completed", False, {"results": 10, "errors": 0})
        assert run["reply_days"] == ["2026-01-01", "2026-01-02"]
        assert api.get("/runs").json()[0]["reply_days"] == run["reply_days"]
        assert api.post(f"/runs/{run_id}/continue").status_code == 409
        assert api.post(f"/runs/{bot['app']}/continue").status_code == 404
    finally:
        platform_app.dependency_overrides.clear()


# --- after it was continued

def test_a_continued_run_must_be_evaluated_again(repo, bot, factory):
    baseline = start(repo, bot, factory, repeats=1)
    repo.today += 1
    run_id = start(repo, bot, factory)
    for each in (baseline, run_id):
        evaluate_run(repo, each, use_judge=False)
    assert compare_runs(repo, baseline, run_id)["runs"]["candidate"]["incomplete"]

    repo.today += 1
    continue_run(repo, repo.get_run(run_id))
    assert repo.get_run(run_id)["evaluation_status"] is None
    # Not while it is running, although all replies so far have scores ...
    with pytest.raises(ComparisonError, match="not since it was continued"):
        compare_runs(repo, baseline, run_id)
    asyncio.run(execute_run(repo, run_id, factory))
    # ... and not with replies that have none.
    with pytest.raises(ComparisonError, match="not since it was continued"):
        compare_runs(repo, baseline, run_id)

    evaluate_run(repo, run_id, use_judge=False)
    report = compare_runs(repo, baseline, run_id)
    days = "2 days (2026-01-02, 2026-01-03): the app may have changed in between"
    assert f"the replies of the candidate run come from {days}" in report["warnings"]
    assert report["runs"]["candidate"]["reply_days"] == ["2026-01-02", "2026-01-03"]
    assert "reply_days" not in report["runs"]["baseline"]
    assert any(days in warning for warning in evaluate(report)["warnings"])
    assert not any("the replies of the baseline" in warning for warning in report["warnings"])


# --- the settings of a run

def test_a_run_keeps_the_settings_it_began_with(repo, bot, factory, sent):
    run_id = start(repo, bot, factory)
    change(repo, bot, body=body("Be long.", "big-2"), timeout_s=99, headers={"X-New": "1"},
           requests_per_minute=600, max_parallel=1, health_url="https://bot.example/up")
    repo.today += 1
    go_on(repo, run_id, factory)

    assert {(s["model"], s["messages"][0]["content"]) for s in sent} == {("small-1", "Be brief.")}
    stored = repo.get_run(run_id)["connection_settings"]
    assert (stored["body"], stored["timeout_s"], stored["max_parallel"]) == (body(), 30, 4)
    # How fast to send is decided today.
    app = as_started(repo.get_app(bot["app"]), stored)["profile"]["http"]
    assert (app["timeout_s"], app["headers"], app["max_parallel"], app["requests_per_minute"],
            app["health_url"]) == (30, {}, 1, 600, "https://bot.example/up")


def test_a_run_from_before_settings_were_stored_goes_on_with_those_of_today(repo, bot, factory, sent):
    run_id = start(repo, bot, factory)
    repo.runs[run_id]["connection_settings"] = None
    change(repo, bot, body=body(model="big-2"))
    repo.today += 1
    go_on(repo, run_id, factory)
    assert [s["model"] for s in sent] == ["small-1"] * 7 + ["big-2"] * 3
    assert repo.get_run(run_id)["connection_settings"] is None  # not true for the first 7


def test_neither_key_nor_address_is_stored_or_returned(repo, bot, factory, monkeypatch):
    change(repo, bot, body=body(f"The key is {KEY}."), health_url="https://bot.example/secret-health")
    run_id = start(repo, bot, factory)
    text = json.dumps(repo.runs[run_id], default=str)
    for private in (KEY, "secret-path", "secret-health", "BOT_TEST_KEY"):
        assert private not in text
    assert "The key is [REDACTED]." in text

    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        shown = TestClient(platform_app).get(f"/runs/{run_id}").json()["connection_settings"]
        listed = TestClient(platform_app).get("/runs").json()[0]
    finally:
        platform_app.dependency_overrides.clear()
    assert "endpoint_url" not in shown and "health_url" not in shown and "connection_settings" not in listed
    assert shown["body"]["model"] == "small-1" and shown["key_header"] == "Authorization"


def test_apps_without_settings_store_the_defaults(repo):
    app = {"endpoint_url": URL, "auth_env_var": "BOT_TEST_KEY", "profile": None}
    stored = snapshot(app, None)
    assert stored["request"] == {"message": "message", "language": "language"} and stored["body"] is None
    assert why_not_again(app, stored) is None and why_not_again(app, None) is None
    assert as_started(app, None) == app


# --- what differs between two runs

def listed(before, after):
    return {c["setting"]: (c["baseline"], c["candidate"]) for c in differences(before, after)}


def test_each_changed_setting_is_listed_with_both_values():
    before = {"body": body(), "timeout_s": 30, "headers": {}, "requests_per_minute": None}
    assert listed(before, before) == {}
    after = {"body": {**body("Be kind.", "big-2"), "temperature": 0}, "timeout_s": 60,
             "headers": {"X-Env": "test"}, "requests_per_minute": 10}
    assert listed(before, after) == {
        "body.model": ("small-1", "big-2"), "body.messages.0.content": ("Be brief.", "Be kind."),
        "body.temperature": (None, 0), "timeout_s": (30, 60), "headers.X-Env": (None, "test"),
        "requests_per_minute": (None, 10)}


@pytest.mark.parametrize("before, after, found", [
    ({"body": None}, {"body": {"q": "{{question}}"}}, {"body.q": (None, "{{question}}")}),
    ({"a": "text"}, {"a": [{"type": "text"}]}, {"a": ("text", None), "a.0.type": (None, "text")}),
    ({"a": [1, 2]}, {"a": [1]}, {"a.1": (2, None)}),
    ({"a": 0}, {"a": {"b": False}}, {"a": (0, None), "a.b": (None, False)}),
    ({"a": []}, {"a": {}}, {"a": ([], {})}),
    ({"a": {}}, {"a": {"b": 1}}, {"a.b": (None, 1)}),
    ({"a": {"b": None}}, {"a": {}}, {"a.b": (None, None)}),
    ({"endpoint_url": "1f"}, {"endpoint_url": "2e"}, {"endpoint_url": (None, None)}),
])
def test_changes_of_the_structure(before, after, found):
    assert listed(before, after) == found
    assert listed(after, before) == {name: pair[::-1] for name, pair in found.items()}


def test_of_a_long_text_only_the_changed_part_is_shown():
    start, end = "a" * 1000, "z" * 1000
    before, after = listed({"p": f"{start} 30 days {end}"}, {"p": f"{start} 45 days {end}"})["p"]
    around = f"…{'a' * (CONTEXT - 1)} {{}} days {'z' * (CONTEXT - 6)}…"
    assert (before, after) == (around.format(30), around.format(45))

    # One long change is cut, a text that is added or shortened too.
    before, after = listed({"p": "x" * 900}, {"p": "y" * 900})["p"]
    assert (before, after) == ("x" * MAX_TEXT + "…", "y" * MAX_TEXT + "…")
    assert listed({"p": None}, {"p": "y" * 900})["p"] == (None, "y" * MAX_TEXT + "…")
    before, after = listed({"p": start}, {"p": start + "a"})["p"]  # the same before and after it
    assert (before, after) == ("…" + "a" * CONTEXT, "…" + "a" * (CONTEXT + 1))
    before, after = listed({"p": start}, {"p": start + "More."})["p"]
    assert (before, after) == ("…" + "a" * CONTEXT, "…" + "a" * CONTEXT + "More.")
    short, long = listed({"p": "Be brief."}, {"p": "Be brief. " + end})["p"]
    assert short == "Be brief." and long.startswith("Be brief. zz") and long.endswith("z…")


def test_unknown_settings_are_not_called_equal():
    assert differences(None, {}) is differences({}, None) is differences(None, None) is None


def compared(repo, bot, factory, **settings):
    """A comparison of two runs, with other settings for the second one."""
    repo.update_app(bot["app"], {"daily_limit": 1000})
    runs = [start(repo, bot, factory, repeats=3)]
    change(repo, bot, **settings)
    runs.append(start(repo, bot, factory, repeats=3))
    for run_id in runs:
        evaluate_run(repo, run_id, use_judge=False)
    return compare_runs(repo, *runs)


def test_a_comparison_lists_the_settings_that_differ(repo, bot, factory):
    report = compared(repo, bot, factory, body=body("Answer in English only.", "big-2"))
    assert report["settings_changed"] == [
        {"setting": "body.model", "baseline": "small-1", "candidate": "big-2"},
        {"setting": "body.messages.0.content", "baseline": "Be brief.",
         "candidate": "Answer in English only."}]
    for run in repo.runs.values():
        run["connection_settings"] = None
    assert compare_runs(repo, *repo.runs)["settings_changed"] is None


# --- the command line

def printed(report, capsys, tmp_path, style):
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    assert cli.main(["--report", str(path), "--format", style]) in (0, 1)
    return capsys.readouterr().out


@pytest.mark.parametrize("style", ["text", "markdown", "json"])
def test_the_command_line_never_prints_a_prompt(repo, bot, factory, capsys, tmp_path, style):
    """Its output may end up in the public log of a CI job."""
    report = compared(repo, bot, factory, headers={"X-Long": "a" * 61, "X-Script": "x1-test"}, body={
        **body("The code is ZEBRA.", "openai/big-2:free"), "note": "短く答えて", "user_token": "abc123"})
    out = printed(report, capsys, tmp_path, style)
    for name in ("messages.0.content", "note", "user_token", "model"):
        assert f"body.{name}" in out
    assert "openai/big-2:free" in out and "x1-test" in out and "headers.X-Long" in out
    for private in ("ZEBRA", "Be brief", "aaaa", "短", r"\u77ed", "abc123"):
        assert private not in out


def test_the_settings_in_text_and_markdown(repo, bot, factory, capsys, tmp_path):
    report = compared(repo, bot, factory)
    assert "Connection settings" not in printed(report, capsys, tmp_path, "text")  # nothing differs
    report["settings_changed"] = [
        {"setting": "body.model", "baseline": "a-1", "candidate": "org/b.2"},
        {"setting": "body.a|b\n`c`", "baseline": None, "candidate": 0.5},
        {"setting": "headers.X-Env", "baseline": "test", "candidate": ""},
        {"setting": "endpoint_url", "baseline": None, "candidate": None}]

    assert printed(report, capsys, tmp_path, "text").endswith("""
Connection settings that differ, baseline -> candidate:
  body.model: a-1 -> org/b.2
  body.a|b `c`: (not set) -> 0.5
  headers.X-Env: test -> ""
  endpoint_url: changed, not printed here
""")
    assert """
### Connection settings that differ

| Setting | Baseline | Candidate |
|---|---|---|
| ` body.model ` | ` a-1 ` | ` org/b.2 ` |
| `` body.a\\|b `c` `` | (not set) | ` 0.5 ` |
| ` headers.X-Env ` | ` test ` | ` "" ` |
| ` endpoint_url ` | (not printed) | (not printed) |

### Reasons
""" in printed(report, capsys, tmp_path, "markdown")


@pytest.mark.parametrize("style", ["text", "markdown"])
def test_many_or_unknown_settings(repo, bot, factory, capsys, tmp_path, style):
    report = compared(repo, bot, factory)
    report["settings_changed"] = [
        {"setting": f"body.{i}", "baseline": i, "candidate": i + 1} for i in range(23)]
    out = printed(report, capsys, tmp_path, style)
    assert "body.19" in out and "body.20" not in out and "3 more: see settings_changed" in out
    report["settings_changed"] = None
    assert "Not known: at least one of the runs is older" in printed(report, capsys, tmp_path, style)
    del report["settings_changed"]  # a report saved before T17b
    assert "Connection settings" not in printed(report, capsys, tmp_path, style)
