"""Score the stored results of a run and summarise them."""

from dataclasses import asdict

from app.core.llm_client import LLMClient, get_client
from app.core.repository import Repository
from app.judge.llm_judge import JudgeItem, judge
from app.judge.rules import Score, check, classify_error

UNSCORED = ("config_error", "infra_error")
JUDGE_METRICS = ("correctness", "faithfulness")


def _ordered_results(repo: Repository, run_id: str) -> list[dict]:
    # A stable order keeps judge batches, and so cache hits, the same between runs.
    return sorted(
        repo.list_results(run_id),
        key=lambda r: (str(r["test_case_id"]), r["repeat_index"]),
    )


def judge_item(result: dict, case: dict) -> JudgeItem | None:
    """The judge's input, or None if this case has nothing for it to decide."""
    behaviour = (case.get("expected") or {}).get("behaviour")
    if not behaviour:
        return None
    response = result["response"] or {}
    chunks = (response.get("debug") or {}).get("retrieved_chunks") or []
    return JudgeItem(
        key=str(result["id"]),
        question=str(case["input"].get("message", "")),
        reply=response.get("text", ""),
        expected_behaviour=behaviour,
        chunks=[str(c) for c in chunks] if isinstance(chunks, list) else [],
    )


def score_rules(result: dict, case: dict) -> list[Score]:
    kind = classify_error(result["error"])
    if kind in UNSCORED:
        return []
    if kind == "timeout":
        return [Score("availability", False, result["error"])]
    reply = (result["response"] or {}).get("text", "")
    return [
        Score("availability", True, "the app answered"),
        *check(case.get("expected"), reply, result["latency_ms"]),
    ]


def evaluate_run(
    repo: Repository,
    run_id: str,
    client: LLMClient | None = None,
    use_judge: bool = True,
    variant: str | None = None,
) -> int:
    """Score every result and replace the run's scores. Returns the row count."""
    run = repo.get_run(run_id)
    if run is None:
        raise ValueError("run not found")
    if run["status"] not in ("completed", "failed"):
        raise ValueError("run has not finished")
    cases = {str(c["id"]): c for c in repo.list_cases(run["suite_id"])}

    scores: dict[str, list[Score]] = {}
    pending: list[JudgeItem] = []
    for result in _ordered_results(repo, run_id):
        case = cases[str(result["test_case_id"])]
        rule_scores = score_rules(result, case)
        scores[str(result["id"])] = rule_scores
        answered = classify_error(result["error"]) is None
        if answered and all(s.passed for s in rule_scores):
            item = judge_item(result, case)
            if item:
                pending.append(item)

    if use_judge and pending:
        if client is None:
            client = get_client()
            client.budget.reset_run()  # one evaluation is one budget "run"
        for key, judged in judge(client, pending, variant).items():
            scores[key].extend(judged)

    rows = [
        {"result_id": result_id, **asdict(score)}
        for result_id, result_scores in scores.items()
        for score in result_scores
    ]
    repo.replace_scores(run_id, rows)
    return len(rows)


def _tally(outcomes: list[bool]) -> dict:
    passed = sum(outcomes)
    return {
        "passed": passed,
        "failed": len(outcomes) - passed,
        "pass_rate": round(passed / len(outcomes), 4) if outcomes else None,
    }


def summarize(repo: Repository, run_id: str) -> dict:
    """Per-metric and overall pass rates. A result passes overall when all of
    its scores pass. `unjudged` results passed the rules but have no verdict."""
    run = repo.get_run(run_id)
    cases = {str(c["id"]): c for c in repo.list_cases(run["suite_id"])}
    by_result: dict[str, list[dict]] = {}
    by_metric: dict[str, list[bool]] = {}
    for score in repo.list_scores(run_id):
        by_result.setdefault(str(score["result_id"]), []).append(score)
        by_metric.setdefault(score["metric"], []).append(score["passed"])

    excluded = dict.fromkeys(UNSCORED, 0)
    unjudged = 0
    for result in repo.list_results(run_id):
        kind = classify_error(result["error"])
        if kind in excluded:
            excluded[kind] += 1
            continue
        own = by_result.get(str(result["id"]), [])
        if (
            kind is None and own and all(s["passed"] for s in own)
            and not any(s["metric"] in JUDGE_METRICS for s in own)
            and judge_item(result, cases[str(result["test_case_id"])])
        ):
            unjudged += 1

    return {
        "run_id": run_id,
        "evaluated": bool(by_result),
        "metrics": {m: _tally(v) for m, v in sorted(by_metric.items())},
        "overall": _tally([all(s["passed"] for s in v) for v in by_result.values()]),
        "excluded": excluded,
        "unjudged": unjudged,
    }
