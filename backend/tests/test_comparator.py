"""Known-answer comparisons. No network, no LLM."""

import asyncio
import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_repository
from app.core.comparator import (
    ComparisonError, compare_metric, compare_runs, two_proportion, wilson,
)
from app.core.evaluator import evaluate_run
from app.core.runner import run_suite
from app.gate.gate import evaluate as evaluate_gate
from app.judge.rules import RULE_VERSION
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository

spec = importlib.util.spec_from_file_location(
    "seed_demo_cmp", Path(__file__).resolve().parents[2] / "scripts" / "seed_demo.py"
)
seed_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed_demo)


def cases(total, passing, repeats=1):
    return {f"c{i:03}": [i < passing] * repeats for i in range(total)}


def test_identical_runs_are_no_change():
    result = compare_metric(cases(40, 36), cases(40, 36))

    assert (result["verdict"], result["delta"], result["delta_ci"]) == ("no_change", 0, [0, 0])


def test_a_large_drop_is_a_regression_and_the_mirror_an_improvement():
    drop = compare_metric(cases(40, 36), cases(40, 24))
    rise = compare_metric(cases(40, 24), cases(40, 36))

    assert drop["verdict"] == "regression"
    assert drop["delta"] == pytest.approx(-0.3)
    assert drop["delta_ci"][1] < 0
    assert rise["verdict"] == "improvement"


def test_a_small_drop_on_few_cases_is_inconclusive():
    result = compare_metric(cases(20, 18), cases(20, 17))

    assert result["verdict"] == "inconclusive"
    assert result["delta"] == pytest.approx(-0.05)


def test_fewer_than_ten_cases_is_always_inconclusive():
    result = compare_metric(cases(9, 9), cases(9, 0))

    assert result["verdict"] == "inconclusive"
    assert "too few cases" in result["note"]


def test_min_effect_and_confidence_change_the_verdict():
    assert compare_metric(cases(40, 36), cases(40, 24), min_effect=0.5)["verdict"] == "no_change"  # within 0.5
    wide = compare_metric(cases(40, 36), cases(40, 24), confidence=0.99)["delta_ci"]
    narrow = compare_metric(cases(40, 36), cases(40, 24), confidence=0.80)["delta_ci"]
    assert wide[0] < narrow[0] and wide[1] > narrow[1]


def test_wilson_matches_hand_computed_values():
    # z = 1.959964. p=0.9, n=10: centre 1.092073, half 0.239..., scale 1.384146
    assert wilson(9, 10) == pytest.approx([0.5958, 0.9821], abs=1e-4)
    assert wilson(50, 100) == pytest.approx([0.4038, 0.5962], abs=1e-4)
    assert wilson(10, 10) == pytest.approx([0.7225, 1.0], abs=1e-4)
    assert wilson(0, 10) == pytest.approx([0.0, 0.2775], abs=1e-4)


def test_two_proportion_interval():
    # -0.3 +/- 1.959964 * sqrt(0.9*0.1/40 + 0.6*0.4/40)
    assert two_proportion((36, 40), (24, 40)) == pytest.approx([-0.4781, -0.1219], abs=1e-4)


def test_fixed_seed_repeats_exactly():
    first = compare_metric(cases(30, 27), cases(30, 20))

    assert compare_metric(cases(30, 27), cases(30, 20)) == first


def test_flaky_cases_are_reported_and_left_out_of_the_verdict():
    base = cases(12, 12, repeats=3)
    cand = {**cases(12, 12, repeats=3), "c000": [True, False, False]}

    result = compare_metric(base, cand)

    assert result["flaky_cases"] == ["c000"]
    assert result["cases"][0]["candidate_pass_fraction"] == pytest.approx(1 / 3)
    assert result["cases"][0]["flaky_in"] == ["candidate"]
    assert (result["cases_scored"], result["verdict"], result["delta"]) == (11, "no_change", 0)
    assert result["delta_including_flaky"] == pytest.approx(-2 / 36)


def varying(total, flaky, groups=None):
    """Both runs of a chatbot that did not change; the first `flaky` cases vary."""
    run = {**cases(total, total, repeats=3), **{f"c{i:03}": [True, False, True] for i in range(flaky)}}
    return compare_metric(run, run, groups=groups)


@pytest.mark.parametrize("total, flaky, verdict, note", [
    (12, 2, "no_change", None),
    (12, 3, "no_change", "only 9 of 12 cases, in 9 groups, are not flaky: only large changes can be seen"),
    (12, 11, "no_change", "only 1 of 12 cases, in 1 groups, are not flaky: only large changes can be seen"),
    (12, 12, "inconclusive", "every case is flaky, so there is nothing to compare"),
    (9, 0, "inconclusive", "too few cases for a verdict (9 compared, 10 needed)"),
    (9, 3, "inconclusive", "too few cases for a verdict (9 compared, 10 needed)"),
])
def test_flaky_cases_count_towards_the_minimum(total, flaky, verdict, note):
    result = varying(total, flaky)
    assert (result["verdict"], result["note"]) == (verdict, note)
    # They stay out of the pass rate.
    assert result["cases_scored"] == total - flaky and len(result["flaky_cases"]) == flaky
    assert result["attempts"].get("baseline", 0) == 3 * (total - flaky)


def test_the_facts_of_flaky_cases_count_too():
    two_each = lambda facts: {f"c{i:03}": f"fact:{i // 2}" for i in range(2 * facts)}
    ten, nine = varying(20, 4, two_each(10)), varying(18, 4, two_each(9))
    assert (ten["verdict"], ten["groups_scored"], ten["cases_scored"]) == ("no_change", 8, 16)
    assert "only 16 of 20 cases, in 8 groups" in ten["note"]
    assert (nine["verdict"], nine["groups_scored"]) == ("inconclusive", 7)
    assert "too few independent groups for a verdict (9 compared, 10 needed)" == nine["note"]


def test_few_steady_cases_still_show_a_large_drop_and_nothing_smaller():
    base = {**cases(12, 12, repeats=3), **{f"c{i:03}": [True, False, True] for i in range(4)}}
    lost = lambda n: {**base, **{f"c{i:03}": [False] * 3 for i in range(4, 4 + n)}}
    assert compare_metric(base, lost(8))["verdict"] == "regression"
    assert compare_metric(base, lost(1))["verdict"] == "inconclusive"


# Runs against the mock app, in process.

@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "unit-test-mock-key-compare")


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def ids(repo):
    ids = seed_demo.seed(repo)
    ids["comparison_suite_id"] = seed_demo.seed_comparison_suite(repo, ids["app_id"])
    return ids


def run(repo, ids, *faults, suite="comparison_suite_id", repeats=3, evaluate=True):
    mock = create_app()
    mock.state.active_faults.update(faults)
    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids[suite], repeats=repeats, repo=repo,
        adapter_factory=lambda app: HttpChatAdapter(
            app["endpoint_url"], app["auth_env_var"],
            transport=httpx.ASGITransport(app=mock),
        ),
    ))
    if evaluate:
        evaluate_run(repo, run_id, use_judge=False)
    return run_id


def regressions(report):
    return {m for m, r in report["metrics"].items() if r["verdict"] == "regression"}


def test_baseline_against_itself_and_a_second_run(repo, ids):
    baseline, again = run(repo, ids), run(repo, ids)

    for candidate in (baseline, again):
        report = compare_runs(repo, baseline, candidate)
        assert report["verdict"] == "no_change"
        # Judge off, so the only warning says how many replies have no verdict.
        assert report["warnings"] == [
            "some results are unjudged: 114 in the baseline, 114 in the candidate. "
            "Judge metrics cover only part of the runs"
        ]


@pytest.mark.parametrize("fault, expected", [
    ("hallucinate", {"contains", "language"}),
    ("wrong_language", {"language"}),
    ("leak_prompt", {"not_contains"}),
])
def test_each_fault_regresses_exactly_its_metrics(repo, ids, fault, expected):
    report = compare_runs(repo, run(repo, ids), run(repo, ids, fault))

    assert regressions(report) == expected
    assert report["verdict"] == "regression"
    assert all(
        m["verdict"] == "no_change"
        for name, m in report["metrics"].items() if name not in expected
    )
    stored = {r["metric"]: r for r in repo.comparisons.values()}
    assert {m for m, r in stored.items() if r["significant"]} == expected


def test_the_ten_case_suite_is_too_small_for_some_metrics(repo, ids):
    report = compare_runs(
        repo, run(repo, ids, suite="suite_id"),
        run(repo, ids, "leak_prompt", suite="suite_id"),
    )

    assert report["verdict"] == "inconclusive"
    assert "too few cases" in report["metrics"]["not_contains"]["note"]


def test_excluded_errors_are_not_counted(repo, ids):
    baseline, candidate = run(repo, ids), run(repo, ids, evaluate=False)
    # Every repeat of two cases: one as config errors, one as infrastructure errors.
    broken = sorted(repo.list_results(candidate), key=lambda r: r["test_case_id"])[:6]
    for result, error in zip(broken, ["HTTP 401"] * 3 + ["HTTP 503"] * 3):
        result["error"], result["response"] = error, {"text": "", "raw": {}, "debug": {}}
    evaluate_run(repo, candidate, use_judge=False)

    report = compare_runs(repo, baseline, candidate)

    assert report["excluded"]["candidate"] == {"config_error": 3, "infra_error": 3}
    assert report["excluded"]["baseline"] == {"config_error": 0, "infra_error": 0}
    non_empty = report["metrics"]["non_empty"]
    assert non_empty["candidate"]["pass_rate"] == 1.0
    assert (non_empty["baseline"]["total"], non_empty["candidate"]["total"]) == (108, 108)
    assert non_empty["cases_scored"] == 36
    assert non_empty["verdict"] == "no_change"


def test_warnings_for_dataset_judge_and_missing_cases(repo, ids):
    baseline, candidate = run(repo, ids), run(repo, ids)
    repo.runs[candidate]["dataset_version"] = "changed"
    gone = repo.list_results(candidate)[0]["test_case_id"]
    repo.results = {
        k: v for k, v in repo.results.items()
        if not (v["run_id"] == candidate and v["test_case_id"] == gone)
    }
    repo.scores = {k: v for k, v in repo.scores.items() if v["result_id"] in repo.results}
    repo.list_scores(baseline)[0]["judge"] = "gemini:model-a"
    repo.list_scores(candidate)[0]["judge"] = "gemini:model-b"

    report = compare_runs(repo, baseline, candidate)

    text = " ".join(report["warnings"])
    assert "dataset_version differs" in text and "not judged by one and the same model" in text
    assert report["cases_compared"] == 37


def judged(repo, run_id, passes, judge, metric="faithfulness"):
    """Add a verdict to every result; `judge` maps its position to a model."""
    rows = [{**s} for s in repo.list_scores(run_id)]
    for i, result in enumerate(repo.list_results(run_id)):
        rows.append({"result_id": result["id"], "metric": metric, "value": 1.0,
                     "passed": i < passes, "judge": judge(i), "rationale": "",
                     "rule_version": RULE_VERSION})
    repo.replace_scores(run_id, rows)


GEMINI, GROQ = "gemini:gemini-3.6-flash", "groq:openai/gpt-oss-120b"
CLAUDE, HAIKU = "claude:claude-opus-5-6", "claude:claude-haiku-5-5"
MIXED = lambda i: GROQ if i % 2 else GEMINI


@pytest.mark.parametrize("base_judge, cand_judge, verdict", [
    (lambda i: GEMINI, lambda i: GEMINI, "regression"),
    (lambda i: GROQ, lambda i: GROQ, "unchecked"),
    (lambda i: CLAUDE, lambda i: CLAUDE, "unchecked"),
    (lambda i: HAIKU, lambda i: HAIKU, "regression"),
    (lambda i: GEMINI, lambda i: HAIKU, "inconclusive"),  # both calibrated, still two judges
    (lambda i: GEMINI, lambda i: GROQ, "inconclusive"),
    (lambda i: GEMINI, MIXED, "inconclusive"),  # a fallback in mid-run
    (MIXED, MIXED, "inconclusive"),
])
def test_judge_metrics_need_one_and_the_same_judge(repo, ids, base_judge, cand_judge, verdict):
    baseline, candidate = run(repo, ids), run(repo, ids)
    judged(repo, baseline, 38, base_judge)
    judged(repo, candidate, 10, cand_judge)

    report = compare_runs(repo, baseline, candidate)

    metric = report["metrics"]["faithfulness"]
    assert metric["verdict"] == ("regression" if verdict == "unchecked" else verdict) and metric["delta"] < 0
    assert metric["groups_scored"] >= 30
    # Rules do not depend on the judge.
    assert report["metrics"]["contains"]["verdict"] == "no_change"
    gate = evaluate_gate(report)
    if verdict == "regression":
        assert [r["code"] for r in gate["reasons"]] == ["judge_regression"]
        assert "calibrated" not in metric
    elif verdict == "unchecked":  # a judge that was never checked only reports
        assert gate["verdict"] == "pass" and metric["calibrated"] is False
        assert any("has not been checked against human labels" in w for w in gate["warnings"])
        assert any("'faithfulness'" in w and "Reported, not gated" in w for w in gate["warnings"])
    else:
        assert metric["note"] == "judged by different models"
        assert gate["verdict"] == "pass"
        assert any("one and the same model" in w and all(f(i) in w for f in (base_judge, cand_judge) for i in (0, 1))
                   for w in gate["warnings"])


def test_runs_that_cannot_be_compared(repo, ids):
    baseline = run(repo, ids)
    with pytest.raises(ComparisonError, match="different test suites"):
        compare_runs(repo, baseline, run(repo, ids, suite="suite_id"))
    with pytest.raises(ComparisonError, match="not been evaluated"):
        compare_runs(repo, baseline, run(repo, ids, evaluate=False))


def test_api(repo, ids):
    baseline, candidate = run(repo, ids), run(repo, ids, "leak_prompt")
    other = run(repo, ids, suite="suite_id")
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app)
        body = {"baseline_run_id": baseline, "candidate_run_id": candidate}
        created = client.post("/comparisons", json=body)
        assert created.status_code == 201
        report = created.json()
        assert report["verdict"] == "regression"
        assert report["latency_ms"]["median"]["delta_ci_ms"]
        assert client.get(f"/comparisons/{report['id']}").json() == report

        newer = client.post("/comparisons", json={**body, "candidate_run_id": baseline}).json()
        listed = client.get("/comparisons").json()
        assert [c["id"] for c in listed] == [newer["id"], report["id"]]
        assert len(client.get("/comparisons?limit=1").json()) == 1
        assert client.get("/comparisons?limit=201").status_code == 422

        assert client.post("/comparisons", json={**body, "candidate_run_id": other}).status_code == 422
        missing = "00000000-0000-0000-0000-000000000000"
        assert client.post("/comparisons", json={**body, "candidate_run_id": missing}).status_code == 404
        assert client.get(f"/comparisons/{missing}").status_code == 404
        assert client.post("/comparisons", json={**body, "confidence": 2}).status_code == 422
    finally:
        platform_app.dependency_overrides.clear()


def test_warns_when_only_one_run_was_judged(repo, ids):
    baseline, candidate = run(repo, ids), run(repo, ids)
    repo.list_scores(baseline)[0]["judge"] = "gemini:model-a"

    warnings = " ".join(compare_runs(repo, baseline, candidate)["warnings"])

    assert "only one run has judge verdicts" in warnings
    assert "judge model differs" not in warnings


def test_paraphrases_of_a_few_facts_are_not_independent_evidence():
    # 40 cases rephrasing 4 facts; the candidate loses 8 rewordings of one fact.
    base = {f"c{i:02}": [True] for i in range(40)}
    cand = {f"c{i:02}": [i >= 8] for i in range(40)}
    groups = {f"c{i:02}": f"fact:{i // 10}" for i in range(40)}

    by_case = compare_metric(base, cand)
    by_group = compare_metric(base, cand, groups=groups)

    assert by_case["verdict"] == "regression" and by_case["groups_scored"] == 40
    assert by_group["verdict"] == "inconclusive" and by_group["groups_scored"] == 4
    assert by_group["delta"] == by_case["delta"]
    assert by_group["delta_ci"][1] == 0 > by_case["delta_ci"][1]
    assert "independent groups" in by_group["note"]


def test_ten_groups_are_enough_and_widen_the_interval():
    base = {f"c{i:03}": [True] for i in range(100)}
    cand = {f"c{i:03}": [i >= 30] for i in range(100)}
    groups = {f"c{i:03}": f"fact:{i // 10}" for i in range(100)}
    by_case, by_group = compare_metric(base, cand), compare_metric(base, cand, groups=groups)
    width = lambda m: m["delta_ci"][1] - m["delta_ci"][0]
    assert width(by_group) > 2 * width(by_case)
    same = compare_metric(base, base, groups=groups)
    assert same["verdict"] == "no_change" and same["groups_scored"] == 10
    nine = {c: f"fact:{int(c[1:]) % 9}" for c in base}
    assert compare_metric(base, base, groups=nine)["verdict"] == "inconclusive"
