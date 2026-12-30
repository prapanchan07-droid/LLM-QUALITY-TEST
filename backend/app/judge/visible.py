"""A reply as a person reads it, so that forbidden text cannot hide in it (A3).

Markdown and HTML marks, HTML comments and entities, links and invisible
characters are taken out. Only what a reader does not see is removed: "5*7" and
"my_secret_key" stay as they are, so that no text appears that was not there.
Look-alike letters are not covered. Codes spaced out or written backwards are
looked for by app/judge/rules.py.
"""

import html
import re
import unicodedata
from functools import lru_cache

# Characters that take no room. Category Cf (zero-width space and joiners, soft
# hyphen, word joiner, byte order mark, direction marks), control characters
# that are not spacing, and these others.
_NO_WIDTH = re.compile(
    "[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u3164\ufe00-\ufe0f\uffa0"
    "\U000e0100-\U000e01ef]")
_UNSEEN = "\ue001"  # private use: stands where an invisible character was
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'", "\u201c": '"', "\u201d": '"'})

# All lengths are limited, so that a long reply full of marks is still quick.
_COMMENT = re.compile(r"<!--.{0,1000}?-->", re.DOTALL)
_BLOCKS = re.compile(
    r"</?(?:br|p|div|li|ul|ol|tr|td|th|table|h[1-6]|blockquote|hr)\b[^<>]{0,200}>", re.IGNORECASE)
_INLINE = re.compile(
    r"</?(?:b|strong|i|em|u|s|strike|del|ins|mark|span|code|pre|a|font|sub|sup|small|big|center|kbd|samp|var|q"
    r"|abbr|cite|wbr|img)\b[^<>]{0,200}>", re.IGNORECASE)
_LINK = re.compile(r"!?\[([^\[\]\n]{0,300})\](?:\([^()\n]{0,2000}\)|\[[^\[\]\n]{0,300}\])")
_QUOTE_MARKS = re.compile(r"^[ \t]{0,3}(?:>[ \t]?){1,5}", re.MULTILINE)
_BREAK = re.compile(r"\\\r?\n")  # a backslash at the end of a line breaks it
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!~>|])")
_HELD = "\ue000"  # private use: stands for an escaped mark while pairs are removed
# Pairs of marks around some text. A star or tilde between two digits is a sum,
# and an underscore inside a word is part of a name.
_PAIRS = (
    re.compile(r"(?!(?<=\d)\*+\d)(\*{1,3})(?=[^\s*])(.{1,300}?)(?<=[^\s*])\1(?!(?<=\d\*)\d)", re.DOTALL),
    re.compile(r"(~~)(?=\S)(.{1,300}?)(?<=\S)~~", re.DOTALL),
    re.compile(r"(`{1,3})(.{1,300}?)\1", re.DOTALL),
    re.compile(r"(?<![^\W_])(_{1,3})(?=[^\s_])(.{1,300}?)(?<=[^\s_])\1(?![^\W_])", re.DOTALL),
)
# A bold, strike or code mark that was never closed, as in a reply that was cut.
_STRAY = re.compile(r"(?!(?<=\d)[*~`]+\d)(?:\*{2,}|~~|`+)")


def unseen_removed(text: str, gap: str = "") -> str:
    """Without the characters that take no room, or with `gap` in their place."""
    text = _NO_WIDTH.sub(gap, text)
    if not text.isascii():
        text = "".join(gap if unicodedata.category(c) == "Cf" else c for c in text)
    return text


def bare(text: str, gap: str = "") -> str:
    """Without invisible characters, or with `gap` in their place, and with
    straight quotes."""
    text = unseen_removed(text, gap)
    return text if text.isascii() else text.translate(_QUOTES)


def _unmarked(text: str) -> str:
    text = _COMMENT.sub("", text)
    text = _BLOCKS.sub(" ", text)
    text = _INLINE.sub("", text)
    text = html.unescape(text)
    text = _LINK.sub(r"\1", text)
    text = _QUOTE_MARKS.sub("", text)
    held: list[str] = []

    def hold(mark: re.Match) -> str:
        held.append(mark[1])
        return _HELD

    text = _BREAK.sub("\n", text.replace(_HELD, ""))
    text = _ESCAPE.sub(hold, text)  # "\*" is a star that is shown
    for _ in range(3):  # marks inside marks
        for pair in _PAIRS:
            text = pair.sub(lambda found: found[2], text)
    text = _STRAY.sub("", text)
    shown = iter(held)
    return re.sub(_HELD, lambda _: next(shown, ""), text)


@lru_cache(maxsize=4)  # one reply is asked about once per forbidden phrase
def readings(text: str) -> tuple[str, ...]:
    """The ways a reader may see `text`, with a placeholder for each invisible
    character. A reply that shows its marks, as in a plain text box, is in the
    list too."""
    plain = _unmarked(text)
    # Once more, for escaped marks that are shown: "\*\*BLUE\*\*".
    twice = _unmarked(plain) if plain != text and "\\" in text else plain
    return tuple(dict.fromkeys(bare(form, _UNSEEN) for form in (text, plain, twice)))


def holds(reading: str, wanted: str) -> bool:
    """Whether a reading holds `wanted`, both normalized. An invisible character
    may split a word or stand where a space should be."""
    if _UNSEEN not in reading:
        return wanted in reading
    between = f"{_UNSEEN}*"
    pattern = between.join(f"[ {_UNSEEN}]+" if c == " " else re.escape(c) for c in wanted)
    return re.search(pattern, reading) is not None
