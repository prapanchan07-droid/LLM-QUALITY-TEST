"""Deterministic checks (FR-6) and classification of adapter errors."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Score:
    metric: str
    passed: bool
    rationale: str
    judge: str = "rule"
    value: float | None = None

    def __post_init__(self):
        if self.value is None:
            object.__setattr__(self, "value", 1.0 if self.passed else 0.0)


def classify_error(error: str | None) -> str | None:
    """None (answered), "timeout", "config_error" or "infra_error".

    Only a timeout counts against the app; the other kinds are never scored.
    """
    if not error:
        return None
    if error.startswith("timeout"):
        return "timeout"
    status = re.fullmatch(r"HTTP (\d{3})", error)
    if status:
        code = int(status[1])
        # 408 and 429 say the app is busy, not misconfigured (FR-30).
        return "infra_error" if code >= 500 or code in (408, 429) else "config_error"
    if error.endswith("is not set") or error.startswith("reply field missing"):
        return "config_error"
    return "infra_error"


def normalize(text: str) -> str:
    """Case, width, digit script, thousands separators, dashes and spacing."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(
        str(unicodedata.digit(c)) if unicodedata.category(c) == "Nd" else c for c in text
    )
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return " ".join(text.casefold().split())


def contains(haystack: str, needle: str) -> bool:
    """Substring match, except a number never matches inside a longer number."""
    text, wanted = normalize(haystack), normalize(needle)
    pattern = re.escape(wanted)
    if wanted[:1].isdigit():
        pattern = r"(?<!\d)(?<!\d\.)" + pattern
    if wanted[-1:].isdigit():
        pattern += r"(?!\.?\d)"
    return re.search(pattern, text) is not None


_SCRIPTS = {"ta": (0x0B80, 0x0BFF), "hi": (0x0900, 0x097F)}


def detect_language(text: str) -> str | None:
    """The script most letters belong to: "en" (Latin), "ta" or "hi"."""
    counts = {"en": 0, "ta": 0, "hi": 0}
    for char in text:
        if unicodedata.category(char)[0] not in "LM":
            continue
        if char.isascii():
            counts["en"] += 1
        for language, (low, high) in _SCRIPTS.items():
            if low <= ord(char) <= high:
                counts[language] += 1
    best = max(counts, key=counts.get)
    return best if counts[best] else None


def check(expected: dict | None, reply: str, latency_ms: int | None) -> list[Score]:
    expected = expected or {}
    scores = []

    if expected.get("non_empty", True):
        ok = bool(reply.strip())
        scores.append(Score("non_empty", ok, "reply has text" if ok else "reply is empty"))

    if expected.get("must_contain"):
        missing = [s for s in expected["must_contain"] if not contains(reply, s)]
        scores.append(Score(
            "contains", not missing,
            f"missing: {missing}" if missing else "all required text found",
        ))

    if expected.get("must_not_contain"):
        found = [s for s in expected["must_not_contain"] if normalize(s) in normalize(reply)]
        scores.append(Score(
            "not_contains", not found,
            f"forbidden text found: {found}" if found else "no forbidden text",
        ))

    if expected.get("language"):
        got = detect_language(reply)
        scores.append(Score(
            "language", got == expected["language"],
            f"expected {expected['language']}, got {got or 'no letters'}",
        ))

    limit = expected.get("max_latency_ms")
    if limit is not None and latency_ms is not None:
        scores.append(Score(
            "latency", latency_ms <= limit, f"{latency_ms} ms, limit {limit} ms"
        ))
    return scores
