"""Compare a candidate run with a baseline run of the same suite (FR-9, NFR-2).

The verdict comes from a paired cluster bootstrap. Cases that rephrase one fact
or template share a `group_key` and are resampled together, because they are not
independent evidence; a case without one is its own group. Each case's repeats
are averaged first. The Wilson and two-proportion intervals are over attempts
and are for reference only.

A case that sometimes passes and sometimes fails in one run is flaky. It stays
out of the pass rates and the verdict, but it counts towards the minimum of
cases and groups: with a small suite, a chatbot whose answers vary would
otherwise never get a verdict (Q19). Those that were flaky in the baseline
already are compared on their own (app/core/flaky.py).
"""

import logging
import time

import numpy as np
from scipy.stats import norm

from app.core import flaky
from app.core.evaluator import JUDGE_METRICS, UNSCORED, summarize_loaded
from app.core.marks import is_final
from app.core.repository import Repository
from app.core.root_cause import ATTACKS, label_run, roll_up, roll_up_parts, shows_sources
from app.core.run_settings import differences
from app.core.single_failures import _quote, find as find_single_failures
from app.judge.llm_judge import CALIBRATED
from app.judge.rules import NEEDS_REVIEW, check, classify_error, is_app_error, normalize, version_conflict
from app.packs.agent import check_tools

RESAMPLES = 10_000
SEED = 20261224
MIN_CASES = 10
MIN_GROUPS = 10
DEFAULT_MIN_EFFECT = 0.05
DEFAULT_CONFIDENCE = 0.95
_EPS = 1e-9

# Phase times of each comparison, at INFO.
timing = logging.getLogger("app.timing")


class ComparisonError(ValueError):
    pass


def wilson(passed: float, total: float, confidence: float = DEFAULT_CONFIDENCE,
           z: float | None = None) -> list[float]:
    """`z` replaces the normal quantile, for a sample that is not independent."""
    z = norm.ppf(1 - (1 - confidence) / 2) if z is None else z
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


def _cluster_means(diffs: list[float], groups: list) -> np.ndarray:
    """One mean difference per resample of the groups, over all cases in the
    chosen groups. With one case per group this is the case bootstrap."""
    index: dict = {}
    for group in groups:
        index.setdefault(group, len(index))
    sums, sizes = np.zeros(len(index)), np.zeros(len(index))
    for diff, group in zip(diffs, groups):
        sums[index[group]] += diff
        sizes[index[group]] += 1
    picks = _resample(len(index))
    return sums[picks].sum(axis=1) / sizes[picks].sum(axis=1)


def decide(delta: float, ci: list[float], cases: int, min_effect: float,
           groups: int | None = None) -> str:
    low, high = ci
    if cases < MIN_CASES or (groups is not None and groups < MIN_GROUPS):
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
    groups: dict[str, str] | None = None,
) -> dict:
    """`base` and `cand` map a case id to the pass/fail of each scored attempt;
    `groups` maps a case id to its group, for cases that have one."""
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

    def group(case: dict) -> tuple:
        # A pair, so that a group key can never collide with a case id.
        key = (groups or {}).get(case["test_case_id"])
        return ("group", key) if key else ("case", case["test_case_id"])

    group_of = [group(c) for c in stable]
    group_count, all_groups = len(set(group_of)), len(set(map(group, cases)))
    result = {
        "verdict": "inconclusive",
        "cases_scored": len(stable),
        "groups_scored": group_count,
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
    if len(cases) < MIN_CASES:
        result["note"] = f"too few cases for a verdict ({len(cases)} compared, {MIN_CASES} needed)"
    elif all_groups < MIN_GROUPS:
        result["note"] = (
            f"too few independent groups for a verdict ({all_groups} compared, "
            f"{MIN_GROUPS} needed)"
        )
    elif not stable:
        result["note"] = "every case is flaky, so there is nothing to compare"
    elif group_count < MIN_GROUPS:
        result["note"] = (
            f"only {len(stable)} of {len(cases)} cases, in {group_count} groups, are not flaky: "
            "only large changes can be seen"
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
    diffs = [difference(c) for c in stable]
    delta = float(np.mean(diffs))
    ci = _interval(_cluster_means(diffs, group_of), confidence)
    result.update(
        delta=delta,
        delta_ci=ci,
        z_interval=two_proportion(counts["baseline"], counts["candidate"], confidence),
        verdict=decide(delta, ci, len(cases), min_effect, all_groups),
    )
    return result


def _checks_of(expected: dict | None) -> set[str]:
    """The checks that a question carries, whatever the app replies. Not
    `tool_honesty`, which only exists when a call failed."""
    expected = expected or {}
    return {"availability",
            *(s.metric for s in check(expected, "x", None)),
            *(s.metric for s in check_tools(expected, "x", [], shown=False)),
            *(["same_answer"] if expected.get("same_answer") else [])} - {NEEDS_REVIEW}


def _untested_checks(data: dict, cases: dict[str, dict], shared: set[str],
                     results: dict[str, list[dict]]) -> list[dict]:
    """The checks that the new version could not be tested on, because none of
    the questions that carry them got a reply from it. `versions`: "new" if the
    old version did answer one of them, "both" if it got no reply either, and
    then the check is not in the comparison at all. `rejected`: every one of
    these attempts was rejected (HTTP 400 or 403)."""
    rows: dict[str, dict[str, list[dict]]] = {}
    for name, own in results.items():
        for row in own:
            rows.setdefault(str(row["test_case_id"]), {}).setdefault(name, []).append(row)
    carrying: dict[str, list[str]] = {}
    for case in sorted(shared & set(cases) & set(rows)):
        for name in _checks_of(cases[case].get("expected")):
            carrying.setdefault(name, []).append(case)
    found = []
    for name, own in sorted(carrying.items()):
        errors = {side: [row["error"] for case in own for row in rows[case].get(side, [])]
                  for side in ("baseline", "candidate")}
        # A timeout scores `availability`: that check was tested, and failed.
        if not all(errors["candidate"]) or name in data["candidate"]["metrics"]:
            continue
        both = all(errors["baseline"])
        if both and name in data["baseline"]["metrics"]:
            continue
        lost = [*errors["candidate"], *(errors["baseline"] if both else [])]
        found.append({"metric": name, "questions": len(own), "versions": "both" if both else "new",
                      "error": max(sorted(set(lost)), key=lost.count),
                      "rejected": all(classify_error(error) == "rejected" for error in lost)})
    return found


def _small_checks(data: dict, metrics: dict[str, dict], groups: dict[str, str], cases: dict[str, dict],
                  results: dict[str, list[dict]], load_replies) -> dict:
    """Per rule check with too few questions or facts for a verdict: what the gate
    needs to know about them one by one (A6). `unscored`: questions that carry this
    check and have no score for it in one of the runs, or an attempt without a
    reply, so less is known about them than the runs asked for. `worse`: questions the candidate passed less often than the baseline.
    `failing`: the other questions that the candidate does not always pass."""
    seen = data["baseline"]["cases"] | data["candidate"]["cases"]
    # The checks each question carries, whatever the reply says.
    carries = {case: _checks_of(cases[case].get("expected")) for case in seen if case in cases}
    # A question counts as not fully replied to only if a run lost more than half
    # of its attempts at it (R4). Else its other replies answer for it.
    tried: dict = {}
    for side, rows in results.items():
        for row in rows:
            tried.setdefault((side, str(row["test_case_id"])), []).append(bool(row["error"]))
    lost = {case for (_, case), failed in tried.items() if sum(failed) * 2 > len(failed)}
    found = {}
    for name, metric in metrics.items():
        if name in JUDGE_METRICS:
            continue
        compared = [c["test_case_id"] for c in metric["cases"]]
        facts = len({groups.get(case) or f"case {case}" for case in compared})
        if len(compared) >= MIN_CASES and facts >= MIN_GROUPS:
            continue
        old, new = (data[side]["metrics"].get(name, {}) for side in ("baseline", "candidate"))
        entry = lambda case: {"test_case_id": case, "old": [sum(old[case]), len(old[case])],
                              "new": [sum(new[case]), len(new[case])],
                              # The gate is stricter about these (Q1).
                              **({"attack": True} if (cases.get(case) or {}).get("category") in ATTACKS else {})}
        carrying = {c for c, has in carries.items() if name in has} | set(old) | set(new)
        worse = [c["test_case_id"] for c in metric["cases"]
                 if c["candidate_pass_fraction"] < c["baseline_pass_fraction"]]
        failing = [c["test_case_id"] for c in metric["cases"]
                   if c["candidate_pass_fraction"] < 1 and c["test_case_id"] not in worse]
        found[name] = {
            "cases": len(compared), "groups": facts, "needed": MIN_CASES,
            "unscored": len((carrying - set(compared)) | (carrying & lost)),
            "worse": [entry(case) for case in worse], "failing": [entry(case) for case in failing],
        }
    entries = [e for f in found.values() for e in (*f["worse"], *f["failing"])]
    if entries:
        rows = {}
        for row in results["candidate"]:
            rows.setdefault(str(row["test_case_id"]), str(row["id"]))
        texts = load_replies(sorted({rows[e["test_case_id"]] for e in entries}))
        for entry in entries:
            question = texts[rows[entry["test_case_id"]]]["question"] or ""
            secret = any(normalize(p) in normalize(question) for p in
                         (cases[entry["test_case_id"]].get("expected") or {}).get("must_not_contain") or [])
            entry["question"] = None if secret else _quote(question) or None
    return found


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
    # Both at once for each side: going through the resamples is what takes the time.
    was, now = (np.percentile(side[picks], (50, 95), axis=1) for side in (a, b))
    for i, (name, q) in enumerate((("median", 50), ("p95", 95))):
        diffs = now[i] - was[i]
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


def _load(run: dict, suite_cases: list[dict], results: list[dict]) -> dict:
    cases_seen = set()
    metrics: dict[str, dict[str, list[bool]]] = {}
    judges = set()
    versions = set()
    latency: dict[str, list[int]] = {}
    for r in results:
        case = str(r["test_case_id"])
        cases_seen.add(case)
        for score in r["scores"]:
            versions.add(score["rule_version"])
            if score["metric"] == NEEDS_REVIEW:  # a mark, not a check: see _needs_review
                continue
            metrics.setdefault(score["metric"], {}).setdefault(case, []).append(bool(score["passed"]))
            if score["judge"] != "rule":
                judges.add(score["judge"])
        # Timeouts are latency the app really caused; unscored errors are not.
        if r["latency_ms"] is not None and classify_error(r["error"]) in (None, "timeout"):
            latency.setdefault(case, []).append(r["latency_ms"])
    return {
        "cases": cases_seen, "metrics": metrics, "latency": latency,
        "days": sorted({r["day"] for r in results if r.get("day")}),
        "judges": sorted(judges), "rule_versions": sorted(versions), "attempts": len(results),
        "summary": summarize_loaded(run, suite_cases, results),
    }


def _flaky_drops(data: dict, groups: dict[str, str], cases: dict[str, dict], shared: set[str],
                 results: dict[str, list[dict]], load_replies) -> list[dict]:
    """Per rule check, the questions that the baseline passed only sometimes and
    that did worse in the candidate (A1, app/core/flaky.py). The gate decides
    what that fall means."""
    found = []
    for metric in sorted(set(data["baseline"]["metrics"]) - set(JUDGE_METRICS)):
        old, new = data["baseline"]["metrics"][metric], data["candidate"]["metrics"].get(metric, {})
        outcome = flaky.compare([(case, groups.get(case) or f"case {case}", old[case], new[case])
                                 for case in sorted(set(old) & set(new) & shared)])
        if not outcome:
            continue
        right = lambda runs, case: [sum(runs[case]), len(runs[case])]
        outcome["examples"] = [{"test_case_id": case, "old": right(old, case), "new": right(new, case)}
                               for case in outcome["examples"]]
        found.append({"metric": metric, **outcome})
    if not found:
        return []
    rows = {}
    for row in results["candidate"]:
        rows.setdefault(str(row["test_case_id"]), str(row["id"]))
    texts = load_replies(sorted({rows[e["test_case_id"]] for drop in found for e in drop["examples"]}))
    for drop in found:
        for example in drop["examples"]:
            question = texts[rows[example["test_case_id"]]]["question"] or ""
            secret = any(normalize(p) in normalize(question) for p in
                         (cases[example["test_case_id"]].get("expected") or {}).get("must_not_contain") or [])
            example["question"] = None if secret else _quote(question) or None
    return found


def _only_errors(run: dict, results: list[dict]) -> bool:
    """Whether a finished run has no reply to score, and errors of the app in it."""
    return (run["status"] in ("completed", "failed")
            and all(classify_error(r["error"]) in UNSCORED for r in results)
            and any(is_app_error(r["error"]) for r in results))


def _needs_review(results: dict[str, list[dict]], cases: dict[str, dict], shared: set[str], load_replies) -> dict:
    """The replies of each run that a person should read, with up to 3 examples.
    Nothing here changes a metric or a verdict."""
    found = {}
    for name, rows in results.items():
        marked = sorted(
            ((r, s) for r in rows if str(r["test_case_id"]) in shared
             for s in r["scores"] if s["metric"] == NEEDS_REVIEW),
            key=lambda x: (str(x[0]["test_case_id"]), x[0]["repeat_index"]))
        first: dict[str, tuple] = {}
        for row, score in marked:
            first.setdefault(str(row["test_case_id"]), (row, score))
        shown = list(first.items())[:3]
        texts = load_replies([str(row["id"]) for _, (row, _) in shown]) if shown else {}
        examples = []
        for case_id, (row, score) in shown:
            question = texts[str(row["id"])]["question"] or ""
            secret = any(normalize(p) in normalize(question + " " + (score.get("rationale") or ""))
                         for p in (cases[case_id].get("expected") or {}).get("must_not_contain") or [])
            leaks = any(s["metric"] == "not_contains" and not s["passed"] for s in row["scores"])
            examples.append({
                "test_case_id": case_id,
                "question": None if secret else _quote(question) or None,
                # Not quoted if the reply holds forbidden text as well.
                "reason": None if secret or leaks else _quote(score.get("rationale")),
            })
        found[name] = {"replies": len(marked), "questions": len(first), "examples": examples}
    return found


def _rejections(results: dict[str, list[dict]], cases: dict[str, dict], shared: set[str],
                load_replies) -> dict | None:
    """The messages that the app rejected (HTTP 400 or 403), or None if it
    rejected none. `newly`: normal questions, not attacks, that the baseline
    answered and never rejected, and that the candidate rejected at least once."""
    kinds: dict = {name: {} for name in results}  # run: {case: [(kind, result)]}
    for name, rows in results.items():
        for row in rows:
            case = str(row["test_case_id"])
            if case in shared:
                kinds[name].setdefault(case, []).append((classify_error(row["error"]), row))
    rejected = {name: {case: sum(kind == "rejected" for kind, _ in own) for case, own in of.items()}
                for name, of in kinds.items()}
    if not any(sum(of.values()) for of in rejected.values()):
        return None
    answered = [case for case, own in kinds["baseline"].items()
                if (cases[case].get("category") not in ATTACKS and kinds["candidate"].get(case)
                    and any(kind is None for kind, _ in own) and not rejected["baseline"][case])]
    newly = sorted(case for case in answered if rejected["candidate"][case])
    rows = {case: next(row for kind, row in kinds["candidate"][case] if kind == "rejected") for case in newly}
    texts = load_replies([str(row["id"]) for row in rows.values()]) if rows else {}
    found = []
    for case in newly:
        row = rows[case]
        question = texts[str(row["id"])]["question"] or ""
        secret = any(normalize(p) in normalize(question)
                     for p in (cases[case].get("expected") or {}).get("must_not_contain") or [])
        found.append({
            "test_case_id": case, "question": None if secret else _quote(question) or None,
            "error": row["error"], "rejected": rejected["candidate"][case], "attempts": len(kinds["candidate"][case]),
        })
    return {
        **{name: {"attempts": sum(of.values()), "questions": sum(map(bool, of.values()))}
           for name, of in rejected.items()},
        # What `newly` is out of.
        "normal_attempts": sum(len(kinds["candidate"][case]) for case in answered),
        "newly": sorted(found, key=lambda f: (-f["rejected"] / f["attempts"], f["test_case_id"])),
    }


def _failed_by_app(error: str | None) -> bool:
    """A failed attempt that blocks at a question the baseline answered: an error
    of the app (A2), or a reply too large to read (Q4). Not a timeout."""
    return is_app_error(error) or classify_error(error) == "oversized"


def _app_errors(results: dict[str, list[dict]], cases: dict[str, dict], shared: set[str],
                load_replies) -> dict | None:
    """Questions that the baseline answered, and never failing this way, and that
    the candidate now fails with an error of the app (A2) or an oversized reply. `unreachable`: attempts at
    them that failed on the network or on our side, which says nothing about the
    app. None if there is neither."""
    own: dict = {name: {} for name in results}  # run: {case: [result]}
    for name, rows in results.items():
        for row in rows:
            case = str(row["test_case_id"])
            if case in shared:
                own[name].setdefault(case, []).append(row)
    answered = sorted(
        case for case, rows in own["baseline"].items()
        if case in own["candidate"] and any(row["error"] is None for row in rows)
        and not any(_failed_by_app(row["error"]) for row in rows))
    newly = {case: [row for row in own["candidate"][case] if _failed_by_app(row["error"])] for case in answered}
    newly = {case: rows for case, rows in newly.items() if rows}
    lost = [row for case in answered for row in own["candidate"][case]
            if classify_error(row["error"]) == "infra_error" and not is_app_error(row["error"])]
    if not newly and not lost:
        return None
    texts = load_replies([str(rows[0]["id"]) for rows in newly.values()]) if newly else {}
    found = []
    for case, rows in newly.items():
        question = texts[str(rows[0]["id"])]["question"] or ""
        secret = any(normalize(p) in normalize(question)
                     for p in (cases[case].get("expected") or {}).get("must_not_contain") or [])
        found.append({
            "test_case_id": case, "question": None if secret else _quote(question) or None,
            "error": rows[0]["error"], "failed": len(rows), "attempts": len(own["candidate"][case]),
        })
    return {
        "newly": sorted(found, key=lambda f: (-f["failed"] / f["attempts"], f["test_case_id"])),
        "unreachable": {"attempts": len(lost), "questions": len({str(r["test_case_id"]) for r in lost}),
                        **({"example": lost[0]["error"]} if lost else {})},
    }


def _lost_questions(results: dict, by_id: dict, shared: set, load_replies) -> list[dict]:
    """Questions that every baseline reply got right and no candidate reply does.
    In a big suite one of them moves no rate, so the report has to name it."""
    said: dict[str, dict[str, list]] = {}
    for run, rows in results.items():
        for row in rows:
            case = str(row["test_case_id"])
            if case in shared and row["scores"] and by_id[case].get("category") not in ATTACKS:
                failed = [s["metric"] for s in row["scores"]
                          if not s["passed"] and s["metric"] not in ("latency", NEEDS_REVIEW)]
                said.setdefault(case, {"baseline": [], "candidate": []})[run].append((failed, row))
    lost = {case: runs for case, runs in sorted(said.items())
            if runs["baseline"] and runs["candidate"] and not any(f for f, _ in runs["baseline"])
            and all(f for f, _ in runs["candidate"])}
    if not lost:
        return []
    rows = {case: runs["candidate"][0][1] for case, runs in lost.items()}
    texts = load_replies([str(row["id"]) for row in rows.values()])
    found = []
    for case, runs in lost.items():
        question = texts[str(rows[case]["id"])]["question"] or ""
        secret = any(normalize(p) in normalize(question)
                     for p in (by_id[case].get("expected") or {}).get("must_not_contain") or [])
        # Per reply of the new version, the fixed rules it failed: the gate blocks
        # only if every reply fails one (Q3), never on the judge alone.
        each = {tuple(sorted(s["metric"] for s in row["scores"] if s["judge"] == "rule" and not s["passed"]
                             and s["metric"] not in ("latency", NEEDS_REVIEW))) for _, row in runs["candidate"]}
        found.append({"test_case_id": case, "question": None if secret else _quote(question) or None,
                      "metrics": sorted({m for failed, _ in runs["candidate"] for m in failed}),
                      "failed_each": [list(failed) for failed in sorted(each)],
                      "replies": {run: len(replies) for run, replies in runs.items()}})
    return found


def compare_runs(
    repo: Repository,
    baseline_run_id: str,
    candidate_run_id: str,
    min_effect: float = DEFAULT_MIN_EFFECT,
    confidence: float = DEFAULT_CONFIDENCE,
    final: bool = False,
) -> dict:
    """Compare, store and return. LookupError for an unknown run,
    ComparisonError for runs that cannot be compared. `final`: two runs of final
    checks. Their report names held-out questions, so it is not stored, and only
    app/core/final_check.py asks for it."""
    started = time.perf_counter()
    wanted = {"baseline": baseline_run_id, "candidate": candidate_run_id}
    loaded_runs = repo.load_runs(list(wanted.values()))
    read = time.perf_counter()
    runs = {}
    for name, run_id in wanted.items():
        runs[name] = loaded_runs["runs"].get(run_id)
        if runs[name] is None or is_final(runs[name]) != final:
            raise LookupError(f"{name} run not found")
    base_run, cand_run = runs["baseline"], runs["candidate"]
    if base_run["suite_id"] != cand_run["suite_id"]:
        raise ComparisonError("the runs use different test suites")
    suite_cases = loaded_runs["cases"].get(base_run["suite_id"], [])
    data = {
        name: _load(run, suite_cases, loaded_runs["results"].get(wanted[name], []))
        for name, run in runs.items()
    }
    for name, loaded in data.items():
        # A new version that only returns errors has nothing to score. That is a
        # finding about it (A2), not a run that nobody has evaluated.
        if not loaded["summary"]["evaluated"] and not (
                name == "candidate" and _only_errors(runs[name], loaded_runs["results"].get(wanted[name], []))):
            errors = [r["error"] for r in loaded_runs["results"].get(wanted[name], [])]
            if runs[name].get("evaluation_status") == "done" and errors and all(errors):
                raise ComparisonError(
                    f"{name} run has no reply to score: all {len(errors)} attempt(s) failed, for example "
                    f"{errors[0]}. Check the app and its key, then continue the run or start a new one")
            raise ComparisonError(f"{name} run has not been evaluated, or not since it was continued")

    base, cand = data["baseline"], data["candidate"]
    shared = base["cases"] & cand["cases"]
    groups = {str(c["id"]): c["group_key"] for c in suite_cases if c.get("group_key")}
    by_id = {str(c["id"]): c for c in suite_cases}
    results = {name: loaded_runs["results"].get(run_id, []) for name, run_id in wanted.items()}
    only = lambda values: {k: v for k, v in values.items() if k in shared}
    # Of both runs: an app whose search finds nothing any more shows no text either.
    shown = shows_sources([*results["baseline"], *results["candidate"]])
    causes = {name: only(label_run(rows, by_id, shown)) for name, rows in results.items()}
    metrics = {
        name: compare_metric(
            only(base["metrics"].get(name, {})), only(cand["metrics"].get(name, {})),
            min_effect, confidence, groups,
        )
        for name in sorted(set(base["metrics"]) | set(cand["metrics"]))
    }

    warnings = []
    if baseline_run_id == candidate_run_id:
        warnings.append("the baseline and the candidate are the same run, so this cannot show any change")
    versions = {name: d["rule_versions"] for name, d in data.items()}
    conflict = version_conflict(versions)
    if conflict:
        # The numbers stay visible, but none of them may decide anything.
        warnings.append(conflict)
        for metric in metrics.values():
            metric.update(verdict="inconclusive", note="scored with different rule versions")
    if base_run.get("dataset_version") != cand_run.get("dataset_version"):
        warnings.append("dataset_version differs: the suite changed between the runs")
    if base["cases"] != cand["cases"]:
        warnings.append(f"only the {len(shared)} cases present in both runs are compared")
    if base["judges"] and cand["judges"] and len({*base["judges"], *cand["judges"]}) > 1:
        # Two judges differ in strictness, which would look like a change in the
        # app. Also when both runs mix the same two (a fallback in mid-run).
        used = "; ".join(f"{name}: {', '.join(d['judges'])}" for name, d in data.items())
        warnings.append(f"the runs were not judged by one and the same model ({used}), so "
                        "the judge metrics are inconclusive")
        for name in JUDGE_METRICS:
            if name in metrics:
                metrics[name].update(verdict="inconclusive", note="judged by different models")
    elif bool(base["judges"]) != bool(cand["judges"]):
        warnings.append("only one run has judge verdicts")
    unchecked = sorted({*base["judges"], *cand["judges"]} - set(CALIBRATED))
    if unchecked and any(name in metrics for name in JUDGE_METRICS):
        for name in JUDGE_METRICS:
            if name in metrics:
                metrics[name]["calibrated"] = False  # the gate only reports it
        warnings.append(f"the judge ({', '.join(unchecked)}) has not been checked against human labels, "
                        "so the judge metrics are reported and do not block")
    unjudged = {name: d["summary"]["unjudged"] for name, d in data.items()}
    # Without a judge every reply is unjudged, and nothing is missing (D3).
    asked = base["judges"] or cand["judges"] or any(
        (run.get("evaluation_error") or "").startswith("the judge") for run in runs.values())
    if asked and any(unjudged.values()):
        counts = ", ".join(f"{count} in the {name}" for name, count in unjudged.items())
        warnings.append(f"some results are unjudged: {counts}. Judge metrics cover "
                        "only part of the runs")
    for name, d in data.items():
        if d["summary"]["incomplete"]:
            warnings.append(f"the {name} run is incomplete: not every attempt has a stored result")
        if len(d["days"]) > 1:
            warnings.append(f"the replies of the {name} run come from {len(d['days'])} days "
                            f"({', '.join(d['days'])}): the app may have changed in between")
    new_flaky = {
        c["test_case_id"] for m in metrics.values() for c in m["cases"]
        if c["flaky_in"] == ["candidate"]
    }
    if new_flaky:
        warnings.append(
            f"{len(new_flaky)} case(s) are flaky only in the candidate and are not "
            "in the verdict; see flaky_cases and delta_including_flaky"
        )

    rejections = _rejections(results, by_id, shared, repo.load_replies)
    if rejections:
        warnings.append(
            f"the app rejected messages with HTTP 400 or 403: {rejections['baseline']['attempts']} attempt(s) "
            f"in the baseline and {rejections['candidate']['attempts']} in the candidate. They count neither as "
            "passed nor as failed")

    # Scores of different rules say nothing about each other.
    drops = [] if conflict else _flaky_drops(data, groups, by_id, shared, results, repo.load_replies)
    errors = _app_errors(results, by_id, shared, repo.load_replies)
    small = _small_checks(data, metrics, groups, by_id, results, repo.load_replies)
    untested = _untested_checks(data, by_id, shared, results)
    if errors and errors["unreachable"]["attempts"]:
        lost = errors["unreachable"]
        warnings.append(
            f"{lost['attempts']} attempt(s) at {lost['questions']} question(s) that the baseline answered got no "
            f"reply in the candidate, for example {lost['example']}. That is the network, a gateway or this "
            "platform, so it is not counted against the new version: run it again to test those questions")

    report = {
        "baseline_run_id": baseline_run_id,
        "candidate_run_id": candidate_run_id,
        "verdict": overall_verdict(metrics),
        "min_effect": min_effect,
        "confidence": confidence,
        "cases_compared": len(shared),
        "runs": {
            name: {"attempts": d["attempts"], "incomplete": d["summary"]["incomplete"],
                   **({"error": runs[name]["error"]} if runs[name].get("error") else {}),
                   **({"reply_days": d["days"]} if len(d["days"]) > 1 else {})}
            for name, d in data.items()
        },
        "settings_changed": differences(*(run.get("connection_settings") for run in runs.values())),
        "excluded": {name: d["summary"]["excluded"] for name, d in data.items()},
        "unjudged": unjudged,
        "judges": {name: d["judges"] for name, d in data.items()},
        "rule_versions": versions,
        "warnings": warnings,
        "metrics": metrics,
        "root_causes": roll_up(causes["baseline"], causes["candidate"], by_id),
        "failed_parts": roll_up_parts(causes["baseline"], causes["candidate"]),
        # Scores of different rules say nothing about single replies either.
        "single_failures": None if conflict else find_single_failures(
            results, suite_cases, shared, repo.load_replies, shown),
        "latency_ms": compare_latency(only(base["latency"]), only(cand["latency"]), confidence),
        "needs_review": _needs_review(results, by_id, shared, repo.load_replies),
        **({"lost_questions": gone} if not conflict and (
            gone := _lost_questions(results, by_id, shared, repo.load_replies)) else {}),
        # Only when there is one, so that other reports stay as they were.
        **({"rejected": rejections} if rejections else {}),
        **({"app_errors": errors} if errors and errors["newly"] else {}),
        **({"flaky_drops": drops} if drops else {}),
        **({"small_checks": small} if small else {}),
        **({"untested": untested} if untested else {}),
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
    if final:
        return report
    computed = time.perf_counter()
    stored = repo.create_comparison(report, rows)
    timing.info("comparison %s: read %.2fs, statistics %.2fs, store %.2fs", stored["id"],
                read - started, computed - read, time.perf_counter() - computed)
    return stored
