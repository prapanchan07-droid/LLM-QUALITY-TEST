"""The final check: run only the held-out questions, and say no more about them
than counts and pass or block (T40).

It is two ordinary runs of the held-out questions, compared with the ordinary
release rules: nothing about those rules is changed here. The runs are marked,
and everything that lists or shows runs treats them as not existing. Their ids
are check ids, which only this module reads.
"""

import asyncio
import logging

from app.core.comparator import MIN_GROUPS, ComparisonError, compare_runs
from app.core.evaluator import evaluate_run, summarize
from app.core.marks import HELD_OUT, final_check_of, is_final
from app.core.repository import Repository
from app.core.runner import AdapterFactory, build_adapter, create_run, execute_run, held_cases
from app.gate.gate import evaluate, make_policy

MIN_QUESTIONS = 30
# The comparator gives no verdict under this many groups, so a check could only block.
MIN_TOPICS = MIN_GROUPS
TOO_FEW = "too few to judge"
# A standard check, as for a run (NFR-2). One attempt cannot show a changing answer.
REPEATS = 3

logger = logging.getLogger(__name__)


class CheckError(ValueError):
    """The check cannot be made. The message holds no question."""


def size(repo: Repository, suite_id: str) -> dict:
    cases = held_cases(repo, suite_id)
    topics = len({c.get("group_key") or str(c["id"]) for c in cases})
    # "wording": other wordings of the same topics are in the suite that everyone sees.
    by = None if not cases else "wording" if any(c["expected"][HELD_OUT] == "wording" for c in cases) else "topic"
    return {"held_out": len(cases), "topics": topics, "held_out_by": by,
            "can_judge": len(cases) >= MIN_QUESTIONS and topics >= MIN_TOPICS}


def status(run: dict) -> str:
    """running, done or failed."""
    if run["status"] in ("pending", "running"):
        return "running"
    if run["status"] == "failed" or run.get("evaluation_status") == "failed":
        return "failed"
    return "done" if run.get("evaluation_status") == "done" else "running"


def check_of(repo: Repository, suite_id: str, check_id: str) -> dict | None:
    """The run of this suite's check, or None."""
    run = repo.get_run(check_id)
    if run is None or not is_final(run) or str(run["suite_id"]) != suite_id:
        return None
    return run


def start(repo: Repository, suite_id: str, app_version_id: str, baseline_id: str | None,
          repeats: int = REPEATS, policy: dict | None = None) -> str:
    """Store a pending check and return its id. `baseline_id`: an earlier check to
    compare with; without one this check only counts, and can be that baseline.
    CheckError, GateError, or what create_run raises."""
    make_policy(policy)  # refused now, not when the result is read
    if baseline_id is not None:
        baseline = check_of(repo, suite_id, baseline_id)
        if baseline is None:
            raise CheckError("the baseline is not a final check of this suite")
        if status(baseline) != "done":
            raise CheckError("the baseline check has not finished, or it failed")
    return create_run(repo, app_version_id, suite_id, repeats,
                      final_check={"baseline": baseline_id, "policy": policy or {}})


async def run_check(repo: Repository, check_id: str, adapter_factory: AdapterFactory = build_adapter) -> None:
    """Ask the questions, then score them with the rules. No LLM is used."""
    if await execute_run(repo, check_id, adapter_factory) != "completed":
        return
    baseline_id = final_check_of(await asyncio.to_thread(repo.get_run, check_id))["baseline"]
    try:
        # The baseline is scored again, so both have the rules of today. Nothing is sent.
        if baseline_id:
            await asyncio.to_thread(evaluate_run, repo, baseline_id)
        await asyncio.to_thread(evaluate_run, repo, check_id)
    except Exception as exc:  # recorded on the run by evaluate_run
        logger.error("final check %s: scoring failed: %s", check_id, type(exc).__name__)


def _counts(repo: Repository, check_id: str) -> dict:
    """Numbers of attempts. No rationale, question or reply."""
    summary = summarize(repo, check_id)
    attempts = repo.count_results([check_id])[check_id]["results"]
    passed, failed = summary["overall"]["passed"], summary["overall"]["failed"]
    return {
        "attempts": attempts, "passed": passed, "failed": failed,
        "not_scored": attempts - passed - failed,
        "metrics": {name: {k: of[k] for k in ("passed", "failed")} for name, of in summary["metrics"].items()},
    }


def listed(run: dict) -> dict:
    return {"id": str(run["id"]), "app_version_id": str(run["app_version_id"]), "created_at": run["created_at"],
            "status": status(run), "baseline_check_id": final_check_of(run)["baseline"],
            # What this check's verdict was asked to treat differently. Empty: the usual rules.
            "policy": final_check_of(run)["policy"]}


def result(repo: Repository, run: dict) -> dict:
    """Counts and, against a baseline, the verdict of the release rules. Never a
    question, a reply or a reason: the reasons of the rules quote both."""
    check_id = str(run["id"])
    if run["status"] == "completed" and run.get("evaluation_status") is None:
        evaluate_run(repo, check_id)  # the server stopped between the run and its scoring
        run = repo.get_run(check_id)
    held = size(repo, str(run["suite_id"]))
    out = {**listed(run), **held, "repeats": (run["config"] or {}).get("repeats", 1),
           "verdict": None, "note": None, "counts": None}
    if out["status"] == "failed":
        out["note"] = "the check did not finish, for example because the app's daily limit ran out: start a new one"
        return out
    if out["status"] == "running":
        return out
    baseline_id = out["baseline_check_id"]
    out["counts"] = {"candidate": _counts(repo, check_id)}
    if baseline_id:
        if repo.get_run(baseline_id) is None:
            out["note"] = "the baseline check no longer exists"
            return out
        out["counts"]["baseline"] = _counts(repo, baseline_id)
    if not held["can_judge"]:
        out["verdict"] = TOO_FEW
    elif baseline_id is None:
        out["note"] = "nothing to compare with: give this check as baseline_check_id to the next one"
    else:
        policy = make_policy(final_check_of(run)["policy"])
        try:
            report = compare_runs(repo, baseline_id, check_id, policy["min_effect"], policy["confidence"], final=True)
        except (LookupError, ComparisonError) as exc:
            out["note"] = f"the two checks cannot be compared: {exc}"
            return out
        out["verdict"] = evaluate(report, policy)["verdict"]
    return out


def checks_of(repo: Repository, suite_id: str) -> list[dict]:
    """Newest first."""
    return [listed(repo.get_run(str(r["id"]))) for r in repo.list_runs(suite_id=suite_id, final=True)]
