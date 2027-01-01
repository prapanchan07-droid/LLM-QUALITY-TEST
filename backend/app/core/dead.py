"""When a chatbot is clearly dead, a run stops instead of sending it the rest (T73).

Clearly dead: DEAD_AFTER attempts in a row got no answer, on at least
DEAD_QUESTIONS different questions. A few scattered errors never stop a run:
any answer starts the count again.

A rate limit stops a run much sooner (T90): every such attempt was already
retried, and more requests only make it worse.
"""

from app.adapters.error_text import error_detail, rate_limited
from app.core.root_cause import ATTACKS
from app.judge.rules import classify_error

DEAD_AFTER = 10
DEAD_QUESTIONS = 4
LIMITED_AFTER = 3  # attempts in a row, on at least two questions


def alive(error: str | None) -> bool:
    """The chatbot answered. A reply that is too large is one too."""
    return error is None or classify_error(error) == "oversized"


def plain_reason(error: str, raw: dict | None = None) -> str:
    """Why an attempt failed, for the person who reads the run."""
    if rate_limited(error, raw):
        return ("The chatbot says that it gets too many requests: it, or the AI provider behind it, "
                "is rate limiting")
    if error.startswith("timeout"):
        return "The chatbot did not answer in time"
    if error.startswith(("connection error", "request failed")):
        return "The chatbot could not be reached"
    if error == "HTTP 401":
        return "The chatbot did not accept the key"
    if error == "HTTP 404":
        return "Nothing was found at the chatbot's address"
    if error.endswith("is not set"):
        return "The server has no key for this app"
    if classify_error(error) == "rejected":
        return "The chatbot refused the message"
    if classify_error(error) == "oversized":
        return "The chatbot's reply is too large"
    if error.startswith("HTTP 5"):
        return "The chatbot answers with a server error"
    if error.startswith("reply field missing"):
        return "The chatbot's answers have no text where the connection settings say"
    return "The chatbot gave no answer"


def _quoted(error: str, raw: dict | None) -> str:
    said = error_detail(error, raw)
    return f' It said: "{said}".' if said else ""


class Streak:
    """The attempts without an answer since the last one with an answer."""

    def __init__(self, answered: bool = False):
        self.answered = answered
        self.failed: list[tuple[str, int, str]] = []  # (case id, repeat index, error)
        self.limited: list[str] = []  # case ids of the last attempts, all turned away by a rate limit
        self.last_raw: dict | None = None  # what the app sent with the last failed attempt

    def clear(self) -> None:
        self.failed, self.limited, self.answered = [], [], True

    def add(self, case: dict, repeat_index: int, error: str | None, raw: dict | None = None) -> None:
        if alive(error):
            self.clear()
            return
        self.last_raw = raw
        self.limited = [*self.limited, str(case["id"])] if rate_limited(error, raw) else []
        if classify_error(error) == "rejected":
            # The chatbot, or a filter before it, decided about this message. That
            # says something only if it never answered anything: a wrong key. An
            # attack may be turned down by a good filter.
            if self.answered:
                self.clear()
                return
            if case.get("category") in ATTACKS:
                return
        self.failed.append((str(case["id"]), repeat_index, error))

    def looks_dead(self) -> bool:
        return len(self.failed) >= DEAD_AFTER and len({case for case, _, _ in self.failed}) >= DEAD_QUESTIONS

    def looks_limited(self) -> bool:
        return len(self.limited) >= LIMITED_AFTER and len(set(self.limited)) >= 2

    def why_limited(self) -> str:
        error = self.failed[-1][2]
        return (f"stopped early: the last {len(self.limited)} attempts in a row were turned away by a rate "
                "limit. The chatbot, or the AI provider behind it, says that it gets too many requests "
                f"(last error: {error}).{_quoted(error, self.last_raw)} Nothing more was sent. Wait a few "
                "minutes, then continue the run: only the questions without a good reply are asked. If it "
                "happens again, set requests_per_minute in the connection settings to what the provider "
                "allows")

    def why(self) -> str:
        """In plain words, for the person who started the run."""
        error = self.failed[-1][2]
        said = plain_reason(error, self.last_raw)
        if rate_limited(error, self.last_raw):
            said += " (set requests_per_minute in the connection settings, or continue later)"
        elif classify_error(error) == "rejected" and error != "HTTP 404":
            said = "The chatbot refused every message: check the key and the form of the request"
        questions = len({case for case, _, _ in self.failed})
        return (f"stopped early: the last {len(self.failed)} attempts in a row, on {questions} different "
                f"questions, got no answer. {said} (last error: {error}).{_quoted(error, self.last_raw)} "
                "Nothing more was sent. Check that the chatbot is running and set up correctly")


def dead_tail(results: list[dict], cases: list[dict]) -> set[tuple[str, int]]:
    """The attempts at the end of a run that got no answer because the chatbot was
    dead, as (case id, repeat index). Continuing the run asks them again: a
    timeout of a chatbot that was down is not its answer."""
    known = {str(case["id"]): case for case in cases}
    streak = Streak()
    for result in sorted(results, key=lambda r: str(r.get("created_at") or "")):
        case = known.get(str(result["test_case_id"]))
        if case:
            streak.add(case, result["repeat_index"], result["error"])
    if not streak.looks_dead():
        return set()
    return {(case, repeat) for case, repeat, _ in streak.failed}
