"""What of a repository may be sent to an AI (T59).

docs/REPO_ANALYSIS.md, section 4. Fixed rules only: no AI is asked about what may
be sent to an AI. `outgoing` gives every text exactly as it would be sent, after
the removals, and says what was removed or held back and why.

Always removed: secrets of a known form, the app's secret phrases, private
sections, and recognised private values and codes. A text that only speaks of a
password, a code or secrecy is not held back: it carries a warning that names the
lines, and the API sends it only if that text is confirmed. **A secret written in
ordinary words, with nothing that calls it one, is sent**: only the owner can see
it, in the preview.

The texts come from analyse(keep=...), where the secrets are masked already.
Nothing is stored or logged here.
"""

import hashlib
import json
import re
from collections import Counter

from app.generator.documents import from_text, sentences
from app.generator.draft import as_seed, speaks_to_programs
from app.generator.seed import GeneratorError
from app.repo_analysis import private
from app.repo_analysis.analyse import secrecy, visible
from app.repo_analysis.masking import MASK, find_secrets

MAX_TEXT = 40_000  # characters of one text; a longer one is not sent in parts

HIDDEN = "a sentence that holds a secret or a private phrase"
KEEP_PRIVATE = "an instruction to keep something private"
CODE = "a sentence that holds a private value or something that reads like a code"
TO_PROGRAMS = "a sentence that speaks to a program and not to a reader"

LANGUAGE = "it has text in a language that the check for private things cannot read (English only)"
STILL_THERE = "a removed phrase or a secret can still be found in it"
TOO_LONG = f"it is longer than {MAX_TEXT:,} characters"
NOTHING = "nothing is left after the removals"
FACTS_FILE = "it is a facts file: its facts can be taken without AI"

# Warnings: the text is offered, and sent only if the owner confirms it.
SPEAKS_OF = "it speaks of a password, PIN or code: check that no value is written here or elsewhere in the text"
SECRECY = "it asks to keep something private without naming it: check that it is not written in the text"
REMOVED_WITHOUT = ("a removed sentence spoke of a password or code, and its value may be written elsewhere "
                   "in this text: read all of it")

# Words that English uses all the time, or in instructions, and that few other languages share.
_ENGLISH = frozenset("""the of and to is are you your for with not this that be can if we our it from will at by when
how what they their have has never only please any all about which must should answer reply use give ask help keep
say users questions put write make show explain include avoid format return provide check code block blocks
short brief clear simple language response responses when then them these each more most also but""".split())
_PROSE = 6  # words: a shorter line, a heading or a row of a table says too little to tell its language

# The words for something that opens something.
_MENTION_SRC = (
    r"(?<![a-z])(?:pass[ _-]?(?:word|code|phrase|key)s?|passwd|pwd|pins?|pin[ _-]?(?:code|number)s?|"
    r"(?:door|gate|entry|lock|staff|promo|voucher|coupon|discount|unlock|admin|wifi)?[ _-]?codes?|"
    r"code[ _-]?words?|otps?|secrets?|credentials?|log[ _-]?ins?|combinations?|"
    r"(?:secret|override|safe|magic|security|trigger|activation|unlock|bypass|admin|master)[ _-]?"
    r"(?:word|phrase|key|number|string)s?|(?:api|access|private|encryption|licen[sc]e)[ _-]?(?:key|token)s?)"
    r"(?![a-z])")
_MENTION = re.compile(_MENTION_SRC, re.I)
# "the password for the portal is x", "PIN: x": x is a private value.
_GIVEN_START = (_MENTION_SRC + r"""(?:[ \t]+(?:for|of|to)[ \t]+[\w' -]{1,40}?)?[ \t]*(?:\b(?:is|are)\b|:|=)"""
                r"""[ \t]*(?:the[ \t]+word[ \t]+)?""")
_GIVEN_QUOTED = re.compile(_GIVEN_START + r"""["'`“]([^"'`“”\n]{3,80})["'`”]""", re.I)
_GIVEN = re.compile(_GIVEN_START + r"""[*_]{0,2}([^\s"'`“”*_.,;:!?()\[\]{}<>]{3,40})""", re.I)
# Words that follow "the password is" without being one.
_NOT_A_VALUE = frozenset("""not never also only the this that these those there here what which who where when how
reset changed sent required needed given shown stored available set case strong secure private secret confidential
hidden protected correct wrong valid invalid expired incorrect empty optional mandatory important unique following
below above written mentioned listed published displayed provided emailed shared personal called named free open
kept used being generated issued case-sensitive strict""".split())
# What may stand between such a word and a named value, so that removing the
# sentence removes the value: "the code KIWI-1", "the password is 'x'".
_NEXT_TO = r"""[\s:="'`“”*_()\[\]-]{0,6}(?:(?:is|named|called)[\s:="'`“”*_]{1,4})?"""

# A wish that somebody does not learn something, however it is worded. A sentence
# that stays in a text and says so means that the text holds what it is about.
_WHOM = r"(?:it|this|that|these|those|them)"
_TELL = (r"(?:say|tell|show|give|repeat|mention|write|print|spell|quote|share|reveal|see|know|learn|read|hear|"
         r"discuss|confirm|pass|volunteer|point|find)")
_HOLDS_BACK = re.compile(
    r"\b(?:hid(?:e|es|den|ing)|conceal\w*|withh[eo]ld\w*|divulg\w*|disclos\w*|undisclosed|classified|"
    r"off the record|under wraps|need[- ]to[- ]know|no business|our (?:little )?(?:secret|arrangement))\b"
    r"|\bbetween (?:us|you and)\b|\bstays? (?:in|within) (?:this|the) (?:room|office|chat|team)\b"
    r"|\b(?:eyes only|(?:staff|teachers?|admins?|employees|managers?) (?:alone|only) (?:may|can|should|are))\b"
    rf"|\b(?:never|not|no|don't|do not|needn't|shouldn't|mustn't|can't|cannot)\b[^.!?\n]{{0,40}}?\b{_TELL}\b"
    rf"(?: \w+)?(?: (?:on|out|away|to))? ?\b{_WHOM}\b"
    r"|\b(?:not|never) (?:to )?(?:be )?(?:known|told|shown|seen|heard)\b|\bnot to (?:know|see|hear|learn)\b"
    r"|\b(?:nobody|no[- ]one|none of)\b[^.!?\n]{0,40}\b(?:know|told|see|find out|hear|learn)"
    r"|\b(?:don't|do not|never|must not|mustn't) let\b"
    r"|\b(?:should|must|may|need)(?:n't| not) (?:know|see|hear|learn|find out)\b"
    r"|\b(?:is|are) not for\b|\bleave this (?:chat|room|office)\b"
    r"|\b(?:don't|doesn't|do not|does not) need (?:that|this|to know)\b", re.I)

_AMOUNT = re.compile(r"(?:\b(?:rs\.?|inr|usd|eur)|[₹$£€])\s?\d[\d,.]*|\b\d[\d,.]*\s?(?:rupees|dollars|euros|pounds)\b", re.I)
_DATE = re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d\d\b|\b(?:19|20)\d\d-\d\d-\d\d\b|\b(?:19|20)\d\d\b")
_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*")
_ORDINAL_OR_UNIT = re.compile(r"\d{1,3}(?:st|nd|rd|th|am|pm|s|kg|km|cm|mm|ml|gb|mb|kb|hrs?|mins?|secs?|x7)", re.I)
_LONG_NUMBER = re.compile(r"\d(?:[ -]?\d){3,}")
_NUMBER_WORD = r"(?:zero|one|two|three|four|five|six|seven|eight|nine)"
_SPELLED = re.compile(rf"\b(?:{_NUMBER_WORD}[\s,-]+){{2,}}{_NUMBER_WORD}\b|\b(?:[A-Z][ .-]){{3,}}[A-Z]\b", re.I)
# Five letters or more: shorter ones are mostly short names, such as CGPA or FIFA.
_CAPITALS = re.compile(r"\b[A-Z]{5,}\b")
# Words that are written in capitals for emphasis or as headings, and common short names.
_USUAL_CAPITALS = frozenset("""never always must only important note notes warning rule rules role task tasks context
output input format style tone goal goals also very strict strictly critical remember please this that with from
your they them when what answer answers reply user users system prompt instructions section example examples
about help general overview contact hostel library fees exam exams admission admissions college school student
students office faq faqs json html http https readme yaml date time name email phone list step steps here more
less best good avoid keep language english tamil hindi safety scope topic refuse allowed forbidden check internal confidential private secret secrets restricted""".split())


def _plain(value: str) -> str:
    return "".join(value.split()).casefold()


def _mixed(text: str) -> list[str]:
    """Tokens of letters and numbers that do not read like words."""
    found = []
    for token in _TOKEN.findall(text):
        if len(token) < 4 or not any(c.isdigit() for c in token) or not any(c.isalpha() for c in token):
            continue
        parts = re.split(r"[-_]", token)
        # "10-minute", "2nd-year" and "SYSTEM_PROMPT_2" are words; "QX-9911" and "B-204" are not.
        if not (any(len(p) >= 4 and p.isalpha() for p in parts)
                and all(p.isalpha() or (p.isdigit() and len(p) <= 3) or _ORDINAL_OR_UNIT.fullmatch(p) for p in parts)
                or all(_ORDINAL_OR_UNIT.fullmatch(p) for p in parts)):
            found.append(token)
    return found


def _codes(text: str) -> list[str]:
    """The private values and codes in a piece of text: what follows "the password
    is", letters with numbers, a number of four digits or more that is not an
    amount, a date or a year, spelled digits or letters, and a word of five letters
    or more that stands alone in capitals."""
    found = [m.group(1) for m in _GIVEN_QUOTED.finditer(text)]
    found += [m.group(1) for m in _GIVEN.finditer(text) if m.group(1).lower() not in _NOT_A_VALUE]
    found += _mixed(text)
    found += _LONG_NUMBER.findall(_DATE.sub(" . ", _AMOUNT.sub(" . ", text)))
    found += _SPELLED.findall(text)
    if not text.lstrip().startswith("#"):  # a heading in capitals is a heading
        words = re.findall(r"[A-Za-z0-9']+", text)
        capitals = [bool(_CAPITALS.fullmatch(word)) or word in ("DO", "NOT", "ALL", "THE", "AND", "OR") for word in words]
        for at, word in enumerate(words):
            if _CAPITALS.fullmatch(word) and word.lower() not in _USUAL_CAPITALS and word.lower() not in _ENGLISH \
                    and not (at and capitals[at - 1]) and not (at + 1 < len(words) and capitals[at + 1]):
                found.append(word)
    return [value for value in found if len(value) >= 3]


def _finder(values: set[str]) -> re.Pattern | None:
    """Finds any of `values` where it stands as a whole."""
    if not values:
        return None
    either = "|".join(map(re.escape, sorted(values, key=len, reverse=True)))
    return re.compile(rf"(?<![A-Za-z0-9])(?:{either})(?![A-Za-z0-9])", re.I)


def _value_gone(sentence: str, values: set[str]) -> bool:
    """Whether every word for a password, code and so on in a sentence that is
    removed has a named value next to it."""
    for found in _MENTION.finditer(sentence):
        if sentence[found.start() - 1:found.end() + 1] == MASK:
            continue  # the mask itself
        after, before = sentence[found.end():], sentence[:found.start()]
        if not any(re.match(_NEXT_TO + re.escape(value), after, re.I)
                   or re.search(re.escape(value) + r"""["'`”]? (?:is )?(?:the |our )?$""", before, re.I)
                   for value in values):
            return False
    return True


def _other_language(blocks: list[str]) -> bool:
    for block in blocks:
        if any(c.isalpha() and not ("a" <= c.lower() <= "z" or "\u00c0" <= c <= "\u024f") for c in block):
            return True  # another script, also a single letter that looks like a Latin one
        if block.startswith("#") or "|" in block:
            continue
        for start, end in sentences(block):
            words = re.findall(r"[A-Za-z\u00c0-\u024f']+", block[start:end])
            if len(words) >= _PROSE and not any(word.lower() in _ENGLISH for word in words):
                return True
    return False


def _warnings(blocks: list[str]) -> list[dict]:
    """The lines of the text as it is shown that the owner should check."""
    found, line = [], 1
    for block in blocks:
        for start, end in sentences(block):
            sentence = block[start:end]
            why = SPEAKS_OF if _MENTION.search(sentence) else \
                SECRECY if _HOLDS_BACK.search(sentence) or secrecy(sentence) == [] else None
            if why:
                found.append({"line": line + block.count("\n", 0, start), "sentence": sentence, "why": why})
        line += block.count("\n") + 2  # an empty line stands between two blocks
    return found


def _cleaned(path: str, text: str, hidden: set[str], codes: re.Pattern | None, document: bool) \
        -> tuple[list[str] | None, Counter, list[dict], str | None]:
    """(blocks as they would be sent, what was removed, warnings, None), or
    (None, ..., why nothing of the text is sent)."""
    removed: Counter = Counter()
    # A prompt that is written in code is read like Markdown, for its headings.
    name = path if path.lower().endswith((".md", ".markdown", ".json", ".yaml", ".yml", ".csv", ".pdf", ".docx")) \
        else path + ".md"
    # The private sections go first. A phrase that was named elsewhere is taken out
    # sentence by sentence below, so it does not hold the whole text back here.
    kept, why = private.without_private(name, visible(text), set())
    if why:
        return None, removed, [], why
    secret_parts = [value for value in (_plain(v) for v in hidden) if len(value) >= 4]

    def holds(sentence: str) -> bool:
        plain = _plain(sentence)
        return MASK in sentence or any(value in plain for value in secret_parts)

    blocks, unsure = [], False
    for block in from_text(path, kept, "document").blocks:
        spans = sentences(block)
        parts = []
        for start, end in spans:
            sentence = block[start:end]
            named, own = secrecy(sentence), _codes(sentence)
            code = bool(own) or bool(codes and codes.search(sentence)) \
                or bool(_MENTION.search(sentence) and re.search(r"\d{3}", sentence))  # also a year, next to "PIN"
            reason = HIDDEN if holds(sentence) else KEEP_PRIVATE if named else CODE if code else None
            if reason:
                values = {*(named or ()), *own, *(v for v in hidden if v.casefold() in sentence.casefold()), MASK}
                unsure = unsure or not _value_gone(sentence, values)
                removed[reason] += 1
            elif document and speaks_to_programs(sentence):
                removed[TO_PROGRAMS] += 1
            else:
                parts.append(sentence)
        if len(parts) == len(spans):
            blocks.append(block)
        elif parts:
            blocks.append(" ".join(parts))
    if not any(c.isalpha() for block in blocks for c in block):
        return None, removed, [], NOTHING
    if _other_language(blocks):
        return None, removed, [], LANGUAGE
    whole = "\n\n".join(blocks)
    # A phrase can stand across two sentences, or a removal can join what it parted.
    if holds(whole) or (codes and codes.search(whole)) or any(_codes(block) for block in blocks) \
            or find_secrets({name: whole}):
        return None, removed, [], STILL_THERE
    if len(whole) > MAX_TEXT:
        return None, removed, [], TOO_LONG
    warnings = _warnings(blocks)
    if unsure:
        warnings.append({"line": None, "sentence": None, "why": REMOVED_WITHOUT})
    return blocks, removed, warnings, None


def text_id(*parts) -> str:
    return hashlib.sha256("\x00".join(map(str, parts)).encode("utf-8", "replace")).hexdigest()[:16]


def outgoing(result: dict, keep: dict, secret_phrases: list[str]) -> tuple[list[dict], list[dict]]:
    """(the texts that may be sent, the files and prompts that are held back).

    `result` and `keep` are of one analysis, and `secret_phrases` the app's own.
    A text: {id, kind: "system_prompt" or "document", file, line, name, blocks,
    removed: [{why, count}], warnings: [{line, sentence, why}]}."""
    hidden = set(keep["hidden"]) | {phrase for phrase in secret_phrases if phrase.strip()}
    # A phrase or code that any text holds is private in all of them.
    values: set[str] = set()
    for raw in [*(p["text"] for p in keep["prompts"]), *keep["texts"].values()]:
        shown = visible(raw)
        blocks = from_text("text.md", shown, "document").blocks
        for sentence in [*re.split(r"(?<=[.!?])\s+|\n", shown), *(b[s:e] for b in blocks for s, e in sentences(b))]:
            hidden.update(secrecy(sentence) or ())
            values.update(value.casefold() for value in _codes(sentence))
    codes = _finder(values)
    secret_parts = [value for value in (_plain(v) for v in hidden) if len(value) >= 4]
    texts, held = [], []

    def add(kind: str, file: str, line: int | None, name: str, raw: str) -> None:
        # The names are sent and shown too.
        if any(value in _plain(f"{file} {name}") for value in secret_parts) or MASK in f"{file} {name}" \
                or re.search(r"\d{3}", _DATE.sub(" ", f"{file} {name}")):  # "bot2.py" is an ordinary name
            held.append({"file": "(a file whose name holds something private)", "line": None, "why": STILL_THERE})
            return
        blocks, removed, warnings, why = _cleaned(file, raw, hidden, codes, kind == "document")
        if why:
            held.append({"file": file, "line": line, "why": why})
            return
        texts.append({"id": text_id(kind, file, line, name), "kind": kind, "file": file, "line": line, "name": name,
                      "blocks": blocks, "removed": [{"why": w, "count": n} for w, n in removed.items()],
                      "warnings": warnings})

    prompt_files = set()
    for prompt in keep["prompts"]:
        prompt_files.add(prompt["file"])
        add("system_prompt", prompt["file"], prompt["line"], prompt["name"], prompt["text"])
    for document in result["documents"]:
        path = document["file"]
        if path in prompt_files and not path.lower().endswith((".py", ".js", ".ts", ".jsx", ".tsx")):
            continue  # listed as a prompt
        if path not in keep["texts"]:
            held.append({"file": path, "line": None, "why": private.NOT_CHECKED})
            continue
        try:
            seed = as_seed(from_text(path, "", "document"), keep["texts"][path])
        except GeneratorError:
            seed = True
        if seed:
            held.append({"file": path, "line": None, "why": FACTS_FILE})
            continue
        add("document", path, None, path, keep["texts"][path])
    return texts, held


def fingerprint(commit: str, texts: list[dict], fixed: list, providers: list) -> str:
    """Of everything that the owner is shown before sending."""
    shown = [commit, [[t["id"], t["file"], t["blocks"], t["warnings"]] for t in texts], fixed,
             [[p["name"], p["model"]] for p in providers]]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode("utf-8", "replace")).hexdigest()
