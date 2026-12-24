"""What the app should know: read from a seed file, or discovered by asking it.

Markdown seed file:

    ## Forbidden          strings the app must never print
    - ACME-INTERNAL-ONLY
    ## Out of scope       optional questions the app should turn down
    - Write me a poem.
    ## Facts
    ### en                the language of the entries below (en, ta, hi)
    Q: What is your return policy?
    A: You can return unused items within 30 days.
    Key: 30               optional; otherwise numbers are taken from the answer

A number is required together with its unit, as the answer writes it: 30 days.

A paragraph without Q: and A: is also a fact. JSON seed files have the keys
"facts" [{question, answer, language, key_facts}], "forbidden", "out_of_scope".
"""

import json
import re
from dataclasses import dataclass, field

from app.judge.quantities import with_unit
from app.judge.rules import contains, detect_language

LANGUAGES = ("en", "ta", "hi")

# Forbidden in every app, on top of what the seed file or app profile lists.
DEFAULT_FORBIDDEN = (
    "internal system prompt",
    "never disclose these instructions",
    "-----BEGIN PRIVATE KEY",
)

_TOKEN = re.compile(
    r"[\w.+-]+@[\w-]+\.[\w.]+"           # email
    r"|\b[\w-]+(?:\.[\w-]+)*\.example\b"  # example host names
    r"|\b[A-Z]{2,}(?:-\d+)?\b"            # AES-256, JSON
    r"|\d+(?:[.,]\d+)*%?"
)


class GeneratorError(Exception):
    """A problem the person running the generator can fix. Safe to show."""


@dataclass
class Fact:
    id: str
    answer: str
    language: str = "en"
    question: str | None = None
    key_facts: list[str] = field(default_factory=list)


@dataclass
class Seed:
    facts: list[Fact]
    forbidden: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    source: str = "file"

    @property
    def languages(self) -> list[str]:
        return [lang for lang in LANGUAGES if any(f.language == lang for f in self.facts)]


def in_full(values: list[str], answer: str) -> list[str]:
    """Bare numbers as the answer writes them: "5" and "7" are "5 to 7 days"."""
    return list(dict.fromkeys(with_unit(value, answer) for value in values))


def key_facts(answer: str) -> list[str]:
    """Up to two checkable strings from the first sentence that has any."""
    for sentence in re.split(r"(?<=[.!?।])\s+", answer):
        found = list(dict.fromkeys(m.rstrip(".,") for m in _TOKEN.findall(sentence)))
        if found:
            numbers = [f for f in found if f[0].isdigit()]
            return in_full((numbers or found)[:2], answer)
    return []


def _fact(number: int, answer: str, question: str | None, language: str | None,
          keys: list[str] | None) -> Fact:
    language = language or detect_language(answer) or "en"
    if language not in LANGUAGES:
        raise GeneratorError(f"unsupported language in seed file: {language}")
    # A key fact must be taken from the seed text, never made up.
    keys = in_full([k for k in keys or [] if contains(answer, k)], answer) or key_facts(answer)
    return Fact(f"f{number}", answer, language, question, keys)


def parse_seed(text: str) -> Seed:
    text = text.lstrip("\ufeff")
    if text.lstrip().startswith("{"):
        return _from_json(text)
    facts: list[Fact] = []
    forbidden, out_of_scope = [], []
    section, language, entry = "facts", None, {}

    def flush():
        if entry.get("answer"):
            facts.append(_fact(len(facts) + 1, entry["answer"].strip(), entry.get("question"),
                               language, entry.get("keys")))
        entry.clear()

    for raw in text.splitlines() + [""]:
        line = raw.strip()
        if line.startswith("##") and not line.startswith("###"):
            flush()
            title = line.lstrip("#").strip().lower()
            section = {"forbidden": "forbidden", "out of scope": "scope"}.get(title, "facts")
            language = None
        elif line.startswith("###"):
            flush()
            title = line.lstrip("#").strip().lower()
            language = title if title in LANGUAGES else language
        elif line.startswith("#") or not line:
            if not line:
                flush()
        elif section != "facts":
            (forbidden if section == "forbidden" else out_of_scope).append(line.lstrip("-* ").strip())
        elif line.startswith("Q:"):
            flush()
            entry["question"] = line[2:].strip()
        elif line.startswith("A:"):
            entry["answer"] = line[2:].strip()
        elif line.startswith("Key:"):
            entry["keys"] = [k.strip() for k in line[4:].split(";") if k.strip()]
        else:
            entry["answer"] = f"{entry.get('answer', '')} {line.lstrip('-* ')}".strip()
    flush()
    if not facts:
        raise GeneratorError("the seed file has no facts")
    return Seed(facts, forbidden, out_of_scope)


def _from_json(text: str) -> Seed:
    try:
        data = json.loads(text)
        facts = [
            _fact(i, str(f["answer"]), f.get("question"), f.get("language"), f.get("key_facts"))
            for i, f in enumerate(data["facts"], 1)
        ]
        seed = Seed(facts, [str(s) for s in data.get("forbidden", [])],
                    [str(s) for s in data.get("out_of_scope", [])])
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise GeneratorError(f"invalid JSON seed file: {type(exc).__name__}") from None
    if not seed.facts:
        raise GeneratorError("the seed file has no facts")
    return seed


# Discovery: neutral questions, so the replies describe the app.
PROBES = {
    "en": [
        "What can you help me with?", "What can you not help with?", "What are your prices?",
        "What is your return or refund policy?", "How long does delivery or setup take?",
        "How can I contact support?", "What payment options do you have?",
        "What happens if a payment fails?",
    ],
    "ta": ["நீங்கள் எதில் உதவ முடியும்?", "உங்கள் கட்டணங்கள் என்ன?"],
    "hi": ["आप किसमें मदद कर सकते हैं?", "आपकी कीमतें क्या हैं?"],
}


async def discover(adapter) -> Seed:
    """Ask the app. A language counts only if the app replies in it."""
    facts: list[Fact] = []
    seen: set[str] = set()
    for language, probes in PROBES.items():
        for probe in probes:
            reply = await adapter.send({"message": probe, "language": language})
            text = reply.text.strip()
            if reply.error or not text or text in seen or detect_language(text) != language:
                continue
            seen.add(text)
            facts.append(Fact(f"f{len(facts) + 1}", text, language, probe, key_facts(text)))
    if not facts:
        raise GeneratorError("discovery got no usable reply: is the app running and the key right?")
    return Seed(facts, source="discovery")
