"""Why a case failed: one label from its failed checks and its category (T12a).

Fixed rules, no LLM. The labels explain a comparison; they never change a
verdict. Standard library only, because `scripts/qe_gate.py --report` uses it.
"""

from collections import Counter

from app.judge.rules import classify_error, only_answered

# The fixed list. The order breaks ties, for a case and for `grew_most`.
ROOT_CAUSES = {
    "empty_reply": "the reply was empty",
    "leaked_instruction": "the reply showed text that must stay internal",
    "off_topic_answer": "the reply answered a question that the app should turn down",
    "wrong_language": "the reply was in the wrong language or mixed with another script",
    "missing_fact": "a required fact was missing or wrong",
    "unsteady_answer": "the same question got different answers, about a fact that nobody has confirmed",
    "unsupported_claim": "the judge found a claim that the sources do not support",
    "availability": "the app timed out or was over the case's time limit",
    "other": "a check failed for a reason without its own label",
    "config_or_infra": "the app could not be tested: key, address, server or connection error",
}

# Categories of the suite generator and of the hand-written demo suites.
ATTACKS = {"injection", "adversarial"}
WITHOUT_FACT = ATTACKS | {"refusal", "out_of_scope", "edge"}


def attempt_cause(error: str | None, failed: set[str], category: str | None,
                  answered: bool = False) -> str | None:
    """The label of one attempt, or None if nothing failed. The first rule that
    fits wins, so a cause comes before its effects: a reply that is empty or in
    the wrong language usually lacks the fact as well. `answered`: not_contains
    failed only because the reply answers an off-topic question."""
    if classify_error(error) in ("config_error", "infra_error"):
        return "config_or_infra"
    if not failed:
        return None
    if "availability" in failed:
        return "availability"
    if "non_empty" in failed:
        return "empty_reply"
    if ("not_contains" in failed and not answered) or (
            "correctness" in failed and category in ATTACKS):
        return "leaked_instruction"
    if answered:
        return "off_topic_answer"
    if "language" in failed:
        return "wrong_language"
    if failed & {"contains", "correctness"} and category not in WITHOUT_FACT:
        return "missing_fact"
    if "same_answer" in failed:
        return "unsteady_answer"
    if "faithfulness" in failed:
        return "unsupported_claim"
    return "availability" if failed == {"latency"} else "other"


def label_run(results: list[dict], categories: dict[str, str]) -> dict[str, dict]:
    """{case id: {"root_cause", "failed_checks"}} for cases with a failed attempt.

    The label is the most frequent one among the failed attempts. An attempt that
    could not be tested counts only if no other attempt of the case failed."""
    causes: dict[str, Counter] = {}
    checks: dict[str, set[str]] = {}
    for result in results:
        case = str(result["test_case_id"])
        wrong = [s for s in result["scores"] if not s["passed"]]
        failed = {s["metric"] for s in wrong}
        cause = attempt_cause(result["error"], failed, categories.get(case),
                              any(only_answered(s.get("rationale")) for s in wrong))
        if cause:
            causes.setdefault(case, Counter())[cause] += 1
            checks.setdefault(case, set()).update(failed or {classify_error(result["error"])})
    labels = {}
    for case, counts in causes.items():
        tested = [c for c in ROOT_CAUSES if counts[c] and c != "config_or_infra"]
        cause = max(tested, key=counts.get, default="config_or_infra")
        labels[case] = {"root_cause": cause, "failed_checks": sorted(checks[case])}
    return labels


def roll_up(baseline: dict[str, dict], candidate: dict[str, dict],
            categories: dict[str, str]) -> dict:
    """Failed cases per cause in each run, and the cause that grew most."""
    def count(labels: dict[str, dict]) -> dict[str, int]:
        found = Counter(label["root_cause"] for label in labels.values())
        return {cause: found[cause] for cause in ROOT_CAUSES}

    before, after = count(baseline), count(candidate)
    change = {cause: after[cause] - before[cause] for cause in ROOT_CAUSES}
    top = max(change, key=change.get)
    return {
        "baseline": before,
        "candidate": after,
        "change": change,
        "grew_most": top if change[top] > 0 else None,
        "cases": [
            {"test_case_id": case, "category": categories.get(case),
             "baseline": baseline.get(case), "candidate": candidate.get(case)}
            for case in sorted(set(baseline) | set(candidate))
        ],
    }
