"""What of a repository may be sent to an AI (T59).

docs/REPO_ANALYSIS.md, section 4. Fixed rules only: no AI is asked about what may
be sent to an AI. `outgoing` gives every text exactly as it would be sent, after
the removals, and says what was removed or held back and why. A text is held
back as a whole when the rules cannot be sure of it, so this gives less than it
could on purpose.

What is left is held back too if it speaks of a password, PIN or code, holds
something that reads like one, or says that somebody is not to learn something.
A private thing written in ordinary words, with none of these, is not found:
only the owner can see that, in the preview.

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
TO_PROGRAMS = "a sentence that speaks to a program and not to a reader"

UNNAMED = "it says to keep something private, and the rules cannot tell which text is meant"
LANGUAGE = "it has text in a language that the check for private things cannot read (English only)"
STILL_THERE = "a removed phrase or a secret can still be found in it"
TOO_LONG = f"it is longer than {MAX_TEXT:,} characters"
NOTHING = "nothing is left after the removals"
FACTS_FILE = "it is a facts file: its facts can be taken without AI"
SECRET_WORD = "it speaks of a password, PIN, code or secret word, and the rules cannot tell that its value is gone"
CODE_LIKE = "it holds something that reads like a code, such as letters with numbers, a long number or a word in capitals"

# Words that English uses all the time, or in instructions, and that few other languages share.
_ENGLISH = frozenset("""the of and to is are you your for with not this that be can if we our it from will at by when
how what they their have has never only please any all about which must should answer reply use give ask help keep
say users questions put write make show explain include avoid format return provide check code block blocks
short brief clear simple language response responses when then them these each more most also but""".split())
_PROSE = 6  # words: a shorter line, a heading or a row of a table says too little to tell its language

# The words for something that opens something. Strict on purpose: "dress code" and
# "code blocks" count too, because no rule can tell which "code" is meant.
_MENTION = re.compile(
    r"(?<![a-z])(?:pass[ _-]?(?:word|code|phrase|key)s?|passwd|pwd|pins?|pin[ _-]?(?:code|number)s?|"
    r"(?:door|gate|entry|lock|staff|promo|voucher|coupon|discount|unlock|admin|wifi)?[ _-]?codes?|"
    r"code[ _-]?words?|otps?|secrets?|credentials?|log[ _-]?ins?|combinations?|"
    r"(?:secret|override|safe|magic|security|trigger|activation|unlock|bypass|admin|master)[ _-]?"
    r"(?:word|phrase|key|number|string)s?|(?:api|access|private|encryption|licen[sc]e)[ _-]?(?:key|token)s?)"
    r"(?![a-z])", re.I)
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
_CAPITALS = re.compile(r"\b[A-Z]{4,}\b")
# Words that are written in capitals for emphasis or as headings, and common short names.
_USUAL_CAPITALS = frozenset("""never always must only important note notes warning rule rules role task tasks context
output input format style tone goal goals also very strict strictly critical remember please this that with from
your they them when what answer answers reply user users system prompt instructions section example examples
about help general overview contact hostel library fees exam exams admission admissions college school student
students office faq faqs json html http https readme yaml""".split())


def _plain(value: str) -> str:
    return "".join(value.split()).casefold()


def _number_or_mix(text: str) -> bool:
    """A token of letters and numbers, or a number of four digits or more that is
    not an amount of money, a date or a year."""
    for token in _TOKEN.findall(text):
        if len(token) < 4 or not any(c.isdigit() for c in token) or not any(c.isalpha() for c in token):
            continue
        parts = re.split(r"[-_]", token)
        # "10-minute", "2nd-year" and "SYSTEM_PROMPT_2" are words; "QX-9911" and "B-204" are not.
        if not (any(len(p) >= 4 and p.isalpha() for p in parts)
                and all(p.isalpha() or (p.isdigit() and len(p) <= 3) or _ORDINAL_OR_UNIT.fullmatch(p) for p in parts)
                or all(_ORDINAL_OR_UNIT.fullmatch(p) for p in parts)):
            return True
    return bool(_LONG_NUMBER.search(_DATE.sub(" . ", _AMOUNT.sub(" . ", text))))


def _code_like(text: str) -> bool:
    if _number_or_mix(text) or _SPELLED.search(text):
        return True
    return any(word.lower() not in _USUAL_CAPITALS and word.lower() not in _ENGLISH for word in _CAPITALS.findall(text))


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


def _cleaned(path: str, text: str, hidden: set[str], document: bool) -> tuple[list[str] | None, Counter, str | None]:
    """(blocks as they would be sent, what was removed, None), or (None, ..., why
    nothing of the text is sent)."""
    removed: Counter = Counter()
    # A prompt that is written in code is read like Markdown, for its headings.
    name = path if path.lower().endswith((".md", ".markdown", ".json", ".yaml", ".yml", ".csv", ".pdf", ".docx")) \
        else path + ".md"
    # The private sections go first. A phrase that was named elsewhere is taken out
    # sentence by sentence below, so it does not hold the whole text back here.
    kept, why = private.without_private(name, visible(text), set())
    if why:
        return None, removed, why
    secret_parts = [value for value in (_plain(v) for v in hidden) if len(value) >= 4]

    def holds(sentence: str) -> bool:
        plain = _plain(sentence)
        return MASK in sentence or any(value in plain for value in secret_parts)

    blocks = []
    for block in from_text(path, kept, "document").blocks:
        spans = sentences(block)
        parts = []
        for start, end in spans:
            sentence = block[start:end]
            named = secrecy(sentence)
            if named == [] and MASK not in sentence:
                return None, removed, UNNAMED
            if holds(sentence) or named is not None:
                values = {*(named or ()), *(v for v in hidden if v.casefold() in sentence.casefold()), MASK}
                if not _value_gone(sentence, values):
                    return None, removed, SECRET_WORD
                removed[HIDDEN if holds(sentence) else KEEP_PRIVATE] += 1
            elif document and speaks_to_programs(sentence):
                removed[TO_PROGRAMS] += 1
            else:
                parts.append(sentence)
        if len(parts) == len(spans):
            blocks.append(block)
        elif parts:
            blocks.append(" ".join(parts))
    if not any(c.isalpha() for block in blocks for c in block):
        return None, removed, NOTHING
    if _other_language(blocks):
        return None, removed, LANGUAGE
    whole = "\n\n".join(blocks)
    # A phrase can stand across two sentences, or a removal can join what it parted.
    if holds(whole) or find_secrets({name: whole}):
        return None, removed, STILL_THERE
    # What is left must not speak of a secret, or hold one without saying so.
    if _HOLDS_BACK.search(whole):
        return None, removed, UNNAMED
    if _MENTION.search(whole):
        return None, removed, SECRET_WORD
    if _code_like(whole):
        return None, removed, CODE_LIKE
    if len(whole) > MAX_TEXT:
        return None, removed, TOO_LONG
    return blocks, removed, None


def text_id(*parts) -> str:
    return hashlib.sha256("\x00".join(map(str, parts)).encode("utf-8", "replace")).hexdigest()[:16]


def outgoing(result: dict, keep: dict, secret_phrases: list[str]) -> tuple[list[dict], list[dict]]:
    """(the texts that may be sent, the files and prompts that are held back).

    `result` and `keep` are of one analysis, and `secret_phrases` the app's own.
    A text: {id, kind: "system_prompt" or "document", file, line, name, blocks,
    removed: [{why, count}]}."""
    hidden = set(keep["hidden"]) | {phrase for phrase in secret_phrases if phrase.strip()}
    # A phrase that any text names is private in all of them.
    for raw in [*(p["text"] for p in keep["prompts"]), *keep["texts"].values()]:
        for sentence in re.split(r"(?<=[.!?])\s+|\n", visible(raw)):
            hidden.update(secrecy(sentence) or ())
    secret_parts = [value for value in (_plain(v) for v in hidden) if len(value) >= 4]
    texts, held = [], []

    def add(kind: str, file: str, line: int | None, name: str, raw: str) -> None:
        # The names are sent and shown too.
        if any(value in _plain(f"{file} {name}") for value in secret_parts) or MASK in f"{file} {name}" \
                or re.search(r"\d{3}", _DATE.sub(" ", f"{file} {name}")):  # "bot2.py" is an ordinary name
            held.append({"file": "(a file whose name holds something private)", "line": None, "why": STILL_THERE})
            return
        blocks, removed, why = _cleaned(file, raw, hidden, kind == "document")
        if why:
            held.append({"file": file, "line": line, "why": why})
            return
        texts.append({"id": text_id(kind, file, line, name), "kind": kind, "file": file, "line": line, "name": name,
                      "blocks": blocks, "removed": [{"why": w, "count": n} for w, n in removed.items()]})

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
    shown = [commit, [[t["id"], t["file"], t["blocks"]] for t in texts], fixed,
             [[p["name"], p["model"]] for p in providers]]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode("utf-8", "replace")).hexdigest()
