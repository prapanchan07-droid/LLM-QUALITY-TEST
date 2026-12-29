"""Gate policy, API, CLI and markdown (T08). No network."""

import asyncio
import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_adapter_factory, get_repository
from app.core.comparator import MIN_CASES, MIN_GROUPS, compare_metric
from app.core.evaluator import evaluate_run
from app.core.runner import run_suite
from app.gate import gate as gate_module
from app.gate.gate import (
    DEFAULT_POLICY, FEW_STEADY, GateError, evaluate, judge_can_block, make_policy,
)
from app.judge.rules import RULE_VERSION
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
KEY = "unit-test-admin-key-1234567890"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


seed_demo, cli = load("seed_demo"), load("qe_gate")


def test_the_command_line_needs_only_httpx():
    """The gate action installs nothing else (.github/actions/qe-gate)."""
    code = (
        "import sys, httpx; before = set(sys.modules); sys.path.insert(0, 'scripts'); import qe_gate; "
        "print(sorted({name.partition('.')[0] for name, module in sys.modules.items() if name not in "
        "before and 'site-packages' in (getattr(module, '__file__', None) or '')}))")
    done = subprocess.run([sys.executable, "-c", code], cwd=SCRIPTS.parent, capture_output=True,
                          text=True, check=True)
    assert done.stdout.strip() == "[]"


# --- synthetic reports -------------------------------------------------------

def metric(verdict="no_change", delta=0.0, cases=20, flaky_in=()):
    side = {"passed": 20, "total": 20, "pass_rate": 1.0, "ci": [0.8, 1.0]}
    return {
        "verdict": verdict, "cases_scored": cases, "delta": delta,
        "delta_ci": [delta - 0.01, delta + 0.01], "baseline": side, "candidate": side,
        "cases": [{"test_case_id": f"c{i}", "flaky_in": list(f)} for i, f in enumerate(flaky_in)],
    }


def report(metrics=None, attempts=100, infra=0, config=0, incomplete=False, cases=20):
    side = lambda i, c, inc: ({"attempts": attempts, "incomplete": inc},
                              {"infra_error": i, "config_error": c})
    base, cand = side(0, 0, False), side(infra, config, incomplete)
    return {
        "baseline_run_id": "b", "candidate_run_id": "c", "confidence": 0.95,
        "cases_compared": cases, "warnings": [],
        "metrics": metrics or {"contains": metric()},
        "runs": {"baseline": base[0], "candidate": cand[0]},
        "excluded": {"baseline": base[1], "candidate": cand[1]},
    }


def test_a_pass_that_rests_on_few_steady_questions_says_so():
    def steady(verdict="no_change", cases=8, groups=7, of=15):
        return {**metric(verdict, cases=cases, flaky_in=[()] * of), "groups_scored": groups}

    def evaluate(report, policy=None):  # without the note about older comparisons
        return gate_module.evaluate({**report, "single_failures": None}, policy)

    sentence = ("for 'contains' (required facts were in the reply), this pass rests on only 8 of 15 "
                "questions, about 7 facts or topics, because the answers to the others vary. Only "
                "large changes can be seen")
    fine = metric()
    assert evaluate(report({"contains": steady(), "language": fine})) == {
        "verdict": "pass", "reasons": [], "warnings": [sentence]}
    assert evaluate(report({"contains": steady("improvement"), "language": fine}))["warnings"] == [sentence]
    # Ten questions about nine facts are few as well; ten about ten are not.
    assert "only 10 of 15 questions, about 9" in evaluate(report({"contains": steady(cases=10, groups=9)}))["warnings"][0]
    assert evaluate(report({"contains": steady(cases=10, groups=10)}))["warnings"] == []
    # Not a pass, not gated, or no verdict at all.
    blocked = evaluate(report({"contains": steady(), "language": worse}))
    assert blocked["verdict"] == "block" and blocked["warnings"] == []
    judged = evaluate(report({"language": fine, "correctness": steady()}))
    assert not any("rests on" in w for w in judged["warnings"])
    unsure = evaluate(report({"contains": steady("inconclusive"), "language": fine}), {"on_inconclusive": "warn"})
    assert unsure["verdict"] == "pass" and not any("rests on" in w for w in unsure["warnings"])
    assert FEW_STEADY == MIN_CASES == MIN_GROUPS


worse = metric("regression", -0.4)


def judged_metric(groups, cases=None, verdict="regression"):
    return {**metric(verdict, -0.4 if verdict == "regression" else 0.0, cases=cases or groups),
            "groups_scored": groups}


few = metric("inconclusive", 0.0, cases=4)
flaky = lambda n, before=0: {
    "contains": metric(flaky_in=[["candidate"]] * n + [["baseline"]] * before)}

TABLE = [
    ("healthy", report(), {}, "pass", []),
    *[(f"{m} regression", report({m: worse}), {}, "block", ["regression"])
      for m in DEFAULT_POLICY["gated_metrics"]],
    ("improvement", report({"contains": metric("improvement", 0.4)}), {}, "pass", []),
    ("latency never gates", report({"contains": metric(), "latency": worse}), {}, "pass", []),
    ("latency cannot be inconclusive", report({"contains": metric(), "latency": few}), {}, "pass", []),
    ("faithfulness regression, 30 groups", report({"contains": metric(), "faithfulness": judged_metric(30)}), {}, "block", ["judge_regression"]),
    ("faithfulness regression, 29 groups", report({"contains": metric(), "faithfulness": judged_metric(29, cases=60)}), {}, "pass", []),
    ("correctness never blocks", report({"contains": metric(), "correctness": judged_metric(100)}), {}, "pass", []),
    ("nor when a policy lists only it", report({"contains": metric(), "correctness": judged_metric(100)}), {"judge_metrics": ["correctness"]}, "pass", []),
    ("faithfulness left out by a policy", report({"contains": metric(), "faithfulness": judged_metric(100)}), {"judge_metrics": []}, "pass", []),
    ("judge threshold raised", report({"contains": metric(), "faithfulness": judged_metric(35)}), {"min_judged_groups": 40}, "pass", []),
    ("case threshold raised", report({"contains": metric(), "faithfulness": judged_metric(35)}), {"min_judged_cases": 50}, "pass", []),
    ("judge too few is not inconclusive", report({"contains": metric(), "correctness": few}), {}, "pass", []),
    ("inconclusive", report({"contains": metric(), "language": few}), {}, "block", ["inconclusive"]),
    ("inconclusive warn", report({"language": few}), {"on_inconclusive": "warn"}, "pass", []),
    ("inconclusive pass", report({"language": few}), {"on_inconclusive": "pass"}, "pass", []),
    ("nothing gated was scored", report({"latency": metric()}), {}, "block", ["inconclusive"]),
    ("incomplete", report(incomplete=True), {}, "block", ["incomplete_run"]),
    ("incomplete allowed", report(incomplete=True), {"on_incomplete": "warn"}, "pass", []),
    ("infra at 10%", report(infra=10), {}, "pass", []),
    ("infra over 10%", report(infra=11), {}, "block", ["infra_errors"]),
    ("infra threshold raised", report(infra=11), {"max_infra_error_rate": 0.2}, "pass", []),
    ("config error", report(config=1), {}, "block", ["config_errors"]),
    ("config error allowed", report(config=1), {"on_config_errors": "pass"}, "pass", []),
    ("new flaky at 10%", report(flaky(2)), {}, "pass", []),
    ("new flaky over 10%", report(flaky(3)), {}, "block", ["new_flaky_cases"]),
    ("new flaky, but as many before", report(flaky(9, 7)), {}, "pass", []),
    ("new flaky, clearly more than before", report(flaky(9, 6)), {}, "block", ["new_flaky_cases"]),
    ("the baseline was less stable", report(flaky(2, 9)), {}, "pass", []),
    ("flaky in both is not new", report({"contains": metric(flaky_in=[["baseline", "candidate"]] * 9)}), {}, "pass", []),
    ("metric not gated by override", report({"contains": metric(), "language": worse}), {"gated_metrics": ["contains"]}, "pass", []),
]


@pytest.mark.parametrize("name,data,policy,verdict,codes", TABLE, ids=[t[0] for t in TABLE])
def test_policy(name, data, policy, verdict, codes):
    result = evaluate(data, policy)

    assert (result["verdict"], [r["code"] for r in result["reasons"]]) == (verdict, codes)
    assert evaluate(copy.deepcopy(data), policy) == result


def test_reasons_name_metric_change_and_range():
    reason = evaluate(report({"language": worse}))["reasons"][0]

    assert reason["metric"] == "language" and reason["severity"] == "high"
    assert "-40 points (95% range -41 to -39)" in reason["message"]


def test_new_flaky_cases_are_counted_over_all_metrics_and_against_the_baseline():
    # One case can be flaky in two metrics: it counts once per run.
    twice = {"contains": metric(flaky_in=[["candidate"]] * 5 + [["baseline"]] * 2
                                + [["baseline", "candidate"]]),
             "language": metric(flaky_in=[["candidate"]] * 4)}
    message = evaluate(report(twice, attempts=40))["reasons"][0]["message"]
    assert message == ("5 of 20 cases sometimes pass and sometimes fail in the candidate only, "
                       "and 2 in the baseline only")
    once = evaluate(report(flaky(3), attempts=20))["reasons"][0]["message"]
    assert "and none in the baseline only. The baseline has one reply per question" in once


def test_ungated_regression_is_warned_and_an_improvement_hides_nothing():
    result = evaluate(report({"contains": metric("improvement", 0.4), "language": few, "latency": worse}))

    assert result["verdict"] == "block" and [r["code"] for r in result["reasons"]] == ["inconclusive"]
    assert "language" in result["reasons"][0]["message"]
    assert "Reported, not gated" in " ".join(result["warnings"])


@pytest.mark.parametrize("policy", [
    {"on_inconclusiv": "warn"}, {"on_inconclusive": "maybe"}, {"gated_metrics": []},
    {"gated_metrics": ["latency"]}, {"max_infra_error_rate": 2}, {"confidence": True},
])
def test_bad_policy_is_rejected(policy):
    with pytest.raises(GateError):
        make_policy(policy)


def test_a_report_without_run_facts_cannot_be_gated():
    old = report()
    del old["runs"]
    with pytest.raises(GateError):
        evaluate(old)


def test_a_worse_correctness_is_the_first_warning():
    base = {**report({"contains": metric(), "correctness": judged_metric(100)}), "warnings": ["something else"],
            "single_failures": None}
    result = gate_module.evaluate(base)
    assert result["verdict"] == "pass" and result["reasons"] == []
    first = result["warnings"][0]
    assert first.startswith("READ BEFORE YOU RELEASE: 'correctness'") and "-40 points" in first
    assert "does not block" in first and "something else" in result["warnings"]
    # Also when a policy does not list it, and also with too few groups to block anything.
    assert gate_module.evaluate(base, {"judge_metrics": []})["warnings"][0] == first
    steady = {**base, "metrics": {"contains": metric(), "correctness": judged_metric(100, verdict="no_change")}}
    assert not any("READ BEFORE" in w for w in gate_module.evaluate(steady)["warnings"])


def test_a_faithfulness_regression_under_30_groups_says_why_it_passes():
    result = gate_module.evaluate({**report({"contains": metric(), "faithfulness": judged_metric(12, cases=40)}),
                                   "single_failures": None})
    assert result["verdict"] == "pass"
    text = " ".join(result["warnings"])
    assert "'faithfulness'" in text and "Reported, not gated" in text
    assert "40 judged case(s) about 12 facts or topics" in text and "about 30" in text


def test_the_judge_minimum_cannot_be_lowered():
    assert DEFAULT_POLICY["min_judged_groups"] == 30
    with pytest.raises(GateError, match="min_judged_groups"):
        make_policy({"min_judged_groups": 29})
    assert make_policy({"min_judged_groups": 50})["min_judged_groups"] == 50


# --- API and CLI against the mock app ----------------------------------------

@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "unit-test-mock-key-0987654321")


@pytest.fixture
def setup():
    repo, mock = FakeRepository(), create_app()
    ids = seed_demo.seed(repo)
    ids["comparison_suite_id"] = seed_demo.seed_comparison_suite(
        repo, repo.find_app(seed_demo.APP_NAME)["id"])
    factory = lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.ASGITransport(app=mock))
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory
    yield repo, ids, mock, factory
    platform_app.dependency_overrides.clear()


def assert_language_blocks(reasons):
    """The wrong_language fault: the rate got worse, and questions are named (Q23)."""
    assert {r["metric"] for r in reasons} == {"language"}
    assert {r["code"] for r in reasons} == {"regression", "broken_language"}


def make_run(setup, fault=None, suite="comparison_suite_id"):
    repo, ids, mock, factory = setup
    mock.state.active_faults.clear()
    if fault:
        mock.state.active_faults.add(fault)
    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids[suite], repeats=3, repo=repo, adapter_factory=factory))
    mock.state.active_faults.clear()
    evaluate_run(repo, run_id, use_judge=False)
    return run_id


def test_gate_api(setup):
    client = TestClient(platform_app)
    base, good, bad = make_run(setup), make_run(setup), make_run(setup, "leak_prompt")
    post = lambda cand, **extra: client.post(
        "/gate", json={"baseline_run_id": base, "candidate_run_id": cand, **extra})

    passed, blocked = post(good), post(bad)

    assert (passed.status_code, passed.json()["verdict"]) == (201, "pass")
    body = blocked.json()
    assert body["verdict"] == "block"
    assert [(r["code"], r["metric"]) for r in body["reasons"]] == [
        ("regression", "not_contains"), *[("forbidden_phrase", "not_contains")] * 2]
    assert body["comparison"]["id"] == body["comparison_id"]
    assert client.get(f"/gate/{body['id']}").json() == body
    listed = client.get("/gate?limit=1").json()
    assert [(g["id"], g["verdict"]) for g in listed] == [(body["id"], "block")]
    assert client.get("/gate?limit=201").status_code == 422
    assert client.get(f"/gate/{base}").status_code == 404
    assert post(base[:-1] + ("0" if base[-1] != "0" else "1")).status_code == 404
    assert post(good, policy={"nope": 1}).status_code == 422


def through(client, seen=None):
    """A CLI transport that forwards to the in-process API."""
    def handle(request):
        if seen is not None:
            seen.append(request)
        response = client.request(
            request.method, request.url.raw_path.decode(), content=request.content,
            headers={k: v for k, v in request.headers.items() if k != "host"})
        return httpx.Response(response.status_code, content=response.content,
                              headers={"content-type": "application/json"})
    return httpx.MockTransport(handle)


def test_cli_compares_two_runs(setup, capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    client = TestClient(platform_app)
    base, good, bad = make_run(setup), make_run(setup), make_run(setup, "wrong_language")
    seen = []
    args = lambda cand: ["--api-url", "http://127.0.0.1:8000", "--baseline-run", base,
                         "--candidate-run", cand]

    assert cli.main(args(good), transport=through(client, seen)) == 0
    text = capsys.readouterr().out
    assert text.startswith("PASS") and "unjudged: 114 in the baseline, 114 in the" in text
    assert cli.main(args(bad) + ["--format", "json"], transport=through(client, seen)) == 1
    saved = capsys.readouterr().out
    assert_language_blocks(json.loads(saved)["reasons"])
    assert all(r.headers["authorization"] == f"Bearer {KEY}" for r in seen)

    # The saved JSON gates again with no API at all.
    path = tmp_path / "saved.json"
    path.write_text(saved, encoding="utf-8")
    no_api = httpx.MockTransport(lambda request: pytest.fail("no API call expected"))
    assert cli.main(["--report", str(path), "--format", "markdown"], transport=no_api) == 1
    markdown = capsys.readouterr().out
    assert markdown.startswith("## Release gate: BLOCK")
    assert "| language | 38 |" in markdown and "- **regression**: 'language'" in markdown
    assert "### Warnings" in markdown and KEY not in markdown + saved
    assert "unjudged: 114 in the baseline" in markdown
    path.write_text(json.dumps(json.loads(saved)["comparison"]), encoding="utf-8")
    assert cli.main(["--report", str(path)], transport=no_api) == 1


def test_cli_runs_the_candidate_itself(setup, capsys):
    repo, ids, mock, _ = setup
    client = TestClient(platform_app)
    base = make_run(setup)
    mock.state.active_faults.add("hallucinate")
    args = ["--api-url", "http://127.0.0.1:8000", "--baseline-run", base,
            "--suite", ids["comparison_suite_id"], "--candidate-version", ids["app_version_id"]]

    code = cli.main(args, transport=through(client), sleep=lambda s: None)

    out = capsys.readouterr()
    assert code == 1 and "'contains'" in out.out
    assert "started candidate run" in out.err and "114 of 114 results" in out.err
    assert len(repo.list_runs()) == 2


@pytest.mark.parametrize("handler,message", [
    (lambda r: httpx.Response(401, json={"detail": "no"}), "401"),
    (lambda r: httpx.Response(422, json={"detail": "runs differ"}), "runs differ"),
    (lambda r: httpx.Response(500, text="boom"), "HTTP 500"),
    (lambda r: httpx.Response(201, text="not json"), "did not return JSON"),
    (lambda r: httpx.Response(201, json={"odd": 1}), "unexpected"),
])
def test_cli_errors_exit_2_without_the_key(handler, message, capsys, monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    code = cli.main(["--api-url", "http://x.invalid", "--baseline-run", "a", "--candidate-run", "b"],
                    transport=httpx.MockTransport(handler))

    out = capsys.readouterr()
    assert code == 2 and message in out.err and out.out == ""
    assert "plain http" in out.err and KEY not in out.err


def test_cli_unreachable_bad_report_and_bad_arguments(capsys, tmp_path):
    def refuse(request):
        raise httpx.ConnectError("refused")

    args = ["--api-url", "http://127.0.0.1:1", "--baseline-run", "a", "--candidate-run", "b"]
    assert cli.main(args, transport=httpx.MockTransport(refuse)) == 2
    assert cli.main(["--report", str(tmp_path / "missing.json")]) == 2
    (tmp_path / "bad.json").write_text("[1]", encoding="utf-8")
    assert cli.main(["--report", str(tmp_path / "bad.json")]) == 2
    for argv in ([], ["--api-url", "u", "--baseline-run", "a"],
                 ["--api-url", "u", "--baseline-run", "a", "--suite", "s"]):
        with pytest.raises(SystemExit) as stopped:
            cli.main(argv)
        assert stopped.value.code == 2


def test_cli_times_out(capsys):
    def handle(request):
        if request.method == "POST":
            return httpx.Response(202, json={"id": "r"})
        return httpx.Response(200, json={"status": "running"})

    args = ["--api-url", "http://127.0.0.1:1", "--baseline-run", "a", "--suite", "s",
            "--candidate-version", "v", "--timeout", "0"]
    assert cli.main(args, transport=httpx.MockTransport(handle), sleep=lambda s: None) == 2
    assert "timed out" in capsys.readouterr().err


def test_inconclusive_reason_mentions_groups():
    few_groups = {**metric("inconclusive", cases=200), "groups_scored": 4}
    result = evaluate(report({"contains": few_groups}), make_policy({}))
    assert "200 comparable cases in 4 independent groups" in result["reasons"][0]["message"]


def test_idle_connections_are_dropped_before_the_server_closes_them():
    # uvicorn's default is 5 s. Polling at that pace reused dying connections.
    assert cli.KEEPALIVE_SECONDS < 5
    pool = cli.Api("http://127.0.0.1:1").http._transport._pool
    assert pool._keepalive_expiry == cli.KEEPALIVE_SECONDS


# --- scores of different rule versions (T12b)

def age(repo, run_id, version=1):
    for score in repo.list_scores(run_id):
        score["rule_version"] = version


@pytest.mark.parametrize("old", ["baseline", "candidate"])
def test_runs_scored_with_different_rules_are_inconclusive(setup, old):
    repo = setup[0]
    runs = {"baseline": make_run(setup), "candidate": make_run(setup, "wrong_language")}
    age(repo, runs[old])
    post = lambda **policy: TestClient(platform_app).post("/gate", json={
        "baseline_run_id": runs["baseline"], "candidate_run_id": runs["candidate"],
        "policy": policy}).json()

    body = post()

    comparison = body["comparison"]
    assert comparison["verdict"] == "inconclusive"
    assert {m["verdict"] for m in comparison["metrics"].values()} == {"inconclusive"}
    assert {m["note"] for m in comparison["metrics"].values()} == {
        "scored with different rule versions"}
    assert comparison["single_failures"] is None
    assert comparison["metrics"]["language"]["delta"] < 0  # the numbers stay visible
    assert not any(row["significant"] for row in repo.comparisons.values())
    assert body["verdict"] == "block"
    assert [r["code"] for r in body["reasons"]] == ["inconclusive"]
    text = cli.as_text(body)
    assert text.count("different versions of the rules") == 1 and "evaluate both again" in text
    # Allowed by the policy, but never silent.
    for action in ("warn", "pass"):
        allowed = post(on_inconclusive=action)
        assert allowed["verdict"] == "pass"
        assert sum("different versions of the rules" in w for w in allowed["warnings"]) == 1

    evaluate_run(repo, runs[old], use_judge=False)
    again = post()
    assert_language_blocks(again["reasons"])
    assert again["comparison"]["rule_versions"] == {
        "baseline": [RULE_VERSION], "candidate": [RULE_VERSION]}


def test_two_old_runs_and_old_reports_are_still_comparable(setup):
    repo = setup[0]
    base, cand = make_run(setup), make_run(setup)
    age(repo, base), age(repo, cand)
    body = TestClient(platform_app).post(
        "/gate", json={"baseline_run_id": base, "candidate_run_id": cand}).json()
    assert body["verdict"] == "pass"
    assert body["comparison"]["rule_versions"] == {"baseline": [1], "candidate": [1]}
    assert "rule_versions" not in report()  # saved before T12b
    assert evaluate(report())["verdict"] == "pass"


def test_the_cli_judges_only_with_permission(capsys):
    args = ["--api-url", "http://api.test", "--baseline-run", "a", "--candidate-run", "b"]
    with pytest.raises(SystemExit) as stopped:
        cli.main([*args, "--judge"])
    assert stopped.value.code == 2 and "--allow-external-llm" in capsys.readouterr().err
    assert cli.parse([*args, "--judge", "--allow-external-llm"]).allow_external_llm
    with pytest.raises(SystemExit) as stopped:
        cli.main([*args, "--judge", "--allow-external-llm", "--judge-by", "claude"])
    assert stopped.value.code == 2 and "--allow-claude" in capsys.readouterr().err
    chosen = cli.parse([*args, "--judge", "--allow-external-llm", "--judge-by", "claude", "--allow-claude"])
    assert (chosen.judge_by, chosen.allow_claude) == ("claude", True)


def test_a_judge_marked_as_not_calibrated_never_blocks():
    metric = {"cases_scored": 100, "groups_scored": 100}
    assert judge_can_block("faithfulness", metric, DEFAULT_POLICY)
    assert not judge_can_block("faithfulness", {**metric, "calibrated": False}, DEFAULT_POLICY)


# --- a range that allows no larger drop is not inconclusive (T51)

def compared(before, after, total=40, groups=None):
    """A real comparison of one gated metric: `before` and `after` of `total` pass."""
    run = lambda passing: {f"c{i:03}": [i < passing] for i in range(total)}
    # The first cases share one group; the last, which changes, is alone.
    keys = {f"c{i:03}": f"g{max(0, i - (total - groups))}" for i in range(total)} if groups else None
    return compare_metric(run(before), run(after), groups=keys)


def test_one_reply_that_got_better_does_not_block():
    # college_bot, 28 December: non_empty 39/40 then 40/40, about 38 facts or topics.
    found = compared(39, 40, groups=38)
    assert found["verdict"] == "inconclusive"  # the comparison says what it did before
    assert found["delta_ci"][0] == 0 and round(found["delta_ci"][1], 3) == 0.079

    result = evaluate(report({"non_empty": found, "contains": metric()}, cases=40))

    assert (result["verdict"], result["reasons"]) == ("pass", [])
    # Also when it is the only gated metric of the report.
    assert evaluate(report({"non_empty": found}, cases=40))["verdict"] == "pass"


def test_one_newly_failed_reply_in_40_still_blocks():
    found = compared(40, 39)
    assert found["delta_ci"][0] < -0.05

    result = evaluate(report({"non_empty": found, "contains": metric()}, cases=40))

    assert [r["code"] for r in result["reasons"]] == ["inconclusive"]
    assert "non_empty (40 comparable cases" in result["reasons"][0]["message"]


@pytest.mark.parametrize("found", [
    compared(8, 9, total=9),                  # too few cases
    compared(39, 40, groups=9),               # too few groups
    {**compared(39, 40), "cases_scored": 9},  # too few that are not flaky
    {**compared(39, 40), "groups_scored": 9},
    {**compared(39, 40), "note": "judged by different models"},
    {**compared(39, 40), "delta_ci": None},
], ids=["cases", "groups", "steady cases", "steady groups", "note", "no range"])
def test_without_enough_to_go_on_a_rise_still_blocks(found):
    result = evaluate(report({"non_empty": found, "contains": metric()}, cases=40))

    assert [r["code"] for r in result["reasons"]] == ["inconclusive"]


def test_the_allowed_drop_is_the_comparisons_min_effect():
    found = {**compared(39, 40), "delta_ci": [-0.06, 0.08]}
    wide = report({"non_empty": found}, cases=40)
    assert evaluate(wide)["verdict"] == "block"
    assert evaluate({**wide, "min_effect": 0.10})["verdict"] == "pass"
    exactly = report({"non_empty": {**found, "delta_ci": [-0.05, 0.08]}}, cases=40)
    assert evaluate(exactly)["verdict"] == "pass"
