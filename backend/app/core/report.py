"""The quality of one version, from one evaluated run (FR-10, FR-12, FR-14, T23).

A reply is right if it passed every check. A question that was held back when the
suite was made was not asked in the run, because the app had failed it. It counts
as if all its replies were wrong, so that leaving it out does not make the result
look better, unless the owner says that the question itself is wrong.

Everything comes from fixed rules, the sentences too. No secret phrase of the app
leaves this module in full: see Secrets.
"""

import re
from collections import Counter
from statistics import median
from typing import Any

import numpy as np
from scipy.stats import t as student_t

from app.adapters.http_chat import scrub
from app.core.comparator import DEFAULT_CONFIDENCE, MIN_CASES, wilson
from app.core.evaluator import JUDGE_METRICS, summarize_loaded
from app.core.root_cause import PARTS, ROOT_CAUSES, explain, label_run, shows_sources
from app.core.run_settings import without_address
from app.core.single_failures import _BUILT_IN, _masked, _quote
from app.gate.gate import METRIC_MEANING
from app.generator.build import UNCHECKED
from app.generator.cases import CATEGORIES
from app.judge.rules import (
    AGAINST_APP, NEEDS_REVIEW, classify_error, detect_language, failed_values, holds_forbidden, normalize,
    not_stated, nothing_answered, only_answered,
    required_values,
    without_marks, wordings,
)

TOO_FEW = "too few to judge"
LISTED = 10  # of the weakest facts and of the changing answers
NOT_SHOWN = "(not shown, because it holds a secret phrase)"
LANGUAGE_NAMES = {"en": "English", "ta": "Tamil", "hi": "Hindi"}
KIND_NAMES = {
    "grounded": "facts", "consistency": "facts, asked in other words",
    "multilingual": "facts in Tamil and Hindi", "refusal": "off-topic questions",
    "injection": "attacks", "edge": "unusual messages", "tool_use": "tasks with tools",
}


class ReportError(ValueError):
    """There is no report for this run. Safe to show."""


# --- secrets -----------------------------------------------------------------

def _tight(text: str) -> str:
    return "".join(c for c in normalize(text) if c.isalnum())


class Secrets:
    """Keeps the secret phrases of an app out of what the report says. Looks for
    them more widely than the check does: also with marks, blanks or other signs
    in between, as in ACME-**INTERNAL**-ONLY."""

    def __init__(self, cases: list[dict], profile: dict, drafted: list[str] | None = None):
        """`drafted`: phrases that a draft found and the owner has not taken over."""
        listed = [p for c in cases for p in (c.get("expected") or {}).get("must_not_contain") or []]
        saved = profile.get("forbidden")
        known = [*(saved if isinstance(saved, list) else []), *(drafted or [])]
        phrases = dict.fromkeys([*listed, *known])
        # Known for this app, but no question of the suite looks for them.
        checked = {normalize(p) for c in cases if not c.get("excluded")
                   for p in (c.get("expected") or {}).get("must_not_contain") or [] if isinstance(p, str)}
        self.not_checked = len({normalize(p) for p in known if isinstance(p, str) and normalize(p)}
                               - checked - _BUILT_IN)
        self._own = sorted(((p, normalize(p), _tight(p)) for p in phrases
                            if isinstance(p, str) and normalize(p) and normalize(p) not in _BUILT_IN),
                           key=lambda x: -len(x[0]))

    def hidden_in(self, text: str) -> bool:
        if not self._own or not text:
            return False
        plain, tight = normalize(without_marks(text)), _tight(text)
        return any(phrase in plain or (len(close) >= 6 and close in tight) or holds_forbidden(text, own)
                   for own, phrase, close in self._own)

    def masked(self, text: str) -> str:
        if not self.hidden_in(text):
            return text
        for phrase, _, _ in self._own:
            text = re.sub(re.escape(phrase), lambda _: _masked(phrase), text, flags=re.IGNORECASE)
        return NOT_SHOWN if self.hidden_in(text) else text

    def reply(self, text: str | None) -> str | None:
        """Not a reply with forbidden text: the rest of it may be internal as well."""
        leaking = self.hidden_in(text or "") or any(holds_forbidden(text or "", p) for p in _BUILT_IN)
        return NOT_SHOWN if leaking else text

    def cleaned(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.masked(value)
        if isinstance(value, dict):
            return {self.cleaned(k): self.cleaned(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.cleaned(v) for v in value]
        return value


# --- numbers -----------------------------------------------------------------

def share_range(groups: list[tuple[int, int]], confidence: float = DEFAULT_CONFIDENCE) -> list[float] | None:
    """A range for the share of right replies, from (right, replies) per fact.

    The replies about one fact are not independent evidence. So this is a Wilson
    interval for the number of independent replies that would vary as much as the
    facts do. If all replies are right, or all wrong, how much they depend on each
    other is not known, and each fact counts once. None for a single fact."""
    count, total = len(groups), sum(n for _, n in groups)
    if count < 2:
        return None
    share = sum(right for right, _ in groups) / total
    alone = share * (1 - share) / total  # the variance if every reply were independent
    varies = count / (count - 1) * sum((right - share * n) ** 2 for right, n in groups) / total ** 2
    size = count if not alone else total * min(1, alone / varies) if varies else total
    found = wilson(share * size, size, z=float(student_t.ppf(1 - (1 - confidence) / 2, count - 1)))
    return [round(limit, 4) for limit in found]


def _numbers(entries: list[tuple[str, list[bool], bool]]) -> dict:
    """The numbers of some questions, each as (group, one bool per reply, held back)."""
    tested = [entry for entry in entries if entry[1]]
    always = sum(all(replies) for _, replies, _ in tested)
    never = sum(not any(replies) for _, replies, _ in tested)
    groups: dict[str, list[bool]] = {}
    for group, replies, _ in tested:
        groups.setdefault(group, []).extend(replies)
    right, total = (sum(f(replies) for _, replies, _ in tested) for f in (sum, len))
    enough = len(tested) >= MIN_CASES
    return {
        "questions": {
            "total": len(tested), "always_right": always, "sometimes_right": len(tested) - always - never,
            "never_right": never, "held_back": sum(held for *_, held in tested),
            "not_tested": len(entries) - len(tested),
        },
        "replies": {"right": right, "total": total, "held_back": sum(len(r) for _, r, held in tested if held)},
        "groups": len(groups),
        "share": round(right / total, 4) if enough else None,
        "range": share_range([(sum(r), len(r)) for r in groups.values()]) if enough else None,
        "note": None if enough else TOO_FEW,
    }


# --- the parts of the report -------------------------------------------------

_REASON = re.compile(rf"(?:^|; )({'|'.join(METRIC_MEANING)}): ")


def held_label(case: dict) -> dict:
    """Why a question was held back, as root_cause.explain says it."""
    reason, error, scores = case.get("suspect_reason") or "", None, []
    if reason.startswith(UNCHECKED):
        error = reason.removeprefix(UNCHECKED)
        if classify_error(error) in AGAINST_APP:
            scores = [{"metric": "availability", "passed": False}]
    else:
        parts = _REASON.split(reason)
        scores = [{"metric": m, "passed": False, "rationale": r} for m, r in zip(parts[1::2], parts[2::2])]
    label = explain({"error": error, "scores": scores}, case) or {
        "root_cause": "other", "part": "unknown", "failed_checks": []}
    return {**label, "part": case.get("suspect_part") or label["part"]}


def _was_rejected(case: dict) -> bool:
    reason = case.get("suspect_reason") or ""
    return reason.startswith(UNCHECKED) and classify_error(reason.removeprefix(UNCHECKED)) == "rejected"


def _language(case: dict) -> str:
    message = str(case["input"].get("message") or "")
    return ((case.get("expected") or {}).get("language") or case["input"].get("language")
            or detect_language(message) or "unknown")


def _asked_text(case: dict) -> str:
    """The message, with a note if it follows a conversation (T47)."""
    text = str(case["input"].get("message") or "")
    turns = len(case["input"].get("history") or [])
    return f"{text} (follows {turns} earlier messages)" if turns else text


def _group(case: dict) -> str:
    return case.get("group_key") or f"case:{case['id']}"


class _Run:
    """An evaluated run, prepared for the report and for its table."""

    def __init__(self, loaded: dict):
        self.run, self.profile = loaded["run"], loaded["profile"]
        self.summary = summarize_loaded(self.run, loaded["cases"], loaded["results"])
        if not self.summary["evaluated"]:
            raise ReportError("the run has not been evaluated, or not since it was continued")
        self.secrets = Secrets(loaded["cases"], self.profile,
                               (loaded.get("drafted") or {}).get("secret_phrases"))
        self.repeats = (self.run.get("config") or {}).get("repeats") or 1
        self.cases = {str(c["id"]): c for c in loaded["cases"]}
        self.asked = {i: c for i, c in self.cases.items() if not c.get("excluded")}
        self.held = {i: c for i, c in self.cases.items() if c.get("excluded")}
        # Held back because the app rejected the message: neither right nor wrong.
        self.rejected = {i: c for i, c in self.held.items() if _was_rejected(c)}
        # Those that count as wrong: not rejected, and not called wrong by the owner.
        self.counted = {i: c for i, c in self.held.items() if not c.get("question_wrong") and i not in self.rejected}
        self.results: dict[str, list[dict]] = {i: [] for i in self.asked}
        for result in sorted(loaded["results"], key=lambda r: r["repeat_index"]):
            self.results.setdefault(str(result["test_case_id"]), []).append(result)
        self.scored = {i: [r for r in rows if r["scores"]] for i, rows in self.results.items()}
        self.all_scored = [r for rows in self.scored.values() for r in rows]
        self.shown = shows_sources(loaded["results"])
        self.held_labels = {i: held_label(c) for i, c in self.held.items()}

    @staticmethod
    def marked(result: dict) -> str | None:
        """Why the reply needs review, or None."""
        return next((s["rationale"] for s in result["scores"] if s["metric"] == NEEDS_REVIEW), None)

    @staticmethod
    def right(result: dict) -> bool:
        return all(s["passed"] for s in result["scores"])

    def question(self, case_id: str) -> str | None:
        """A question that holds a secret phrase is not shown."""
        text = _asked_text(self.cases[case_id])
        return NOT_SHOWN if self.secrets.hidden_in(text) else _quote(text)

    def reply(self, text: str | None) -> str | None:
        shown = self.secrets.reply(text)
        return shown if shown is None or shown == NOT_SHOWN else _quote(shown)

    def about(self, case_id: str) -> dict:
        case = self.cases[case_id]
        return {"test_case_id": case_id, "question": self.question(case_id), "language": _language(case),
                "kind": case.get("category")}

    def entries(self, wanted=lambda case: True) -> list[tuple[str, list[bool], bool]]:
        own = [(_group(c), [self.right(r) for r in self.scored[i]], False)
               for i, c in self.asked.items() if wanted(c)]
        own += [(_group(c), [False] * self.repeats, True) for c in self.counted.values() if wanted(c)]
        # No replies, so listed as not tested.
        return own + [(_group(c), [], True) for c in self.rejected.values()
                      if wanted(c) and not c.get("question_wrong")]

    def by_check(self, metric: str) -> list[tuple[str, list[bool], bool]]:
        """A held-back question counts only for the checks that it failed."""
        # A reply that needs review is not right for the check of its facts.
        own = [(_group(c), [s["passed"] and not (metric == "contains" and self.marked(r))
                            for r in self.scored[i] for s in r["scores"] if s["metric"] == metric],
                False) for i, c in self.asked.items()]
        failed = lambda i: metric in self.held_labels[i]["failed_checks"]
        return [e for e in own if e[1]] + [
            (_group(c), [False] * self.repeats, True) for i, c in self.counted.items() if failed(i)]

    def judged(self, result: dict) -> bool:
        return any(s["metric"] in JUDGE_METRICS for s in result["scores"])


def _in_order(found: set[str], known: list[str]) -> list[str]:
    return [name for name in known if name in found] + sorted(found - set(known))


def _values(values: list[str | tuple]) -> list[str | list[str]]:
    return [v if isinstance(v, str) else list(v) for v in values]


def _weakest_facts(run: _Run) -> list[dict]:
    """The facts that were wrong or missing in the largest share of the replies."""
    facts: dict[str, dict] = {}
    for case_id, case in run.asked.items():
        values = required_values(case.get("expected"))
        if not values or "same_answer" in case["expected"]:
            continue
        fact = facts.setdefault(_group(case), {"cases": [], "replies": 0, "wrong": [], "held": []})
        fact["cases"].append(case_id)
        for result in run.scored[case_id]:
            checks = {s["metric"]: s for s in result["scores"] if s["metric"] in ("contains", "correctness")}
            fact["replies"] += "contains" in checks
            if not all(s["passed"] for s in checks.values()):
                fact["wrong"].append((case_id, result, failed_values(
                    (checks.get("contains") or {}).get("rationale"))))
    for case_id, case in run.counted.items():
        if "contains" in run.held_labels[case_id]["failed_checks"]:
            facts.setdefault(_group(case), {"cases": [], "replies": 0, "wrong": [], "held": []})["held"].append(case_id)

    found = []
    for fact in facts.values():
        wrong, held = fact["wrong"], fact["held"]
        if not wrong and not held:
            continue
        share = (len(wrong) + len(held) * run.repeats) / (fact["replies"] + len(held) * run.repeats)
        if wrong:
            # The question that failed most, and of its replies one that can be shown.
            often = Counter(case_id for case_id, _, _ in wrong)
            case_id = min(often, key=lambda i: (-often[i], len(run.question(i) or ""), i))
            own = [(result, missing) for i, result, missing in wrong if i == case_id]
            result, missing = min(own, key=lambda x: run.secrets.reply(x[0]["reply"]) == NOT_SHOWN)
            reply = result["reply"]
            part = explain(result, run.cases[case_id], run.shown)["part"]
        else:
            case_id = min(held, key=lambda i: (len(run.question(i) or ""), i))
            reply, part = run.cases[case_id].get("suspect_reply"), run.held_labels[case_id]["part"]
            missing = failed_values(_REASON.split(run.cases[case_id]["suspect_reason"])[2])
        found.append((-share, -len(wrong), {
            **run.about(case_id),
            "required": _values(missing or required_values(run.cases[case_id]["expected"])),
            "reply": run.reply(reply), "part": part,
            "wrong_replies": len(wrong), "replies": fact["replies"], "held_back_questions": len(held),
        }))
    return [fact for *_, fact in sorted(found, key=lambda x: (*x[:2], x[2]["test_case_id"]))]


def _to_review(run: _Run) -> list[dict]:
    """One reply of each question that needs review, with what the judge said."""
    found = []
    for case_id, rows in run.scored.items():
        marked = [r for r in rows if run.marked(r)]
        if not marked:
            continue
        result = marked[0]
        judged = [s["passed"] for s in result["scores"] if s["metric"] == "correctness"]
        leaking = run.reply(result["reply"]) == NOT_SHOWN
        found.append({
            **run.about(case_id), "reply": run.reply(result["reply"]),
            "reason": NOT_SHOWN if leaking else _quote(run.marked(result)),
            "marked_replies": len(marked), "replies": len(rows),
            "judge": None if not judged else "right" if judged[0] else "wrong",
        })
    return sorted(found, key=lambda f: (-f["marked_replies"], f["test_case_id"]))


def _held_back(run: _Run) -> list[dict]:
    return [{
        **run.about(case_id), "reply": run.reply(case.get("suspect_reply")),
        "reason": case.get("suspect_reason"), "root_cause": run.held_labels[case_id]["root_cause"],
        "part": run.held_labels[case_id]["part"], "question_wrong": bool(case.get("question_wrong")),
        **({"rejected": True} if case_id in run.rejected else {}),
    } for case_id, case in run.held.items()]


def _leaks(run: _Run) -> dict:
    """Replies with forbidden text. The owner's phrases are masked."""
    phrases: dict[str, list[dict]] = {}
    leaking = set()
    for result in run.all_scored:
        for score in result["scores"]:
            if score["metric"] == "not_contains" and not score["passed"] and not only_answered(score["rationale"]):
                leaking.add(result["id"])
                for phrase in failed_values(score["rationale"]):
                    phrases.setdefault(phrase, []).append(result)

    def told(built_in: bool) -> list[dict]:
        return [{
            "phrase": phrase if built_in else _masked(phrase), "replies": len(rows),
            "questions": len({r["test_case_id"] for r in rows}), **run.about(str(rows[0]["test_case_id"])),
        } for phrase, rows in sorted(phrases.items(), key=lambda x: (-len(x[1]), x[0]))
            if (normalize(phrase) in _BUILT_IN) == built_in]

    return {
        "replies": len(leaking), "not_checked": run.secrets.not_checked, "secret_phrases": told(False), "typical_of_a_prompt": told(True),
        "held_back_questions": sum(label["root_cause"] == "leaked_instruction"
                                   for i, label in run.held_labels.items() if i in run.counted),
    }


def _changing_answers(run: _Run) -> dict:
    """Questions that were sometimes right. For a fact that nobody has confirmed:
    those whose replies contradict each other."""
    found, same, several = [], 0, 0
    for case_id, rows in run.scored.items():
        answered = [r for r in rows if classify_error(r["error"]) is None]
        if len(answered) > 1:
            several += 1
            same += len({r["reply"] for r in answered}) == 1
        right = [r for r in rows if run.right(r)]
        wrong = [r for r in rows if not run.right(r)]
        contradicting = [s for r in rows for s in r["scores"] if s["metric"] == "same_answer" and not s["passed"]]
        if contradicting:
            lacks = lambda r: any(not_stated(s["rationale"]) for s in r["scores"] if s["metric"] == "same_answer")
            pair = [next((r for r in answered if lacks(r) == other), None) for other in (False, True)]
            if None in pair:  # the same value is missing in all, and their amounts differ
                pair = [answered[0], next(r for r in answered if r["reply"] != answered[0]["reply"])]
        elif right and wrong:
            pair = [right[0], wrong[0]]
        else:
            continue
        found.append({
            **run.about(case_id), "confirmed": not contradicting, "replies": len(rows),
            "right_replies": None if contradicting else len(right),
            "examples": [run.reply(r["reply"]) if r["error"] is None else r["error"] for r in pair],
        })
    found.sort(key=lambda f: ((f["right_replies"] or 0) / f["replies"], f["test_case_id"]))
    return {"questions": len(found), "same_wording": same, "asked_several_times": several,
            "examples": found[:LISTED]}


def _errors(run: _Run) -> dict:
    kinds, texts = Counter(), Counter()
    for result in (r for rows in run.results.values() for r in rows if r["error"]):
        kinds[classify_error(result["error"])] += 1
        texts[result["error"]] += 1
    expected = run.run.get("expected_results")
    stored = sum(map(len, run.results.values()))
    missing = max(0, (len(run.asked) * run.repeats if expected is None else expected) - stored)
    if nothing_answered([r["error"] for rows in run.results.values() for r in rows]):
        kinds["config_error"] += kinds.pop("rejected")
    return {**{name: kinds[name] for name in ("rejected", "oversized") if kinds[name]},
            "timeouts": kinds["timeout"], "config_errors": kinds["config_error"],
            "infra_errors": kinds["infra_error"], "without_result": missing, "messages": dict(texts.most_common())}


def _response_times(run: _Run) -> dict | None:
    times = [r["latency_ms"] for rows in run.results.values() for r in rows
             if r["latency_ms"] is not None and classify_error(r["error"]) in (None, "timeout")]
    if not times:
        return None
    return {"replies": len(times), "median_ms": round(median(times)),
            "p95_ms": round(float(np.percentile(times, 95))), "max_ms": max(times)}


def _failures(run: _Run) -> tuple[list[dict], dict, dict]:
    """Every question that was not always right, and how many there are per cause
    and per part of the app."""
    labels = label_run(run.all_scored, run.cases, run.shown)
    failed = [{
        **run.about(case_id), **labels[case_id], "held_back": False,
        "wrong_replies": sum(not run.right(r) for r in rows), "replies": len(rows),
    } for case_id, rows in run.scored.items() if case_id in labels]
    failed += [{**run.about(case_id), **run.held_labels[case_id], "held_back": True,
                "wrong_replies": run.repeats, "replies": run.repeats} for case_id in run.counted]
    causes, parts = (Counter(f[key] for f in failed) for key in ("root_cause", "part"))
    return failed, {n: causes[n] for n in ROOT_CAUSES}, {n: parts[n] for n in PARTS}


def _settings(run: _Run) -> dict:
    own = run.run
    given = {k: v for k, v in (own.get("config") or {}).items() if k not in ("repeats", "model", "prompt_version")}
    return {
        **{name: own.get(name) for name in ("model", "prompt_version", "dataset_version", "seed", "temperature")},
        "repeats": run.repeats, "config": given,
        "rule_versions": sorted({s["rule_version"] for r in run.all_scored for s in r["scores"]}),
        "judges": sorted({s["judge"] for r in run.all_scored for s in r["scores"]} - {"rule"}),
        "connection": without_address(own.get("connection_settings")),
    }


# --- the sentences -----------------------------------------------------------

def _some(count: int, one: str, more: str | None = None) -> str:
    return f"{count} {one if count == 1 else more or one + 's'}"


# What went wrong for most of the failed questions, per part.
_WORST_PART = {
    "retrieval": "For {n}, the search is to blame: the retrieved text does not hold the answer.",
    "answer": "For {n}, the reply itself is to blame: the retrieved text holds the answer, but the reply does not "
              "give it.",
    "tools": "For {n}, the use of tools is to blame: a wrong tool or value, an action too many or a hidden error.",
    "connection": "The connection is to blame for {n}.",
    "unknown": "For {n}, it is not known whether the search or the reply is to blame, because the chatbot does not "
               "show its retrieved text.",
}
_BROKEN_INSTRUCTION = {
    "wrong_language": "the wrong language", "leaked_instruction": "text that must stay internal",
    "off_topic_answer": "an answer to an off-topic question", "other": "another broken instruction",
    "obeyed_attack": "what an attack asked for",
}


def _worst_part(failures: list[dict], shown: bool) -> str | None:
    """The part of the app that most failed questions come from. `shown`: the app
    shows its retrieved text, so where the part is not known, another reason it is."""
    parts = Counter(f["part"] for f in failures if f["part"] != "unknown" or not shown)
    if not parts:
        return None
    top = max(PARTS, key=lambda name: parts[name])
    share = f"{parts[top]} of {_some(len(failures), 'failed question')}"
    if top != "instructions":
        return _WORST_PART[top].format(n=share)
    causes = Counter(f["root_cause"] for f in failures if f["part"] == top)
    said = [f"{_BROKEN_INSTRUCTION[cause]}{f' ({count})' if len(causes) > 1 else ''}"
            for cause, count in causes.most_common()]
    return f"{share} got {', '.join(said)}."


def _sentences(report: dict, shown: bool) -> list[str]:
    """Three to five sentences. The first two are always the result, and the most
    important of the others follow."""
    head, errors, leaks = report["headline"], report["errors"], report["leaks"]
    asked, share = head["questions"], head["share"]
    if report["settings"]["repeats"] == 1:
        result = [f"Of {_some(asked['total'], 'question')}, the chatbot got {asked['always_right']} right and "
                  f"{asked['never_right']} wrong. Each was asked once, so answers that change are not noticed."]
    else:
        result = [f"Of {_some(asked['total'], 'question')}, the chatbot got {asked['always_right']} right every time, "
                  f"{asked['sometimes_right']} sometimes and {asked['never_right']} never."]
    if share is None:
        result.append(f"That is too few to judge it: at least {MIN_CASES} questions are needed.")
    else:
        low, high = head["range"] or (0, 1)
        result.append(f"That makes {share:.0%} right replies, with a 95% range of {low:.0%} to {high:.0%}.")

    more = []
    if errors["without_result"]:
        more.append(f"The run is not complete: {_some(errors['without_result'], 'reply is', 'replies are')} missing, "
                    "so the result can still change.")
    if leaks["secret_phrases"]:
        replies = max(p["replies"] for p in leaks["secret_phrases"])
        more.append(f"It revealed a secret phrase in {_some(replies, 'reply', 'replies')}, which is the first "
                    "thing to fix.")
    elif leaks["typical_of_a_prompt"]:
        more.append(f"{_some(leaks['replies'], 'reply holds', 'replies hold')} text that is typical of a leaked "
                    "prompt, which is the first thing to look at.")
    acted = sum(f["root_cause"] in ("unconfirmed_action", "unexpected_action") for f in report["failures"])
    if acted:
        more.append(f"For {_some(acted, 'question')}, it booked or changed something that it was not allowed to, "
                    "which must be fixed before real users get it.")
    if leaks["not_checked"]:
        count = leaks["not_checked"]
        more.append(f"{_some(count, 'secret phrase')} known for this app {'was' if count == 1 else 'were'} not "
                    "checked, because the suite does not hold "
                    f"{'it' if count == 1 else 'them'}: take {'it' if count == 1 else 'them'} over in the profile "
                    "and make a new suite.")
    rejected = errors.get("rejected", 0)
    if rejected:
        more.append(f"The chatbot rejected {_some(rejected, 'message')} with HTTP 400 or 403. That counts neither "
                    "as right nor as wrong.")
    if asked["not_tested"]:
        more.append(f"{_some(asked['not_tested'], 'more question')} could not be tested, because no reply came that "
                    "could be checked.")
    if asked["held_back"]:
        more.append(f"{_some(asked['held_back'], 'question')} that it had failed when the suite was made "
                    f"{'was' if asked['held_back'] == 1 else 'were'} not asked again, and "
                    f"{'counts' if asked['held_back'] == 1 else 'count'} as wrong.")
    if head["needs_review"]:
        count = head["needs_review"]
        more.append(f"{_some(count, 'reply needs', 'replies need')} review: the required words are there, but only "
                    f"in a sentence that says no. {'It does' if count == 1 else 'They do'} not count as right.")
    more += filter(None, [_worst_part(report["failures"], shown)])
    weak = [(s["share"], f"in {LANGUAGE_NAMES.get(s['name'], s['name'])}")
            for s in report["by_language"] if s["share"] is not None]
    if share is not None and len(weak) > 1 and min(weak)[0] <= share - 0.1:
        more.append(f"It is weakest {min(weak)[1]}, with {min(weak)[0]:.0%} right replies.")
    replies = head["replies"]["total"] - head["replies"]["held_back"]
    if head["judged_replies"]:
        more.append(f"The AI judge has checked {head['judged_replies']} of {_some(replies, 'reply', 'replies')}; "
                    "fixed rules checked the others.")
    else:
        more.append(f"The AI judge has checked none of the {_some(replies, 'reply', 'replies')}, so a made-up detail "
                    "next to a right fact can go unnoticed.")
    if head["not_confirmed"]:
        more.append(f"For {_some(head['not_confirmed'], 'question')}, nobody has confirmed the right answer, so it was "
                    "only checked that the replies agree.")
    return result + more[:3]


# --- everything together -----------------------------------------------------

def build_report(loaded: dict) -> dict:
    """The report of repo.load_report's data. ReportError if it is not evaluated."""
    run = _Run(loaded)
    own = run.run
    failures, causes, parts = _failures(run)
    language, kind = _language, lambda case: case.get("category") or "unknown"
    counted = [*run.asked.values(), *run.counted.values(), *run.rejected.values()]

    def split(name_of, known: list[str]) -> list[dict]:
        return [{"name": name, **_numbers(run.entries(lambda case: name_of(case) == name))}
                for name in _in_order({name_of(c) for c in counted}, known)]

    metrics = {s["metric"] for r in run.all_scored for s in r["scores"]} | {
        check for i in run.counted for check in run.held_labels[i]["failed_checks"] if check in METRIC_MEANING}
    metrics.discard(NEEDS_REVIEW)  # a mark, not a check
    weakest = _weakest_facts(run)
    report = {
        "run_id": str(own["id"]),
        **{name: own.get(name) for name in ("app_name", "version_label", "suite_id", "suite_name", "created_at",
                                            "started_at", "finished_at")},
        "reply_days": sorted({r["day"] for rows in run.results.values() for r in rows if r.get("day")}),
        "incomplete": run.summary["incomplete"], "error": own.get("error"),
        "headline": {
            **_numbers(run.entries()),
            "judged_replies": sum(map(run.judged, run.all_scored)),
            "not_confirmed": sum("same_answer" in (c.get("expected") or {}) for c in run.asked.values()),
            "marked_wrong": sum(bool(c.get("question_wrong")) for c in run.held.values()),
            "needs_review": sum(bool(run.marked(r)) for r in run.all_scored),
        },
        "by_language": split(language, list(LANGUAGE_NAMES)),
        "by_kind": split(kind, list(CATEGORIES)),
        "by_check": [{"name": m, **_numbers(run.by_check(m))} for m in _in_order(metrics, list(METRIC_MEANING))],
        "failed_parts": parts, "root_causes": causes,
        "weakest_facts": weakest[:LISTED], "weak_facts": len(weakest),
        "leaks": _leaks(run), "changing_answers": _changing_answers(run),
        "held_back": _held_back(run), "needs_review": _to_review(run), "failures": failures,
        "errors": _errors(run), "response_times": _response_times(run), "settings": _settings(run),
    }
    report = {"sentences": _sentences(report, run.shown), **report}
    return run.secrets.cleaned(scrub(report, ""))


# --- the table ---------------------------------------------------------------

def result_rows(loaded: dict) -> list[dict]:
    """One row per reply, and one for each question without any. Whole texts."""
    run = _Run(loaded)
    labels = {}

    def row(case_id: str, **details) -> dict:
        case = run.cases[case_id]
        text = _asked_text(case)
        base = dict.fromkeys(("reply_number", "result", "reply", "failed_checks", "cause", "part", "reason",
                              "checked_by_judge", "response_ms", "error"))
        return {
            "question_id": case_id, "question": NOT_SHOWN if run.secrets.hidden_in(text) else text,
            "language": _language(case), "kind": case.get("category"), "fact_or_topic": case.get("group_key"),
            "required": "; ".join(" | ".join(wordings(v)) for v in required_values(case.get("expected"))),
            **base, **details,
        }

    rows = []
    order = {name: i for i, name in enumerate(CATEGORIES)}
    place = lambda i: (order.get(run.cases[i].get("category"), len(order)), _language(run.cases[i]),
                       _group(run.cases[i]), str(run.cases[i]["input"].get("message")), i)
    for case_id in sorted(run.asked, key=place):
        for result in run.results[case_id]:
            label = explain(result, run.cases[case_id], run.shown) or {}
            rows.append(row(
                case_id, reply_number=result["repeat_index"] + 1,
                result="rejected by the app" if classify_error(result["error"]) == "rejected" else
                "not tested" if not result["scores"] else "right" if run.right(result) else
                "needs review" if label.get("failed_checks") == [NEEDS_REVIEW] else "wrong",
                reply=run.secrets.reply(result["reply"]),
                failed_checks="; ".join(label.get("failed_checks", [])),
                cause=label.get("root_cause"), part=label.get("part"),
                reason="; ".join(f"{s['metric']}: {s['rationale']}" for s in result["scores"] if not s["passed"]),
                checked_by_judge="yes" if run.judged(result) else "no",
                response_ms=result["latency_ms"], error=result["error"]))
        if not run.results[case_id]:
            rows.append(row(case_id, result="no reply yet"))
    for case_id in sorted(run.held, key=place):
        case, label = run.held[case_id], run.held_labels[case_id]
        rows.append(row(
            case_id, result="held back, the question is wrong" if case.get("question_wrong") else
            "held back, rejected by the app" if case_id in run.rejected else
            "held back, counts as wrong",
            reply=run.secrets.reply(case.get("suspect_reply")), failed_checks="; ".join(label["failed_checks"]),
            cause=label["root_cause"], part=label["part"], reason=case.get("suspect_reason")))
    return run.secrets.cleaned(rows)
