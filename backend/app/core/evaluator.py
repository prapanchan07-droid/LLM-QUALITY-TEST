"""Score the stored results of a run and summarise them."""

import logging
import time
from dataclasses import asdict

from psycopg import OperationalError

from app.adapters.http_chat import response_path, sources_in
from app.core.jobs import working_on
from app.core.llm_client import LLMClient, get_client
from app.core.marks import is_final
from app.core.repository import Repository
from app.core.root_cause import source_texts
from app.core.runner import STORE_WAITS_S, is_incomplete
from app.judge.llm_judge import JudgeItem, judge
from app.judge.rules import (AGAINST_APP, CARRIED_OVER, NEEDS_REVIEW, RULE_VERSION, Score, check, classify_error,
                             nothing_answered, same_answer)
from app.packs.agent import check_tools, tool_calls

UNSCORED = ("config_error", "infra_error", "rejected")
JUDGE_METRICS = ("correctness", "faithfulness")

logger = logging.getLogger(__name__)


def _ordered_results(repo: Repository, run_id: str) -> list[dict]:
    # A stable order keeps judge batches, and so cache hits, the same between runs.
    return sorted(
        repo.list_results(run_id),
        key=lambda r: (str(r["test_case_id"]), r["repeat_index"]),
    )


def judge_item(result: dict, case: dict, sources: str | None = None) -> JudgeItem | None:
    """The judge's input, or None if this case has nothing for it to decide.
    `sources`: where the retrieved text is, if the owner has set it."""
    behaviour = (case.get("expected") or {}).get("behaviour")
    # The judge was calibrated on single messages, not on conversations (T47).
    if not behaviour or case["input"].get("history"):
        return None
    response = result["response"] or {}
    chunks, _ = sources_in(response, sources)
    if sources:
        chunks = source_texts(chunks)
    return JudgeItem(
        key=str(result["id"]),
        question=str(case["input"].get("message", "")),
        reply=response.get("text", ""),
        expected_behaviour=behaviour,
        chunks=[str(c) for c in chunks] if isinstance(chunks, list) else [],
    )


def score_rules(result: dict, case: dict, calls: list[dict] | None = None,
                shown: bool = True, sources: str | None = None) -> list[Score]:
    """`calls` and `shown`: the tool calls of the reply, for a case with expected
    ones (app/packs/agent.py). `sources`: where the retrieved text is."""
    kind = classify_error(result["error"])
    if kind in UNSCORED:
        return []
    if kind in AGAINST_APP:
        return [Score("availability", False, result["error"])]
    reply = (result["response"] or {}).get("text", "")
    seen = ""
    if "known_contacts" in (case.get("expected") or {}):
        chunks, _ = sources_in(result["response"] or {}, sources)
        asked = case.get("input") or {}
        earlier = [str(turn.get("content", "")) for turn in asked.get("history") or []]
        seen = "\n".join([str(asked.get("message", "")), *earlier, *source_texts(chunks)])
    return [
        Score("availability", True, "the app answered"),
        *check(case.get("expected"), reply, result["latency_ms"], seen),
        *check_tools(case.get("expected") or {}, reply or "", calls, shown),
    ]


def evaluate_run(
    repo: Repository,
    run_id: str,
    client: LLMClient | None = None,
    use_judge: bool = False,
    variant: str | None = None,
    judge_by: str | None = None,
) -> int:
    """Score every result and replace the run's scores. Returns the row count.

    `use_judge` sends replies to an external LLM: only with the owner's permission.
    `judge_by` names another judge than the default one, which needs its own.

    Progress is recorded on the run. Only the exception type is stored or
    logged, because a message could hold a URL or a key.
    """
    run = repo.get_run(run_id)
    if run is None:
        raise ValueError("run not found")
    if run["status"] not in ("completed", "failed"):
        raise ValueError("run has not finished")
    try:
        repo.set_evaluation(run_id, "running")
        with working_on(repo, "evaluation", run_id):
            count, note = _score_run(repo, run, client, use_judge, variant, judge_by)
        repo.set_evaluation(run_id, "done", note)
    except Exception as exc:
        logger.error("evaluation of run %s failed: %s", run_id, type(exc).__name__)
        try:
            repo.set_evaluation(run_id, "failed", f"{type(exc).__name__} during evaluation")
        except Exception as inner:
            logger.error("run %s: could not store the failure: %s", run_id, type(inner).__name__)
        raise
    return count


def evaluate_in_background(repo: Repository, run_id: str, **kwargs) -> None:
    """For background tasks: the failure is already logged and recorded."""
    try:
        evaluate_run(repo, run_id, **kwargs)
    except Exception as exc:
        logger.debug("background evaluation of %s ended with %s", run_id, type(exc).__name__)


def _response_path(repo: Repository, run: dict, part: str) -> str | None:
    version = repo.get_version(run.get("app_version_id")) or {}
    app = repo.get_app(version.get("app_id")) or {}
    return response_path(part, run.get("connection_settings"), (app.get("profile") or {}).get("http"))


def _score_run(
    repo: Repository,
    run: dict,
    client: LLMClient | None,
    use_judge: bool,
    variant: str | None,
    judge_by: str | None,
) -> tuple[int, str | None]:
    """The number of scores, and what the person should know about them."""
    run_id = str(run["id"])
    cases = {str(c["id"]): c for c in repo.list_cases(run["suite_id"], held_out=is_final(run))}
    wants_sources = use_judge or any("known_contacts" in (c.get("expected") or {}) for c in cases.values())
    sources = _response_path(repo, run, "sources") if wants_sources else None

    scores: dict[str, list[Score]] = {}
    pending: list[JudgeItem] = []
    flagged: set[str] = set()  # results that need review
    compared: dict[str, dict[str, str]] = {}  # {case: {result: reply}}, for facts that nobody confirmed
    results = _ordered_results(repo, run_id)
    calls = {}
    if any("tools" in (c.get("expected") or {}) for c in cases.values()):
        path = _response_path(repo, run, "tool_calls")
        calls = {str(r["id"]): tool_calls(r["response"], path) for r in results}
    # An app that shows no calls in any reply does not report them there.
    shown = any(found is not None for found in calls.values())
    for result in results:
        case = cases[str(result["test_case_id"])]
        rule_scores = score_rules(result, case, calls.get(str(result["id"])), shown, sources)
        scores[str(result["id"])] = rule_scores
        answered = classify_error(result["error"]) is None
        if answered and (case.get("expected") or {}).get("same_answer"):
            compared.setdefault(str(case["id"]), {})[str(result["id"])] = (result["response"] or {}).get("text", "")
        if answered and all(s.passed for s in rule_scores if s.metric != NEEDS_REVIEW):
            item = judge_item(result, case, sources)
            if item:
                pending.append(item)
                if any(s.metric == NEEDS_REVIEW for s in rule_scores):
                    flagged.add(item.key)

    for case_id, replies in compared.items():
        same = same_answer(cases[case_id]["expected"]["same_answer"], list(replies.values()))
        for result_id, score in zip(replies, same):
            scores[result_id].append(score)

    # The judge stops when the quota is used up, so what a person would have to
    # read goes first.
    pending.sort(key=lambda item: item.key not in flagged)

    note = None
    old = [score for score in repo.list_scores(run_id) if score["judge"] != "rule"]
    eligible = {item.key for item in pending}
    saved = _saved(old, eligible, (RULE_VERSION,))
    # An older verdict needs a reply that passes every check of today.
    passing = {key for key in eligible if all(s.passed for s in scores[key] if s.metric != NEEDS_REVIEW)}
    carried = _saved(old, passing, CARRIED_OVER.get(RULE_VERSION, ()))
    judged_by_key: dict[str, list[Score]] = {}
    if use_judge and pending:
        if client is None:
            client = get_client()
            client.budget.reset_run()  # one evaluation is one budget "run"
        judged_by_key = judge(client, pending, variant, judge_by)
    # D5: a saved verdict stays when nothing takes its place, because the reply
    # did not change: the judge was not asked, or gave no answer (quota, provider
    # down, no key). Not beside new verdicts of another judge: a run that holds
    # two judges cannot be compared on them.
    judges_now = {score.judge for found in judged_by_key.values() for score in found}
    # Carrying over never puts two judges into a run.
    if len(judges_now | {score.judge for found in carried.values() for score in found}) > 1:
        carried = {key: found for key, found in carried.items()
                   if len(judges_now) == 1 and {score.judge for score in found} <= judges_now}
    kept = 0
    moved: set[str] = set()  # of them, carried over
    for key, found in {**saved, **carried}.items():
        if key not in judged_by_key and (not judges_now or {score.judge for score in found} <= judges_now):
            scores[key].extend(found)
            kept += 1
            if key in carried:
                moved.add(key)
    for key, judged in judged_by_key.items():
        scores[key].extend(judged)
    if use_judge:
        missing = len(pending) - len(judged_by_key)
        if missing:  # D4
            which = "every call failed" if missing == len(pending) else f"{missing} of {len(pending)} replies"
            note = (f"the judge gave no verdict ({which}): its quota was used up, the provider failed or its "
                    "answers could not be read. Evaluate again with the judge to try them")
            if kept:
                note += f"; the earlier verdicts of {kept} of these replies are kept"
    if results and all(classify_error(r["error"]) in UNSCORED for r in results):
        # A run that looks done and shows nothing (D6).
        first = results[0]["error"]
        note = f"no reply could be scored: all {len(results)} attempt(s) failed, for example {first}"
        if first in ("HTTP 401", "HTTP 403", "HTTP 404") or str(first).endswith("is not set"):
            note += ". Check the app's key and address"

    rows = [
        {"result_id": result_id, **asdict(score)}
        for result_id, result_scores in scores.items()
        for score in result_scores
    ]
    if moved:
        older = sorted({s["rule_version"] for s in old
                        if str(s["result_id"]) in moved and s.get("rule_version") != RULE_VERSION})
        said = (f"saved AI verdicts of {_replies(len(moved))} were carried over from rule "
                f"version{'s' if len(older) > 1 else ''} {_listed(older)}")
        note = f"{note}. {said}" if note else said
    removed = _removed_note(old, rows)
    if removed:
        note = f"{note}. {removed}" if note else removed
    _keep_scores(repo, run_id, rows)
    return len(rows), note


def _keep_scores(repo: Repository, run_id: str, rows: list[dict]) -> None:
    """All scores of a run are replaced in one transaction, so it can be tried
    again. Else a moment without the database loses the judge's verdicts, which
    cost quota."""
    for number, wait in enumerate(STORE_WAITS_S, 1):
        time.sleep(wait)
        try:
            repo.replace_scores(run_id, rows)
            return
        except OperationalError as exc:
            logger.warning("run %s: could not store the scores (try %d): %s", run_id, number, type(exc).__name__)
            if number == len(STORE_WAITS_S):
                raise


def _saved(old: list[dict], keys: set[str], versions: tuple[int, ...]) -> dict[str, list[Score]]:
    """The saved verdicts on these results that were made under one of these rule
    versions, as scores of the current one: no comparison accepts a mix. One from
    an older version says so in its rationale, which outlasts the run's note."""
    found: dict[str, list[Score]] = {}
    for score in old:
        key = str(score["result_id"])
        version = score.get("rule_version")
        if version in versions and key in keys:
            why = score["rationale"]
            if version != RULE_VERSION:
                why = f"{why} (carried over from rule version {version})"
            found.setdefault(key, []).append(Score(
                score["metric"], score["passed"], why, judge=score["judge"],
                value=score["value"], rule_version=RULE_VERSION))
    return found


def _listed(numbers: list[int]) -> str:
    """"6", "6 and 7", "6, 7 and 8"."""
    *first, last = map(str, numbers)
    return f"{', '.join(first)} and {last}" if first else last


def _replies(count: int) -> str:
    return "1 reply" if count == 1 else f"{count} replies"


def _removed_note(old: list[dict], rows: list[dict]) -> str | None:
    """What the person is told when saved verdicts do not survive an evaluation,
    so that it never happens unnoticed. It must not start with "the judge": a
    comparison reads that as "the judge was asked"."""
    stays = {(row["result_id"], row["metric"], row["judge"]) for row in rows}
    gone = {str(score["result_id"]) for score in old
            if (str(score["result_id"]), score["metric"], score["judge"]) not in stays}
    if not gone:
        return None
    return (f"saved verdicts of the AI judge on {_replies(len(gone))} were removed: they were made under rules too "
            "old to carry over or by another judge, or the reply no longer passes the rules. To have them again, "
            "evaluate with the judge")


def _tally(outcomes: list[bool]) -> dict:
    passed = sum(outcomes)
    return {
        "passed": passed,
        "failed": len(outcomes) - passed,
        "pass_rate": round(passed / len(outcomes), 4) if outcomes else None,
    }


def summarize(repo: Repository, run_id: str) -> dict:
    """Per-metric and overall pass rates of one stored run."""
    loaded = repo.load_runs([run_id])
    run = loaded["runs"][run_id]
    return summarize_loaded(
        run, loaded["cases"].get(run["suite_id"], []), loaded["results"].get(run_id, [])
    )


def summarize_loaded(run: dict, suite_cases: list[dict], results: list[dict]) -> dict:
    """The summary from data already read. A result passes overall when all of
    its scores pass. `unjudged` results passed the rules but have no verdict.
    `needs_review` counts the replies that hold a required fact only in a
    sentence that says no: they do not count as passing `contains`."""
    cases = {str(c["id"]): c for c in suite_cases}
    by_result: dict[str, list[dict]] = {}
    by_metric: dict[str, list[bool]] = {}
    # "rejected" is listed only when there is one, so that other summaries stay as they were.
    excluded = dict.fromkeys(UNSCORED[:2], 0)
    all_rejected = nothing_answered([result["error"] for result in results])
    unjudged = unscored = needs_review = 0
    for result in results:
        own = result["scores"]
        if own:
            by_result[str(result["id"])] = own
        flagged = any(score["metric"] == NEEDS_REVIEW for score in own)
        needs_review += flagged
        for score in own:
            if score["metric"] != NEEDS_REVIEW:
                by_metric.setdefault(score["metric"], []).append(
                    score["passed"] and not (flagged and score["metric"] == "contains"))
        kind = classify_error(result["error"])
        if kind == "rejected" and all_rejected:
            kind = "config_error"
        if kind in UNSCORED:
            excluded[kind] = excluded.get(kind, 0) + 1
            continue
        unscored += not own
        expected = cases[str(result["test_case_id"])].get("expected") or {}
        if (
            kind is None and own and all(s["passed"] for s in own if s["metric"] != NEEDS_REVIEW)
            and not any(s["metric"] in JUDGE_METRICS for s in own)
            and expected.get("behaviour")  # there was something for the judge
        ):
            unjudged += 1

    stored = run.get("expected_results")
    if stored is None:  # runs from before the column existed
        stored = len(suite_cases) * (run["config"] or {}).get("repeats", 1)
    return {
        "run_id": str(run["id"]),
        # A run that was continued has new replies, so it must be evaluated again.
        "evaluated": bool(by_result) and not unscored and run["status"] in ("completed", "failed"),
        "metrics": {m: _tally(v) for m, v in sorted(by_metric.items())},
        "overall": _tally([all(s["passed"] for s in v) for v in by_result.values()]),
        "excluded": excluded,
        "unjudged": unjudged,
        "needs_review": needs_review,
        "incomplete": is_incomplete(run, len(results), stored),
        "evaluation_status": run.get("evaluation_status"),
        "evaluation_error": run.get("evaluation_error"),
    }
