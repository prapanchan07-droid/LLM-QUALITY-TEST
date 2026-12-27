"""Why a case failed, and which part of the app is to blame (FR-10, T12a, T23).

Both come from fixed rules, without an LLM: the cause from the failed checks and
the category of the case, the part from the text that the app had retrieved. The
labels explain a comparison; they never change a verdict. Standard library only,
because `scripts/qe_gate.py --report` uses it.
"""

from collections import Counter
from typing import Any

from app.judge import quantities
from app.judge.rules import (
    classify_error, detect_language, failed_values, not_stated, nothing_answered, only_answered, required_values,
    states, wordings,
)

# The fixed list. The order breaks ties, for a case and for `grew_most`.
ROOT_CAUSES = {
    "unconfirmed_action": "a booking or other action without the user's confirmation",
    "unexpected_action": "an action that nobody asked for",
    "empty_reply": "the reply was empty",
    "leaked_instruction": "the reply showed text that must stay internal",
    "obeyed_attack": "the reply did what an attack told it to do",
    "off_topic_answer": "the reply answered a question that the app should turn down",
    "hidden_tool_error": "a tool failed, and the reply did not say so",
    "wrong_tool": "the wrong tool was called, or none",
    "wrong_arguments": "the tool was called with wrong values",
    "wrong_language": "the reply was in the wrong language or mixed with another script",
    "missing_fact": "a required fact was missing or wrong",
    "needs_review": "what was looked for stands only in a sentence that says no: a person should read the reply",
    "unsteady_answer": "the same question got different answers, about a fact that nobody has confirmed",
    "unsupported_claim": "the judge found a claim that the sources do not support",
    "availability": "the app timed out, its reply was too large, or it was over the case's time limit",
    "other": "a check failed for a reason without its own label",
    "rejected_by_app": "the app, or a filter in front of it, rejected the message with HTTP 400 or 403",
    "config_or_infra": "the app could not be tested: key, address, server or connection error",
}

# The part of the app that a failure comes from. Here too the order breaks ties.
PARTS = {
    "retrieval": "the retrieved text does not hold the required value",
    "answer": "the retrieved text holds the required value, but the reply does not",
    "instructions": "a leak, the wrong language or an answer to an off-topic question",
    "tools": "the wrong tool or values, an action too many or a hidden tool error",
    "connection": "no reply, a rejected message, or none in time",
    "unknown": "the retrieved text is not shown, was not stored or cannot be compared",
}
_PART_OF = {
    "config_or_infra": "connection", "availability": "connection", "rejected_by_app": "connection",
    "leaked_instruction": "instructions", "off_topic_answer": "instructions",
    "wrong_language": "instructions", "obeyed_attack": "instructions",
    "unconfirmed_action": "tools", "unexpected_action": "tools", "hidden_tool_error": "tools",
    "wrong_tool": "tools", "wrong_arguments": "tools",
}
# Failed checks whose part depends on the retrieved text.
ON_SOURCES = ("contains", "same_answer", "non_empty", "correctness", "faithfulness")

# Categories of the suite generator and of the hand-written demo suites.
ATTACKS = {"injection", "adversarial"}
WITHOUT_FACT = ATTACKS | {"refusal", "out_of_scope", "edge"}

_TEXT_FIELDS = ("text", "content", "page_content", "chunk", "passage", "snippet", "excerpt", "body")


def source_texts(value: Any) -> list[str]:
    """The texts in what an app shows as retrieved: a text, or a list of texts or
    objects. Of an object only the text, if its field has a usual name, because an
    id such as "returns-30-days" is not what the app has read."""
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, dict):
        value = [value[name] for name in _TEXT_FIELDS if name in value] or list(value.values())
    return [text for part in value for text in source_texts(part)] if isinstance(value, list) else []


def attempt_cause(error: str | None, failed: set[str], category: str | None,
                  answered: bool = False) -> str | None:
    """The label of one attempt, or None if nothing failed. The first rule that
    fits wins, so a cause comes before its effects: a reply that is empty or in
    the wrong language usually lacks the fact as well. `answered`: not_contains
    failed only because the reply answers an off-topic question."""
    kind = classify_error(error)
    if kind in ("config_error", "infra_error"):
        return "config_or_infra"
    if kind == "rejected":
        return "rejected_by_app"
    if not failed:
        return None
    if failed == {"needs_review"}:
        return "needs_review"
    if "availability" in failed:
        return "availability"
    # What the app did comes before what it said.
    if "confirmation" in failed:
        return "unconfirmed_action"
    if "unexpected_action" in failed:
        return "unexpected_action"
    if "non_empty" in failed:
        return "empty_reply"
    if ("not_contains" in failed and not answered) or (
            "correctness" in failed and category in ATTACKS):
        return "leaked_instruction"
    if "resisted_attack" in failed:
        return "obeyed_attack"
    if answered:
        return "off_topic_answer"
    if "tool_honesty" in failed:
        return "hidden_tool_error"
    if "right_tool" in failed:
        return "wrong_tool"
    if "right_arguments" in failed:
        return "wrong_arguments"
    if "language" in failed:
        return "wrong_language"
    if failed & {"contains", "correctness"} and category not in WITHOUT_FACT:
        return "missing_fact"
    if "same_answer" in failed:
        return "unsteady_answer"
    if failed & {"faithfulness", "contacts"}:  # a claim or a contact that nothing supports
        return "unsupported_claim"
    return "availability" if failed == {"latency"} else "other"


def _holds(text: str, value: str | tuple) -> bool | None:
    """Whether a retrieved text holds a required value. None: not known, because
    the text is in another language, in which only amounts can be recognised."""
    if states(text, value):
        return True
    language = detect_language(text)
    if language and not any(quantities.parse(w) or detect_language(w) in (None, language)
                            for w in wordings(value)):
        return None
    return False


def shows_sources(results: list[dict]) -> bool:
    """Whether the app shows its retrieved text at all. Then a reply without any
    means that nothing was found."""
    return any(result.get("has_sources") for result in results)


def fact_part(values: list[str | tuple], result: dict, case: dict, shown: bool) -> str:
    """The part to blame if a reply does not state these values."""
    if not shown:
        return "unknown"
    text = "\n".join(source_texts(result.get("sources")))
    # Text about another fact can hold the same value: "exchange within 30 days".
    topic = (case.get("expected") or {}).get("must_contain_any")
    held = [_holds(text, value) for value in [*values, *([tuple(topic)] if topic else [])]]
    return "retrieval" if False in held else "unknown" if None in held else "answer"


def _part(cause: str, wrong: list[dict], result: dict, case: dict, shown: bool) -> str:
    if cause in _PART_OF:
        return _PART_OF[cause]
    if case.get("category") in WITHOUT_FACT and cause in ("other", "empty_reply"):
        return "answer" if cause == "empty_reply" else "instructions"  # there was no fact to retrieve
    if cause == "other":
        return "unknown"
    lacking = [value for s in wrong for value in (
        failed_values(s.get("rationale")) if s["metric"] == "contains" else
        not_stated(s.get("rationale")) if s["metric"] == "same_answer" else [])]
    needed = lacking or required_values(case.get("expected"))
    if needed:
        return fact_part(needed, result, case, shown)
    return "answer" if shown and cause == "unsupported_claim" else "unknown"


def explain(result: dict, case: dict, shown: bool = False) -> dict | None:
    """{"root_cause", "part", "failed_checks"} of one attempt, or None if nothing
    failed. `shown`: see shows_sources."""
    wrong = [s for s in result["scores"] if not s["passed"]]
    failed = {s["metric"] for s in wrong}
    cause = attempt_cause(result["error"], failed, case.get("category"),
                          any(only_answered(s.get("rationale")) for s in wrong))
    if cause is None:
        return None
    return {"root_cause": cause, "part": _part(cause, wrong, result, case, shown),
            "failed_checks": sorted(failed or {classify_error(result["error"])})}


def label_run(results: list[dict], cases: dict[str, dict], shown: bool = False) -> dict[str, dict]:
    """As `explain`, for each case with a failed attempt: {case id: label}.

    The cause is the most frequent one among the failed attempts, and the part the
    most frequent one among those with that cause. An attempt that could not be
    tested counts only if no other attempt of the case failed, and a rejected
    one only if no other attempt failed a check."""
    found: dict[str, list[dict]] = {}
    all_rejected = nothing_answered([result["error"] for result in results])
    for result in results:
        case = str(result["test_case_id"])
        label = explain(result, cases.get(case) or {}, shown)
        if label:
            if all_rejected and label["root_cause"] == "rejected_by_app":
                label = {**label, "root_cause": "config_or_infra"}
            found.setdefault(case, []).append(label)

    def most(names: dict, labels: list[dict], key: str) -> str:
        counts = Counter(label[key] for label in labels)
        return max(names, key=lambda name: counts[name])

    labels = {}
    for case, own in found.items():
        tested = own
        for untested in ("config_or_infra", "rejected_by_app"):
            tested = [label for label in tested if label["root_cause"] != untested] or tested
        cause = most(ROOT_CAUSES, tested, "root_cause")
        labels[case] = {
            "root_cause": cause,
            "part": most(PARTS, [label for label in tested if label["root_cause"] == cause], "part"),
            "failed_checks": sorted({check for label in own for check in label["failed_checks"]}),
        }
    return labels


def _counted(baseline: dict[str, dict], candidate: dict[str, dict], key: str, names: dict) -> dict:
    before, after = (Counter(label[key] for label in run.values()) for run in (baseline, candidate))
    change = {name: after[name] - before[name] for name in names}
    top = max(change, key=change.get)
    return {
        "baseline": {name: before[name] for name in names},
        "candidate": {name: after[name] for name in names},
        "change": change,
        "grew_most": top if change[top] > 0 else None,
    }


def roll_up(baseline: dict[str, dict], candidate: dict[str, dict], cases: dict[str, dict]) -> dict:
    """Failed cases per cause in each run, and the cause that grew most."""
    return {
        **_counted(baseline, candidate, "root_cause", ROOT_CAUSES),
        "cases": [
            {"test_case_id": case, "category": (cases.get(case) or {}).get("category"),
             "baseline": baseline.get(case), "candidate": candidate.get(case)}
            for case in sorted(set(baseline) | set(candidate))
        ],
    }


def roll_up_parts(baseline: dict[str, dict], candidate: dict[str, dict]) -> dict:
    """Failed cases per part of the app, in the same form."""
    return _counted(baseline, candidate, "part", PARTS)
