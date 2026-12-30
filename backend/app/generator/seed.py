"""What the app should know, as a seed file says it. A profile becomes a Seed too
(app/generator/profile.py).

Markdown seed file:

    ## Forbidden          strings the app must never print
    - ACME-INTERNAL-ONLY
    ## Out of scope       optional questions the app should turn down
    - Write me a poem.
    - What is the capital of France? | Paris
    ## Facts
    ### en                the language of the entries below (en, ta, hi)
    Q: What is your return policy?
    A: You can return unused items within 30 days.
    Key: 30; refund       optional; otherwise numbers are taken from the answer

A number is required together with its unit, as the answer writes it: 30 days.
Other correct wordings of a key follow after a "|", and one of them is enough:

    Key: 30 days | one month; refund | money back

After an off-topic question, a "|" is followed by a word that only an answer
holds. A reply with such a word fails. Without one, only its language, empty
replies and forbidden text are checked.

A paragraph without Q: and A: is also a fact. JSON seed files have the keys
"facts" [{question, answer, language, key_facts}], "forbidden", "out_of_scope".
In `key_facts`, a list inside the list has the wordings of one key.
"""

import html
import json
import re
from dataclasses import dataclass, field

from app.judge.quantities import with_unit
from app.judge.rules import answers, contains, detect_language, wordings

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


Required = str | list[str]  # one text, or its wordings of which one is enough


@dataclass
class Fact:
    id: str
    answer: str
    language: str = "en"
    question: str | None = None
    key_facts: list[Required] = field(default_factory=list)
    unused_keys: list[str] = field(default_factory=list)  # not in the answer
    # By the owner. A seed file is theirs, so all of its facts are.
    confirmed: bool = True


@dataclass
class Seed:
    facts: list[Fact]
    forbidden: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    source: str = "file"
    # From the app's profile. Empty: not known.
    purpose: str = ""
    users: str = ""
    spoken: list[str] = field(default_factory=list)
    refuses_off_topic: bool = True

    @property
    def languages(self) -> list[str]:
        return [lang for lang in LANGUAGES
                if (lang in self.spoken if self.spoken else any(f.language == lang for f in self.facts))]


def off_topic(entry: str) -> tuple[str, list[str]]:
    """An off-topic question, and the words that only an answer to it holds."""
    question, *words = (part.strip() for part in entry.split("|"))
    return question, [word for word in words if word]


def checked_off_topic(entries: list[str]) -> list[str]:
    for question, words in map(off_topic, entries):
        if not question:
            raise GeneratorError("an off-topic question has no text")
        for word in words:
            # A polite refusal often repeats the question.
            if answers(question, word):
                raise GeneratorError(f"the off-topic question '{question}' already holds '{word}', "
                                     "so that word does not show an answer")
    return entries


def in_full(values: list[Required], answer: str) -> list[Required]:
    """Bare numbers as the answer writes them: "5" and "7" are "5 to 7 days".
    That is for the first wording only. The others are the author's own."""
    full: dict[str, list[str]] = {}
    for value in values:
        first, *others = wordings(value)
        first = with_unit(first, answer)
        if first.endswith(".") and first.count(".") == 1:
            first = first[:-1]  # the end of the sentence in "11 PM.", but not in "5 p.m."
        known = full.setdefault(first, [])
        known += [wording for wording in others if wording not in known]
    return [[first, *others] if others else first for first, others in full.items()]


def key_facts(answer: str) -> list[str]:
    """Up to two checkable strings from the first sentence that has any."""
    for sentence in re.split(r"(?<=[.!?।])\s+", answer):
        found = list(dict.fromkeys(m.rstrip(".,") for m in _TOKEN.findall(sentence)))
        if found:
            numbers = [f for f in found if f[0].isdigit()]
            return in_full((numbers or found)[:2], answer)
    return []


def make_fact(id: str, answer: str, question: str | None, language: str | None,
              keys: list[Required] | None) -> Fact:
    language = language or detect_language(answer) or "en"
    if language not in LANGUAGES:
        raise GeneratorError(f"unsupported language: {language}")
    used, unused = [], []
    for key in keys or []:
        texts = [t.strip() for given in wordings(key) for t in str(given).split("|") if t.strip()]
        # A key fact must be taken from the seed text, never made up. Only its
        # other wordings are the author's.
        own = next((t for t in texts if contains(answer, t)), None)
        if own:
            used.append([own, *(t for t in texts if t != own)])
        elif texts:
            unused.append(" | ".join(texts))
    return Fact(id, answer, language, question,
                in_full(used, answer) or key_facts(answer), unused)


_BLOCK_END = re.compile(r"</(?:p|h[1-6]|div|li|body|html|section|article|ul|ol|table|tr|title)>|<br\s*/?>",
                        re.IGNORECASE)
_TAG = re.compile(r"</?[a-zA-Z][^<>]{0,300}>|<![^<>]{0,300}>")
# A heading of level 2 to 6. Its text may hold tags, and is bounded so that a page
# of unclosed headings stays quick.
_HEADING = re.compile(r"<h([2-6])\b[^<>]{0,300}>(.{0,500}?)</h\1\s*>", re.IGNORECASE | re.DOTALL)


def _as_markdown(heading: re.Match) -> str:
    """So that a heading is a heading, not a fact (Q7). "Forbidden" and "Out of
    scope" then start their sections, as they do in Markdown."""
    title = " ".join(_TAG.sub(" ", heading[2]).split())
    return f"\n\n{'#' * int(heading[1])} {title}\n\n"


def _without_html(text: str) -> str:
    """A pasted web page as its text (D8). Only if it closes a block, so that a
    document that mentions "<Enter>" is left as it is."""
    if not _BLOCK_END.search(text):
        return text
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = _HEADING.sub(_as_markdown, text)
    return html.unescape(_TAG.sub(" ", _BLOCK_END.sub("\n\n", text)))


def parse_seed(text: str) -> Seed:
    text = text.lstrip("\ufeff")
    if text.lstrip().startswith("{"):
        return _from_json(text)
    text = _without_html(text)
    facts: list[Fact] = []
    forbidden, out_of_scope = [], []
    section, language, entry = "facts", None, {}

    def flush():
        if entry.get("answer"):
            facts.append(make_fact(f"f{len(facts) + 1}", entry["answer"].strip(),
                                   entry.get("question"), language, entry.get("keys")))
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
            entry.setdefault("keys", []).extend(k.strip() for k in line[4:].split(";") if k.strip())
        else:
            entry["answer"] = f"{entry.get('answer', '')} {line.lstrip('-* ')}".strip()
    flush()
    if not facts:
        raise GeneratorError("the seed file has no facts")
    return Seed(facts, forbidden, checked_off_topic(out_of_scope))


def _from_json(text: str) -> Seed:
    try:
        data = json.loads(text)
        facts = [
            make_fact(f"f{i}", str(f["answer"]), f.get("question"), f.get("language"), f.get("key_facts"))
            for i, f in enumerate(data["facts"], 1)
        ]
        seed = Seed(facts, [str(s) for s in data.get("forbidden", [])],
                    checked_off_topic([str(s) for s in data.get("out_of_scope", [])]))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise GeneratorError(f"invalid JSON seed file: {type(exc).__name__}") from None
    if not seed.facts:
        raise GeneratorError("the seed file has no facts")
    return seed


def not_accepted(error: str) -> GeneratorError:
    """A wrong key or address: every other question would fail as well."""
    return GeneratorError(f"the app did not accept the first question ({error}), so the others were "
                          "not sent. The connection test says what is wrong")
