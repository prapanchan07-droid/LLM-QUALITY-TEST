"""Compare a candidate run with a baseline run of the same suite (FR-9, NFR-2).

The verdict comes from a paired bootstrap over test cases: each case's repeats
are averaged first, so repeats do not count as extra evidence. The Wilson and
two-proportion intervals are over attempts and are for reference only.
"""

import numpy as np
from scipy.stats import norm

from app.core.evaluator import summarize
from app.core.repository import Repository
from app.judge.rules import classify_error

RESAMPLES = 10_000
SEED = 20261224
MIN_CASES = 10
DEFAULT_MIN_EFFECT = 0.05
DEFAULT_CONFIDENCE = 0.95
_EPS = 1e-9


class ComparisonError(ValueError):
    pass


def wilson(passed: int, total: int, confidence: float = DEFAULT_CONFIDENCE) -> list[float]:
    z = norm.ppf(1 - (1 - confidence) / 2)
    p = passed / total
    centre = p + z * z / (2 * total)
    half = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return [float(max(0.0, (centre - half) / scale)), float(min(1.0, (centre + half) / scale))]


def two_proportion(
    base: tuple[int, int], cand: tuple[int, int], confidence: float = DEFAULT_CONFIDENCE
) -> list[float]:
    """z-interval for candidate minus baseline; each argument is (passed, total)."""
    z = norm.ppf(1 - (1 - confidence) / 2)
    p1, p2 = base[0] / base[1], cand[0] / cand[1]
    half = z * np.sqrt(p1 * (1 - p1) / base[1] + p2 * (1 - p2) / cand[1])
    return [float(p2 - p1 - half), float(p2 - p1 + half)]


def _resample(n: int) -> np.ndarray:
    return np.random.default_rng(SEED).integers(0, n, size=(RESAMPLES, n))


def _interval(samples: np.ndarray, confidence: float) -> list[float]:
    tail = (1 - confidence) / 2
    return [float(q) for q in np.quantile(samples, [tail, 1 - tail])]


def decide(delta: float, ci: list[float], cases: int, min_effect: float) -> str:
    low, high = ci
    if cases < MIN_CASES:
        return "inconclusive"
    if high < -_EPS and delta <= -min_effect + _EPS:
        return "regression"
    if low > _EPS and delta >= min_effect - _EPS:
        return "improvement"
    if low >= -min_effect - _EPS and high <= min_effect + _EPS:
        return "no_change"
    return "inconclusive"


def compare_metric(
    base: dict[str, list[bool]],
    cand: dict[str, list[bool]],
    min_effect: float = DEFAULT_MIN_EFFECT,
    confidence: float = DEFAULT_CONFIDENCE,
) -> dict:
    """`base` and `cand` map a case id to the pass/fail of each scored attempt."""
    paired = sorted(set(base) & set(cand))
    mixed = lambda attempts: 0 < sum(attempts) < len(attempts)
    cases = [
        {
            "test_case_id": c,
            "baseline_pass_fraction": sum(base[c]) / len(base[c]),
            "candidate_pass_fraction": sum(cand[c]) / len(cand[c]),
            "flaky_in": [
                name for name, run in (("baseline", base), ("candidate", cand))
                if mixed(run[c])
            ],
        }
        for c in paired
    ]
    stable = [c for c in cases if not c["flaky_in"]]
    result = {
        "verdict": "inconclusive",
        "cases_scored": len(stable),
        "flaky_cases": [c["test_case_id"] for c in cases if c["flaky_in"]],
        "attempts": {},
        "baseline": None,
        "candidate": None,
        "delta": None,
        "delta_ci": None,
        "z_interval": None,
        "delta_including_flaky": None,
        "note": None,
        "cases": cases,
    }
    if len(stable) < MIN_CASES:
        result["note"] = (
            f"too few cases for a verdict ({len(stable)} scored, {MIN_CASES} needed)"
        )
    difference = lambda c: c["candidate_pass_fraction"] - c["baseline_pass_fraction"]
    if cases:
        result["delta_including_flaky"] = float(np.mean([difference(c) for c in cases]))
    if not stable:
        return result

    counts = {}
    for name, run in (("baseline", base), ("candidate", cand)):
        attempts = [p for c in stable for p in run[c["test_case_id"]]]
        passed, total = sum(attempts), len(attempts)
        counts[name] = (passed, total)
        result["attempts"][name] = total
        result[name] = {
            "passed": passed, "total": total, "pass_rate": passed / total,
            "ci": wilson(passed, total, confidence),
        }
    diffs = np.array([difference(c) for c in stable])
    delta = float(diffs.mean())
    ci = _interval(diffs[_resample(len(diffs))].mean(axis=1), confidence)
    result.update(
        delta=delta,
        delta_ci=ci,
        z_interval=two_proportion(counts["baseline"], counts["candidate"], confidence),
        verdict=decide(delta, ci, len(stable), min_effect),
    )
    return result


def compare_latency(
    base: dict[str, list[int]], cand: dict[str, list[int]],
    confidence: float = DEFAULT_CONFIDENCE,
) -> dict | None:
    """Median and p95 of the per-case mean latency. Reported only, no verdict."""
    paired = sorted(set(base) & set(cand))
    if not paired:
        return None
    a = np.array([np.mean(base[c]) for c in paired])
    b = np.array([np.mean(cand[c]) for c in paired])
    picks = _resample(len(paired))
    report = {"cases": len(paired)}
    for name, q in (("median", 50), ("p95", 95)):
        diffs = np.percentile(b[picks], q, axis=1) - np.percentile(a[picks], q, axis=1)
        report[name] = {
            "baseline_ms": float(np.percentile(a, q)),
            "candidate_ms": float(np.percentile(b, q)),
            "delta_ms": float(np.percentile(b, q) - np.percentile(a, q)),
            "delta_ci_ms": _interval(diffs, confidence),
        }
    return report


def overall_verdict(metrics: dict[str, dict]) -> str:
    verdicts = [m["verdict"] for m in metrics.values()]
    if "regression" in verdicts:
        return "regression"
    if "improvement" in verdicts:
        return "improvement"
    if verdicts and all(v == "no_change" for v in verdicts):
        return "no_change"
    return "inconclusive"


def _load(repo: Repository, run: dict) -> dict:
    results = repo.list_results(run["id"])
    case_of = {str(r["id"]): str(r["test_case_id"]) for r in results}
    metrics: dict[str, dict[str, list[bool]]] = {}
    judges = set()
    for score in repo.list_scores(run["id"]):
        case = case_of[str(score["result_id"])]
        metrics.setdefault(score["metric"], {}).setdefault(case, []).append(bool(score["passed"]))
        if score["judge"] != "rule":
            judges.add(score["judge"])
    latency: dict[str, list[int]] = {}
    for r in results:
        # Timeouts are latency the app really caused; unscored errors are not.
        if r["latency_ms"] is not None and classify_error(r["error"]) in (None, "timeout"):
            latency.setdefault(str(r["test_case_id"]), []).append(r["latency_ms"])
    return {
        "cases": set(case_of.values()), "metrics": metrics, "latency": latency,
        "judges": sorted(judges), "attempts": len(results),
        "summary": summarize(repo, run["id"]),
    }


def compare_runs(
    repo: Repository,
    baseline_run_id: str,
    candidate_run_id: str,
    min_effect: float = DEFAULT_MIN_EFFECT,
    confidence: float = DEFAULT_CONFIDENCE,
) -> dict:
    """Compare, store and return. LookupError for an unknown run,
    ComparisonError for runs that cannot be compared."""
    runs = {}
    for name, run_id in (("baseline", baseline_run_id), ("candidate", candidate_run_id)):
        runs[name] = repo.get_run(run_id)
        if runs[name] is None:
            raise LookupError(f"{name} run not found")
    base_run, cand_run = runs["baseline"], runs["candidate"]
    if base_run["suite_id"] != cand_run["suite_id"]:
        raise ComparisonError("the runs use different test suites")
    data = {name: _load(repo, run) for name, run in runs.items()}
    for name, loaded in data.items():
        if not loaded["summary"]["evaluated"]:
            raise ComparisonError(f"{name} run has not been evaluated")

    base, cand = data["baseline"], data["candidate"]
    shared = base["cases"] & cand["cases"]
    only = lambda values: {k: v for k, v in values.items() if k in shared}
    metrics = {
        name: compare_metric(
            only(base["metrics"].get(name, {})), only(cand["metrics"].get(name, {})),
            min_effect, confidence,
        )
        for name in sorted(set(base["metrics"]) | set(cand["metrics"]))
    }

    warnings = []
    if base_run.get("dataset_version") != cand_run.get("dataset_version"):
        warnings.append("dataset_version differs: the suite changed between the runs")
    if base["cases"] != cand["cases"]:
        warnings.append(f"only the {len(shared)} cases present in both runs are compared")
    if base["judges"] and cand["judges"] and base["judges"] != cand["judges"]:
        warnings.append("the judge model differs between the runs")
    elif bool(base["judges"]) != bool(cand["judges"]):
        warnings.append("only one run has judge verdicts")
    unjudged = {name: d["summary"]["unjudged"] for name, d in data.items()}
    if any(unjudged.values()):
        warnings.append("some results are unjudged: judge metrics cover only part of the runs")
    for name, d in data.items():
        if d["summary"]["incomplete"]:
            warnings.append(f"the {name} run is incomplete: not every attempt has a stored result")
    new_flaky = {
        c["test_case_id"] for m in metrics.values() for c in m["cases"]
        if c["flaky_in"] == ["candidate"]
    }
    if new_flaky:
        warnings.append(
            f"{len(new_flaky)} case(s) are flaky only in the candidate and are not "
            "in the verdict; see flaky_cases and delta_including_flaky"
        )

    report = {
        "baseline_run_id": baseline_run_id,
        "candidate_run_id": candidate_run_id,
        "verdict": overall_verdict(metrics),
        "min_effect": min_effect,
        "confidence": confidence,
        "cases_compared": len(shared),
        "runs": {
            name: {"attempts": d["attempts"], "incomplete": d["summary"]["incomplete"]}
            for name, d in data.items()
        },
        "excluded": {name: d["summary"]["excluded"] for name, d in data.items()},
        "unjudged": unjudged,
        "judges": {name: d["judges"] for name, d in data.items()},
        "warnings": warnings,
        "metrics": metrics,
        "latency_ms": compare_latency(only(base["latency"]), only(cand["latency"]), confidence),
    }
    rows = [
        {
            "run_a_id": baseline_run_id,
            "run_b_id": candidate_run_id,
            "metric": name,
            "delta": m["delta"],
            "ci_low": m["delta_ci"][0],
            "ci_high": m["delta_ci"][1],
            "significant": m["verdict"] in ("regression", "improvement"),
        }
        for name, m in metrics.items() if m["delta"] is not None
    ]
    return repo.create_comparison(report, rows)
