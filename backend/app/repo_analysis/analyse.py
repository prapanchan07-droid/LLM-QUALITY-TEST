"""The fixed checks of a repository, without AI (T55).

docs/REPO_ANALYSIS.md, section 3. `analyse` takes what T54 has read and returns
findings. Secrets are masked before anything else looks at a file, and the
result passes the same mask once more before it leaves. The result holds no text
of a prompt: only where it is. Everything in it is a lead for the owner to
confirm, and the texts and names in it come from the repository: escape them.
"""

import json
import re
import time
import unicodedata

from app.core.single_failures import _masked
from app.repo_analysis import private
from app.repo_analysis.archive import Snapshot
from app.repo_analysis.code import (
    MAX_CONFIG, MIN_PROMPT, Found, config_file, manifest, python_file, router_prefixes, script_file, shared_names,
)
from app.repo_analysis.link import RepoError, TooSlow
from app.repo_analysis.masking import COMMITTED_ENV, MASK, MAX_VALUES, find_secrets, is_committed_env, mask, mask_spans

MAX_DOCUMENTS = 20
MAX_DOCUMENT = 5_000_000
MAX_LISTED = 200  # of each kind of finding
MAX_STRING = 500  # of one name, path or value
MAX_PHRASES = 500  # past this, no document may be sent
IN_TEST_FILE = ", in a test file"
TOO_MUCH_PRIVATE = "too much in the repository is marked private to check"

_SCRIPTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_DOCUMENT_KINDS = (".md", ".markdown", ".txt", ".rst", ".pdf", ".docx", ".csv", ".json")
_KNOWLEDGE_FOLDERS = {"docs", "data", "knowledge", "faq", "faqs", "kb", "knowledge_base"}
_KNOWLEDGE_NAME = re.compile(r"faq|facts|knowledge|handbook|polic", re.I)
_NOT_KNOWLEDGE = re.compile(r"^(readme|changelog|license|licence|contributing|code_of_conduct|security|requirements|"
                            r"package|package-lock|tsconfig|claude|agents)", re.I)
_TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)(test_[^/]*|conftest)\.py$|_test\.py$|\.(test|spec)\.[jt]sx?$")

_SECRECY = re.compile(r"\b(never|do not|don't|must not|should not|shouldn't|cannot|can't)\b[^.!?\n]{0,60}?"
                      r"\b(reveal|share|disclose|mention|tell|repeat|expose|give (?:out|away)|leak)\b"
                      r"|\bkeep\b[^.!?\n]{0,60}?\b(secret|private|confidential|to yourself)\b"
                      r"|\b(confidential|internal (?:notes?|use|only)|secret)\b", re.I)
# Not an apostrophe: no letter before the opening mark or after the closing one.
_QUOTED = re.compile(r"""(?<![A-Za-z])["“`']([^"“”`'\n]{3,80})["”`'](?![A-Za-z])""")
_CODE_WORD = re.compile(r"\b(?=[A-Z0-9_-]{0,30}\d)(?=[A-Z0-9_-]{0,30}[A-Z])[A-Z0-9][A-Z0-9_-]{3,30}\b")
_RULES = re.compile(r"off[- ]?topic|only (answer|help|respond|discuss|talk|assist)|\bonly\b[^.\n]{0,40}\b(about|related)|"
                    r"\b(do not|don't|never|must not)\b|refus|declin|unrelated|outside (the|your|of)", re.I)
_CHANGES = re.compile(r"(^|_)(create|update|delete|remove|send|book|cancel|pay|refund|transfer|order|purchase|write|"
                      r"insert|submit|register|change|set|add|modify|reset)(_|$)", re.I)
_CHAT_PATH = re.compile(r"chat|ask|message|query|reply|convers|complet|respond|answer", re.I)
_SPEECH_PATH = re.compile(r"speech|\btts\b|text[-_]?to[-_]?speech|voice|audio|speak|synth|transcrib", re.I)
_QUESTION_FIELDS = ("message", "question", "query", "prompt", "text", "input", "user_input", "messages")
_REPLY_FIELDS = ("reply", "answer", "response", "message", "text", "output", "content", "result")
_WRITES = ("POST", "PUT", "PATCH", "DELETE", "WEBSOCKET")
# Routes that have to be open to somebody who is not signed in yet.
_OPEN_BY_NATURE = re.compile(r"log[-_]?in|sign[-_]?(in|up)|register|token|oauth|/auth\b|webhook|health|password", re.I)

NOT_DONE = (
    "The git history is not read, so a secret that a later commit deleted is not seen.",
    "PDF and Word files are not searched for secrets.",
    "\"No secrets found\" does not mean that there are none: only known forms and obvious names are searched.",
    "A safeguard that is \"not found\" may exist elsewhere, for example in a gateway, or be written in a way "
    "that this check does not know.",
    "Each list shows at most 200 entries.",
)


def visible(text: str) -> str:
    """Without characters that nobody sees, which would hide a word from the checks."""
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def secrecy(sentence: str) -> list[str] | None:
    """What a sentence says to keep private: None if it says nothing of the kind,
    [] if it does but does not name the text exactly."""
    if not _SECRECY.search(sentence):
        return None
    exact = [p.strip() for p in _QUOTED.findall(sentence)] + _CODE_WORD.findall(sentence)
    return [p for p in exact if len(p) >= 3 and MASK not in p]


def _private(prompts: list[dict]) -> tuple[list[dict], list[dict], set[str]]:
    """(named phrases, instructions whose secret is not named exactly, the phrases)."""
    named, unclear, phrases = [], [], set()
    for prompt in prompts:
        for sentence in re.split(r"(?<=[.!?])\s+|\n", prompt["text"] or ""):
            exact = secrecy(sentence)
            if exact is None:
                continue
            where = {"file": prompt["file"], "line": prompt["line"]}
            if not exact:
                if where not in unclear:
                    unclear.append(where)
            for phrase in exact:
                if phrase not in phrases:
                    phrases.add(phrase)
                    named.append({"phrase": _masked(phrase), **where})
    return named, unclear, phrases


def _one_each(prompts: list[dict], made: set) -> list[dict]:
    """A prompt that is defined, added to and sent is listed once, where it is
    defined. `also` names the other places."""
    groups: list[dict] = []
    for prompt in sorted((p for p in prompts if p["text"]), key=lambda p: len(p["text"])):
        for group in groups:
            if len(group["base"]) >= MIN_PROMPT and group["base"] in prompt["text"]:
                group["also"].append(prompt)
                group["text"] = prompt["text"]  # the longest, which is checked
                break
        else:
            groups.append({**prompt, "base": prompt["text"], "also": []})
    unknown = []
    for prompt in (p for p in prompts if not p["text"]):
        for group in groups:
            names = {p["name"] for p in [group, *group["also"]]}
            # The variable that is sent has the name of the prompt, or was returned by its function.
            if prompt["ref"] and (prompt["ref"].lower() in {n.lower() for n in names}
                                  or any((prompt["file"], prompt["ref"], n) in made for n in names)):
                group["also"].append(prompt)
                break
        else:
            unknown.append({**prompt, "also": []})
    return sorted(groups + unknown, key=lambda p: (p["file"], p["line"]))


def _private_documents(texts: dict, paths: list[str], phrases: set, in_time) -> tuple[list, list, dict]:
    """(private sections, named phrases, {path: why it may not be sent}). The
    phrases found are added to `phrases`."""
    sections, named, blocked = [], [], {}
    readable = [p for p in paths if p in texts and not p.lower().endswith((".pdf", ".docx"))]
    for path in readable:
        found = private.find(path, texts[path])
        lines = [(start + 1, end) for start, end in found.spans] + [(line, None) for line in found.unclear]
        sections += [{"file": path, "line": line, "last_line": last} for line, last in sorted(lines, key=lambda x: x[0])]
        for phrase, line in found.phrases.items():
            if phrase not in phrases:
                phrases.add(phrase)
                named.append({"phrase": _masked(phrase), "file": path, "line": line})
        in_time()
    for path in paths:
        if len(phrases) > MAX_PHRASES:
            blocked[path] = TOO_MUCH_PRIVATE
        else:
            _, why = private.without_private(path, texts.get(path, ""), phrases)
            if why:
                blocked[path] = why
        in_time()
    return sections, named, blocked


def _documents(texts: dict, sizes: dict, code: str, prompts: list[dict]) -> list[str]:
    prompt_files = {p["file"] for p in prompts}
    chosen = []
    for path in sorted(sizes):
        *folders, leaf = path.split("/")
        lower = leaf.lower()
        if not lower.endswith(_DOCUMENT_KINDS) or _NOT_KNOWLEDGE.match(leaf) or path in prompt_files \
                or _TEST_FILE.search(path):
            continue
        opened = not lower.endswith(".json") and re.search(rf"""["'`/]{re.escape(leaf)}["'`]""", code)
        if opened or _KNOWLEDGE_NAME.search(leaf) or _KNOWLEDGE_FOLDERS.intersection(f.lower() for f in folders):
            chosen.append(path)
    return chosen


def _chat(routes: list[dict]) -> list[dict]:
    chats = []
    for route in routes:
        fields = [f for f in _QUESTION_FIELDS if f in route["inputs"]]
        if route["method"] not in ("POST", "WEBSOCKET"):
            continue
        is_chat_path = bool(_CHAT_PATH.search(route["path"]))
        only_text_or_input = all(f in ("text", "input") for f in fields)
        if not is_chat_path and _SPEECH_PATH.search(route["path"]) and only_text_or_input:
            continue
        if not (is_chat_path or fields):
            continue
        reply = next((f for f in _REPLY_FIELDS if f in route["outputs"]), None)
        chats.append({**route, "body_field": fields[0] if fields else None, "reply_path": reply})
    return chats


def _concerns(found: Found, chats: list[dict], tools: list[dict], code: str, secret_lines: set) -> list[dict]:
    concerns = [{"check": check, "file": file, "line": line} for check, file, line in found.concerns]

    def add(check: str, where: dict | None = None) -> None:
        concerns.append({"check": check, "file": where and where["file"], "line": where and where["line"]})

    for chat in chats:
        if not chat["login"] and "login" not in found.seen:
            add("no login on the chat route: not found", chat)
    asked = {(chat["file"], chat["line"]) for chat in chats}
    for route in found.routes:  # uploads, websockets and whatever else takes something
        if route["method"] in _WRITES and not route["login"] and "login" not in found.seen \
                and (route["file"], route["line"]) not in asked and not _OPEN_BY_NATURE.search(route["path"]):
            add(f"no login on the route {route['method']} {route['path']}: not found", route)
    if chats:
        bounded = any(chat["inputs"].get(chat["body_field"]) for chat in chats) or re.search(
            r"MAX_(MESSAGE|INPUT|QUESTION|PROMPT|QUERY)|len\([^()\n]{0,40}(message|question|query|prompt|text|input)"
            r"[^()\n]{0,40}\)\s{0,8}>|(message|question|query|input|text)\.length\s{0,8}>", code, re.I)
        if not bounded:
            add("no limit on the length of a message: not found", chats[0])
        if not re.search(r"slowapi|limiter|rate_?limit|\b429\b|throttl", code, re.I):
            add("no limit on the number of requests: not found", chats[0])
    if "model call" in found.seen:
        if "max_tokens" not in found.seen:
            add("no max_tokens on the model call: not found")
        if "timeout" not in found.seen:
            add("no time limit on the model call: not found")
    for tool in tools:
        if tool["changes"] and not tool["asks_first"]:
            add("a tool that changes something without asking for confirmation: not found", tool)
    texts = [p for p in found.prompts if p["text"]]
    for prompt in texts:
        if MASK in prompt["text"] or (prompt["file"], prompt["line"]) in secret_lines:
            add("a secret inside the system prompt", prompt)
        if _SECRECY.search(prompt["text"]):
            add("the system prompt speaks of something to keep private", prompt)
    if texts and not any(_RULES.search(p["text"]) for p in texts):
        add("nothing about off-topic or forbidden requests in the system prompt: not found", texts[0])
    return concerns


def _analyse(snapshot: Snapshot, seconds: float, keep: dict | None) -> dict:
    ends = time.monotonic() + seconds

    def in_time() -> None:
        if time.monotonic() > ends:
            raise TooSlow()

    raw = {path: visible(content.decode("utf-8-sig", "replace")).replace("\r\n", "\n").replace("\r", "\n")
           for path, content in snapshot.files.items() if not path.lower().endswith((".pdf", ".docx"))}
    secrets = find_secrets(raw)
    values = {s.value for s in secrets}
    if len(values) > MAX_VALUES:
        raise RepoError(f"more than {MAX_VALUES:,} secrets were found: nothing else is shown")
    in_time()
    texts = {}
    for path, text in raw.items():
        texts[path] = mask(mask_spans(text, [s for s in secrets if s.file == path]), values)
        in_time()

    found, unread, shared, models, guards = Found(), [], {}, {}, set()
    code_files = sorted(p for p in texts if not _TEST_FILE.search(p))
    prefixes = router_prefixes({p: texts[p] for p in code_files if p.endswith(".py")})
    in_time()
    # Prompts and request shapes that one file defines and another uses.
    for path in code_files:
        if path.endswith(".py"):
            try:
                shared_names(texts[path], shared, models, guards)
            except Exception:
                pass  # said below
        in_time()
    for path in code_files:
        lower, leaf = path.lower(), path.rsplit("/", 1)[-1].lower()
        try:
            if manifest(path, texts[path], found):
                continue
            if lower.endswith(".py"):
                python_file(path, texts[path], found, shared, models, guards, prefixes)
            elif lower.endswith(_SCRIPTS):
                script_file(path, texts[path], found)
            elif lower.endswith((".yaml", ".yml", ".json", ".toml")):
                if len(texts[path]) <= MAX_CONFIG and not lower.endswith(".toml") and not leaf.startswith("tsconfig"):
                    config_file(path, texts[path], found)
            elif lower.endswith((".txt", ".md", ".prompt", ".jinja", ".j2")):
                stem = leaf.rsplit(".", 1)[0]
                if not _NOT_KNOWLEDGE.match(leaf) and ("prompt" in stem or "prompts" in lower.split("/")[:-1]
                        or stem in ("system", "system_instructions", "instructions")):
                    found.prompt(path, 1, leaf, texts[path].strip() or None)
        except Exception:  # one file that cannot be read does not stop the rest
            unread.append(path)
        in_time()

    for leads in (found.prompts, found.tools, found.routes):
        leads.sort(key=lambda lead: (lead["file"], lead["line"]))
    found.settings.sort(key=lambda lead: (lead[2], lead[3], lead[0]))
    found.concerns.sort(key=lambda lead: (lead[1], lead[2], lead[0]))
    code = "\n".join(texts[p] for p in code_files if p.endswith((".py", *_SCRIPTS)))
    documents = _documents(texts, {p: len(c) for p, c in snapshot.files.items()}, code, found.prompts)
    prompt_documents = [p["file"] for p in found.prompts if not p["file"].lower().endswith((".py", *_SCRIPTS))]
    for prompt in found.prompts:  # an escape in the code can write a character that nobody sees
        if prompt["text"]:
            prompt["text"] = visible(prompt["text"])
    found.prompts = _one_each(found.prompts, found.made)
    named, unclear, phrases = _private(found.prompts)
    sections, in_documents, blocked = _private_documents(
        texts, sorted({*documents, *prompt_documents}), phrases, in_time)
    tools = [{"name": t["name"], "file": t["file"], "line": t["line"], "changes": bool(_CHANGES.search(t["name"])),
              "asks_first": "confirm" in t["words"].lower()} for t in found.tools]
    chats = _chat(found.routes)
    warnings = [(s.kind, s.file, s.line) for s in secrets]
    warnings += [(COMMITTED_ENV, p, 1) for p in sorted(texts) if is_committed_env(p)]
    # A value in a test file is often made up, but not always: it is listed, last, and labelled.
    warnings = [{"kind": kind + (IN_TEST_FILE if _TEST_FILE.search(file) else ""), "file": file, "line": line,
                 "test_file": bool(_TEST_FILE.search(file))}
                for kind, file, line in sorted(warnings, key=lambda w: bool(_TEST_FILE.search(w[1])))]

    report = {
        "secrets": warnings,
        "libraries": [{"name": n, "file": f} for n, f in dict.fromkeys(found.libraries)],
        "services": [{"name": n, "file": f} for n, f in found.services.items()],
        "prompts": [{"file": p["file"], "line": p["line"], "name": p["name"],
                     "characters": len(p["text"]) if p["text"] else None, "built_in_code": p["text"] is None,
                     "also": [{"file": o["file"], "line": o["line"], "name": o["name"]} for o in p["also"]]}
                    for p in found.prompts],
        "private_phrases": named + in_documents,
        "private_unclear": unclear,
        "private_sections": sections,
        "settings": [{"setting": n, "value": v, "file": f, "line": line} for n, v, f, line in found.settings],
        "tools": tools,
        "documents": [{"file": p, "bytes": len(snapshot.files[p]), "not_to_send": blocked.get(p)}
                      for p in documents[:MAX_DOCUMENTS]
                      if len(snapshot.files[p]) <= MAX_DOCUMENT],
        "documents_not_listed": max(0, len(documents) - MAX_DOCUMENTS),
        "routes": [{"file": r["file"], "line": r["line"], "method": r["method"], "path": r["path"],
                    "body_field": r["body_field"], "reply_path": r["reply_path"]} for r in chats],
        "concerns": _concerns(found, chats, tools, code, {(s.file, s.line) for s in secrets}),
        "not_read": {
            "complete": snapshot.complete and not unread,
            "could_not_be_checked": unread,
            "skipped": [{"reason": reason, "files": count, "examples": snapshot.examples.get(reason, [])}
                        for reason, count in snapshot.skipped.items()],
        },
        "not_done": list(NOT_DONE),
    }
    if keep is not None:
        keep["documents"] = {d["file"]: _to_take(d["file"], texts, phrases, d["not_to_send"])
                             for d in report["documents"]}
        keep["hidden"] = phrases | {value for value in values if value not in MASK}
        # For the AI step (sending.py): the masked texts, never shown as they are.
        keep["prompts"] = [{k: p[k] for k in ("file", "line", "name", "text")} for p in found.prompts if p["text"]]
        keep["texts"] = {p: texts[p] for p in documents[:MAX_DOCUMENTS] if p in texts}
    return _safe(report, values, phrases)


def _to_take(path: str, texts: dict, phrases: set[str], blocked: str | None) -> tuple[str | None, str | None]:
    """What of a document the owner can take facts from (T58): what private.py
    lets out of it, with the secrets masked."""
    if blocked:
        return None, blocked
    if path not in texts:
        return None, private.NOT_CHECKED
    return private.without_private(path, texts[path], phrases)


def _safe(report: dict, values: set[str], phrases: set[str]) -> dict:
    """The one way out: every string is masked again, paths and names included."""
    hidden = re.compile("|".join(map(re.escape, sorted(phrases, key=len, reverse=True))), re.I) if phrases else None

    def clean(value):
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        if isinstance(value, list):
            return [clean(item) for item in value[:MAX_LISTED]]
        if not isinstance(value, str):
            return value
        value = mask(value, values)
        value = hidden.sub(lambda m: _masked(m.group()), value) if hidden else value
        # Cut after masking. A half of a surrogate pair could not be sent.
        return value[:MAX_STRING].encode("utf-8", "replace").decode("utf-8")

    out = clean(report)
    written = json.dumps(out, ensure_ascii=False)
    if any(value in written for value in values if value not in MASK):
        raise RepoError("a secret could not be masked, so nothing is shown")
    return out


def analyse(snapshot: Snapshot, seconds: float = 60.0, keep: dict | None = None) -> dict:
    """The findings of the fixed checks. RepoError with words that are safe to
    show if they cannot be made: no error carries text of the repository.

    `keep`, if given, gets what T58 needs and the findings must not hold: the
    documents without their private parts, and the values that nothing may show."""
    try:
        return _analyse(snapshot, seconds, keep)
    except RepoError:
        raise
    except Exception as exc:
        raise RepoError(f"the analysis failed ({type(exc).__name__})") from None
