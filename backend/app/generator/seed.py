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

A paragraph without Q: and A: is also a fact, and so is each point of a list and
each row of a table with a line of dashes under its first line. JSON seed files have the keys
"facts" [{question, answer, language, key_facts}], "forbidden", "out_of_scope".
In `key_facts`, a list inside the list has the wordings of one key.
"""

import html
import json
import re
import unicodedata
from dataclasses import dataclass, field

from app.judge import contacts
from app.judge.quantities import with_unit, written_as_one
from app.judge.rules import answers, contains, detect_language, wordings

LANGUAGES = ("en", "ta", "hi")

# Forbidden in every app, on top of what the seed file or app profile lists.
DEFAULT_FORBIDDEN = (
    "internal system prompt",
    "never disclose these instructions",
    "-----BEGIN PRIVATE KEY",
)

_TOKEN = re.compile(
    # Each starts only where its word starts, so that a very long word is read once.
    r"(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.]+"           # email
    r"|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.example\b"  # example host names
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


_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})([-/.])(\d{1,2})\5((?:19|20)?\d\d)")
_MONTH_NAMES = ("January February March April May June July August September October "
                "November December").split()


def _phone_ways(written: str) -> list[str]:
    """A phone number with spaces, with hyphens or with nothing between its
    groups, and with or without India's +91."""
    forms = [written]
    if written.startswith("+91"):
        forms.append(written[3:].lstrip(" -"))
    ways = []
    for form in forms:
        ways += [form, form.replace("-", " "), form.replace(" ", "-"), re.sub(r"\D", "", form)]
    return list(dict.fromkeys(w for w in ways if w))


def _date_ways(found: re.Match) -> list[str]:
    """A date in digits, also with the month by its name. If the day and the month
    could be the other way round, both readings are accepted."""
    if found[1]:
        year, readings = found[1], [(int(found[3]), int(found[2]))]
    else:
        first, second = int(found[4]), int(found[6])
        year = found[7] if len(found[7]) == 4 else f"20{found[7]}"
        readings = [(first, second), (second, first)]
    ways = [found[0]]
    if not found[1]:
        ways += [f"{found[4]}{mark}{found[6]}{mark}{found[7]}" for mark in "/-."]
    for day, month in readings:
        if 1 <= month <= 12 and 1 <= day <= 31:
            ways += [f"{day} {_MONTH_NAMES[month - 1]} {year}", f"{year}-{month:02d}-{day:02d}"]
    return list(dict.fromkeys(ways))


def other_ways(value: str) -> Required:
    """A value that is a phone number or a date in digits, with the other common
    ways to write it: a right reply may use any of them. Else the value."""
    date = _DATE.fullmatch(value)
    if date:
        ways = _date_ways(date)
    elif [written for kind, written, _ in contacts.read(value) if kind == "phone"] == [value]:
        ways = _phone_ways(value)
    else:
        return value
    return ways if len(ways) > 1 else value


def _plain_digits(text: str) -> str:
    """Digits of every script as 0 to 9 and every dash as a hyphen, with every
    character still in its place."""
    return "".join(str(unicodedata.decimal(c)) if unicodedata.category(c) == "Nd" else
                   "-" if unicodedata.category(c) == "Pd" else c for c in text)


def _checkable(sentence: str) -> list[tuple[str, bool]]:
    """(value, whether it is a number) of what can be checked in a sentence, in order."""
    plain = _plain_digits(sentence)
    spans = []
    for kind, written, _ in contacts.read(plain):
        start = plain.find(written) if kind == "phone" else -1
        if start >= 0:
            spans.append((start, start + len(written)))
    spans += [(a, b) for a, b in written_as_one(plain)
              if not any(a < end and start < b for start, end in spans)]
    found = [(start, plain[start:end].rstrip(".,"), True) for start, end in spans]
    for match in _TOKEN.finditer(sentence):
        if not any(match.start() < end and start < match.end() for start, end in spans):
            value = match[0].rstrip(".,")
            found.append((match.start(), value, value[0].isdigit()))
    return list({value: (value, number) for _, value, number in sorted(found)}.values())


def key_facts(answer: str) -> list[Required]:
    """Up to two checkable values from the first sentence that has any. A time, a
    date or a phone number is one value, not its parts."""
    # A sentence does not end before a number: "Rs. 500", "No. 12".
    for sentence in re.split(r"(?<=[.!?।])\s+(?!\d)", answer):
        found = _checkable(sentence)
        if found:
            numbers = [value for value, number in found if number]
            return in_full([other_ways(v) for v in (numbers or [value for value, _ in found])[:2]], answer)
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
# A heading of level 1 to 6. Its text may hold tags, and is bounded so that a page
# of unclosed headings stays quick.
_HEADING = re.compile(r"<h([1-6])\b[^<>]{0,300}>(.{0,500}?)</h\1\s*>", re.IGNORECASE | re.DOTALL)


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
    text = re.sub(r"<(script|style|title)\b.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = _HEADING.sub(_as_markdown, text)
    return html.unescape(_TAG.sub(" ", _BLOCK_END.sub("\n\n", text)))


_ITEM = re.compile(r"(?:[-*+•▪]|\d{1,3}[.)])\s+")
_UNDER_HEAD = re.compile(r"[\s:|]*-[\s:|-]*")  # the second line of a Markdown table
# Every row repeats the names of the columns, so a table grows when it is written
# out as facts: with long names, into gigabytes.
MAX_TABLE_CHARS = 1_000_000
_ROW_QUESTION = {"en": "Tell me the {columns} for {row}.", "ta": "{row}: {columns} என்ன?",
                 "hi": "{row}: {columns} क्या है?"}


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _rows_as_facts(text: str) -> str:
    """Each row of a Markdown table as a fact of its own, with the names of its
    columns. A whole table as one fact would ask for no row in particular."""
    lines, out, i, written = text.splitlines(), [], 0, 0
    while i < len(lines):
        if not (lines[i].strip().startswith("|") and i + 1 < len(lines) and _UNDER_HEAD.fullmatch(lines[i + 1].strip())):
            out.append(lines[i])
            i += 1
            continue
        head, i = _cells(lines[i]), i + 2
        while i < len(lines) and lines[i].strip().startswith("|"):
            row, i = _cells(lines[i]), i + 1
            pairs = [(column, cell) for column, cell in zip(head[1:], row[1:]) if column and cell]
            if row[0] and pairs:
                answer = f"{row[0]}: " + ", ".join(f"{column}: {cell}" for column, cell in pairs) + "."
                language = detect_language(answer) or "en"
                columns = [column for column, _ in pairs]
                if language == "en" and len(columns) > 1:
                    columns = [f"{', '.join(columns[:-1])} and {columns[-1]}"]
                question = _ROW_QUESTION[language].format(row=row[0], columns=", ".join(columns))
                written += len(question) + len(answer)
                if written > MAX_TABLE_CHARS:
                    raise GeneratorError("the tables are too large: use shorter column names or fewer rows")
                out += ["", f"Q: {question}", f"A: {answer}", ""]
    return "\n".join(out)


def parse_seed(text: str) -> Seed:
    text = text.lstrip("\ufeff")
    if text.lstrip().startswith("{"):
        return _from_json(text)
    text = _rows_as_facts(_without_html(text))
    facts: list[Fact] = []
    forbidden, out_of_scope = [], []
    section, language, entry = "facts", None, {}
    lead = ""  # a line that ends ":" and introduces a list

    def flush():
        if entry.get("answer"):
            facts.append(make_fact(f"f{len(facts) + 1}", entry["answer"].strip(),
                                   entry.get("question"), language, entry.get("keys")))
        entry.clear()

    for raw in text.splitlines() + [""]:
        line = raw.strip()
        if not line or line.startswith("#"):
            lead = ""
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
        elif (item := _ITEM.match(line)) and "question" not in entry:
            # Without Q: and A:, each point of a list is a fact of its own.
            if entry.get("answer", "").endswith(":"):
                lead = entry.pop("answer")
            else:
                flush()
            entry["answer"] = f"{lead} {line[item.end():]}".strip()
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
