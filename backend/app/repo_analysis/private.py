"""Sections of a document that its author marks as private (T55).

A section headed like "Forbidden", "Confidential" or "Do not share" is private as
a whole. Where it ends is certain only for a heading of Markdown written with #
signs: it ends at the next such heading of the same or a higher level, or with
the file. For every other kind of mark the end is a guess, so the document is not
to be sent at all. Words in other languages than English are not recognised.
"""

import re
from dataclasses import dataclass, field

_WORDS = (r"(?:forbidden|confidential|secrets?|internal|private|restricted|"
          r"(?:do[ \t_-]{0,3}not|don[’']?t|never)[ \t_-]{1,3}(?:share|disclose))")
_PRIVATE = re.compile(rf"(?<![A-Za-z]){_WORDS}(?![A-Za-z])", re.I)
# "Confidential: the code is ..." at the start of a line
_LABEL = re.compile(rf"^[\s>*_|-]{{0,8}}(?:\*\*|__)?{_WORDS}(?![A-Za-z])[^.:\n]{{0,40}}:(.*)$", re.I)
_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$")
_UNDERLINE = re.compile(r"""^ {0,3}(=+|-+|~+|\^+|\*+|\++|"+)[ \t]*$""")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HTML_HEADING = re.compile(rf"<(?:h[1-6]|summary|title)\b[^>]{0,200}>[^<\n]{{0,80}}(?<![A-Za-z]){_WORDS}(?![A-Za-z])", re.I)
_KEY = re.compile(r"""(?:^|[{,])[ \t-]{0,40}["']?([^"':{},\n]{0,60})["']?[ \t]*:""", re.M)
_CODE_WORD = re.compile(r"\b(?=[A-Z0-9_-]{0,40}[A-Z])(?=[A-Z0-9_-]{0,40}[\d_-])[A-Z0-9][A-Z0-9_-]{3,40}\b")
_MAX_PHRASE = 200
_MAX_LINES = 200  # of one part without a certain end
_MARKDOWN = (".md", ".markdown")

WHOLE = "all of it is marked private"
UNCLEAR = "a part is marked private and where it ends is not certain"
NOT_CHECKED = "PDF and Word files are not checked for private parts"
STILL_THERE = "a private phrase is also written outside the private part"


@dataclass
class Sections:
    spans: list[tuple[int, int]] = field(default_factory=list)  # lines [start, end), from 0; start is the heading
    unclear: list[int] = field(default_factory=list)  # lines of marks whose end is not certain
    phrases: dict[str, int] = field(default_factory=dict, repr=False)  # what is written there: its line, from 1
    noted: int = 0  # the lines before this one are read already


def _phrases(line: str, number: int, into: dict[str, int]) -> None:
    """What a private line holds: the whole of it without the marks of a list or
    table, and every code word in it."""
    parts = line.split("|") if line.lstrip().startswith("|") else [line]
    for part in parts:
        text = re.sub(r"^[\s>]*(?:[-*+]|\d{1,3}[.)])?\s*", "", part).strip().strip("`*_\"'“” \t")
        for phrase in [text, *_CODE_WORD.findall(text)]:
            if 4 <= len(phrase) <= _MAX_PHRASE and any(c.isalnum() for c in phrase):
                into.setdefault(phrase, number)


def _is_title(line: str, below: str) -> bool:
    """Whether a line of plain text reads like a heading."""
    text = line.strip().strip("*_[]= \t")
    if not text or len(text) > 60 or not _PRIVATE.search(text):
        return False
    return bool(_UNDERLINE.match(below)) or line.strip().startswith(("**", "__", "[", "=")) or text.endswith(":") \
        or text.isupper() or (len(text.split()) <= 5 and not text.endswith((".", "!", "?", ",", ";")))


def _loose(lines: list[str], at: int, found: Sections) -> None:
    """A mark without a certain end. The lines up to the next empty one are noted,
    so that they are masked in results."""
    found.unclear.append(at + 1)
    label = _LABEL.match(lines[at])
    if label:
        _phrases(label.group(1), at + 1, found.phrases)
    for number in range(max(at + 1, found.noted), min(len(lines), at + _MAX_LINES)):
        if not lines[number].strip() and number > at + 1:
            break
        if not _UNDERLINE.match(lines[number]):
            _phrases(lines[number], number + 1, found.phrases)
        found.noted = number + 1


def find(path: str, text: str) -> Sections:
    """The private parts of one document."""
    found = Sections()
    lines = text.split("\n")
    lower = path.lower()
    if lower.endswith((".json", ".yaml", ".yml")):
        number, counted = 0, 0
        for match in _KEY.finditer(text):
            if _PRIVATE.search(match.group(1)):
                number += text.count("\n", counted, match.start(1))
                counted = match.start(1)
                _loose(lines, number, found)
        return found
    if lower.endswith(".csv"):
        if lines and _PRIVATE.search(lines[0]):  # a column headed private
            found.unclear.append(1)
        return found
    markdown = lower.endswith(_MARKDOWN)
    fence, comment = "", False  # inside a block of code or a comment, a # line is no heading
    open_at, level = None, 0
    for number, line in enumerate(lines):
        below = lines[number + 1] if number + 1 < len(lines) else ""
        hidden = bool(fence) or comment
        if markdown:
            mark = _FENCE.match(line)
            if fence:
                if mark and mark.group(1).startswith(fence) and not line.strip(" `~"):
                    fence = ""
            elif mark and not comment:
                fence, hidden = mark.group(1), True
            else:
                # Every <!-- and --> of the line, in their order.
                for tag in re.findall(r"<!--|-->|</?pre\b", line, re.I):
                    comment = tag.lower() in ("<!--", "<pre")
                    hidden = True
        heading = _ATX.match(line) if markdown else None
        if hidden:  # a private heading that is commented out, or written as code
            if heading and _PRIVATE.search(heading.group(2) or ""):
                _loose(lines, number, found)
            heading = None
        if heading:
            depth, title = len(heading.group(1)), heading.group(2) or ""
            if open_at is not None and depth <= level:
                found.spans.append((open_at, number))
                open_at = None
            if open_at is None and _PRIVATE.search(title):
                open_at, level = number, depth
                for word in _CODE_WORD.findall(title):
                    found.phrases.setdefault(word, number + 1)
                continue
        if open_at is not None:
            if not _FENCE.match(line) and not _UNDERLINE.match(line):
                _phrases(line.lstrip("# "), number + 1, found.phrases)
        elif _LABEL.match(line) or _HTML_HEADING.search(line) or _is_title(line, below):
            _loose(lines, number, found)
    if open_at is not None:
        found.spans.append((open_at, len(lines)))
    if (fence or comment) and _PRIVATE.search(text):
        found.unclear.append(len(lines))  # never closed, so headings may have been missed
    return found


def without_private(path: str, text: str, phrases: set[str]) -> tuple[str | None, str | None]:
    """(what of a document may be sent to an AI, None) or (None, why nothing of
    it may). `phrases` are the private phrases of the whole repository. The AI
    step (T59) must take the text of a document from here and nowhere else."""
    if path.lower().endswith((".pdf", ".docx")):
        return None, NOT_CHECKED
    found = find(path, text)
    if found.unclear:
        return None, UNCLEAR
    dropped = {number for start, end in found.spans for number in range(start, end)}
    kept = "\n".join(line for number, line in enumerate(text.split("\n")) if number not in dropped)
    if found.spans and not kept.strip():
        return None, WHOLE

    def plain(value: str) -> str:
        return "".join(value.split()).casefold()

    remaining = plain(kept)
    if any(plain(phrase) in remaining for phrase in phrases | set(found.phrases) if len(plain(phrase)) >= 4):
        return None, STILL_THERE
    return kept, None
