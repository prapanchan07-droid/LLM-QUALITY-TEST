"""When a chatbot is clearly dead, a run stops instead of sending it the rest (T73).

Clearly dead: DEAD_AFTER attempts in a row got no answer, on at least
DEAD_QUESTIONS different questions. A few scattered errors never stop a run:
any answer starts the count again.
"""

from app.core.root_cause import ATTACKS
from app.judge.rules import classify_error

DEAD_AFTER = 10
DEAD_QUESTIONS = 4


def alive(error: str | None) -> bool:
    """The chatbot answered. A reply that is too large is one too."""
    return error is None or classify_error(error) == "oversized"


class Streak:
    """The attempts without an answer since the last one with an answer."""

    def __init__(self, answered: bool = False):
        self.answered = answered
        self.failed: list[tuple[str, int, str]] = []  # (case id, repeat index, error)

    def clear(self) -> None:
        self.failed, self.answered = [], True

    def add(self, case: dict, repeat_index: int, error: str | None) -> None:
        if alive(error):
            self.clear()
            return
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

    def why(self) -> str:
        """In plain words, for the person who started the run."""
        error = self.failed[-1][2]
        if error.startswith("timeout"):
            said = "The chatbot did not answer in time"
        elif error.startswith(("connection error", "request failed")):
            said = "The chatbot could not be reached"
        elif error == "HTTP 401":
            said = "The chatbot did not accept the key"
        elif error == "HTTP 404":
            said = "Nothing was found at the chatbot's address"
        elif error == "HTTP 429":
            said = ("The chatbot says that it gets too many requests (set requests_per_minute in the "
                    "connection settings, or continue later)")
        elif classify_error(error) == "rejected":
            said = "The chatbot refused every message: check the key and the form of the request"
        elif error.startswith("HTTP 5"):
            said = "The chatbot answers with a server error"
        elif error.startswith("reply field missing"):
            said = "The chatbot's answers have no text where the connection settings say"
        else:
            said = "The chatbot gave no answer"
        questions = len({case for case, _, _ in self.failed})
        return (f"stopped early: the last {len(self.failed)} attempts in a row, on {questions} different "
                f"questions, got no answer. {said} (last error: {error}). Nothing more was sent. Check that "
                "the chatbot is running and set up correctly")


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
