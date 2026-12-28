"""What of a repository may be sent to an AI (T59).

docs/REPO_ANALYSIS.md, section 4. Fixed rules only: no AI is asked about what may
be sent to an AI. `outgoing` gives every text exactly as it would be sent, after
the removals, and says what was removed or held back and why. A text is held
back as a whole when the rules cannot be sure of it, so this gives less than it
could on purpose.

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

# Words that English uses all the time, or in instructions, and that few other languages share.
_ENGLISH = frozenset("""the of and to is are you your for with not this that be can if we our it from will at by when
how what they their have has never only please any all about which must should answer reply use give ask help keep
say users questions put write make show explain include avoid format return provide check code block blocks
short brief clear simple language response responses when then them these each more most also but""".split())
_PROSE = 6  # words: a shorter line, a heading or a row of a table says too little to tell its language


def _plain(value: str) -> str:
    return "".join(value.split()).casefold()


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
            if holds(sentence):
                removed[HIDDEN] += 1
            elif named is not None:
                removed[KEEP_PRIVATE] += 1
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
        if any(value in _plain(f"{file} {name}") for value in secret_parts) or MASK in f"{file} {name}":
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
