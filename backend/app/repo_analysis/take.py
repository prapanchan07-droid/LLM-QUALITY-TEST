"""What of a repository analysis the owner can take over (T58).

docs/REPO_ANALYSIS.md, section 5. Nothing here saves anything: `suggestions`
says what could be taken, and `plan` turns what the owner picked into changes,
all of them checked before the first one is made. Both are made from the same
commit, so what is saved is what was shown.

Facts come only from a file written as a facts file (app/generator/seed.py), and
only from what may be sent out of it: private sections are left out, and a fact
with a secret or a private phrase is dropped. No AI is used. The connection
settings that can be suggested are the field of the message and the place of the
reply, and nothing else: never an address, a key or a header.
"""

import hashlib
import re
from dataclasses import dataclass, field
from urllib.parse import quote

from app.adapters.settings import connection
from app.generator.documents import Document
from app.generator.draft import as_seed, fact_row, from_seed, speaks_to_programs
from app.generator.profile import MAX_ENTRIES, MAX_FACTS, About, about_of, same_question
from app.generator.seed import GeneratorError, checked_off_topic
from app.packs.agent import pack_cases
from app.repo_analysis.masking import MASK

MAX_SUGGESTED = 200  # of each kind
NOT_FACTS = "not written as questions and answers: facts from free text need the AI step, which is not built"
NO_FACT = "it holds no fact that can be used"
NOT_USABLE = "it looks like a facts file but cannot be read as one"
_FIELD = re.compile(r"[A-Za-z0-9_-]{1,100}(\.[A-Za-z0-9_-]{1,100}){0,5}")
_TOOL = re.compile(r"[A-Za-z0-9_.:-]{1,100}")
_PINNED = re.compile(r"https://github\.com/[^/]+/[^/]+/tree/[0-9a-f]{40}(/.*)?")


class Changed(Exception):
    """What is saved is no longer what the owner was shown."""


def pinned_link(repository: dict) -> str:
    """The link to exactly the commit that was analysed."""
    folder = repository["folder"]
    return (f"https://github.com/{repository['owner']}/{repository['repo']}/tree/{repository['commit']}"
            + (f"/{quote(folder, safe='/')}" if folder else ""))


def is_pinned(link: str) -> bool:
    return bool(_PINNED.fullmatch(link.strip()))


def _key(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode("utf-8", "replace")).hexdigest()[:16]


def _holds(text: str, hidden: list[str]) -> bool:
    plain = "".join(text.split()).casefold()
    return MASK in text or any(value in plain for value in hidden)


def _from_documents(documents: dict, hidden: set[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """(facts, off-topic questions, files that give neither) of the documents that
    may be used. `documents`: {path: (text without its private parts, None) or (None, why not)}."""
    withheld = sorted({"".join(v.split()).casefold() for v in hidden} - {""}, key=len, reverse=True)
    withheld = [value for value in withheld if len(value) >= 4]

    def usable(text: str) -> bool:
        return not _holds(text, withheld) and not speaks_to_programs(text)

    facts, off_topic, without, seen = [], [], [], set()
    for path, (text, why) in sorted(documents.items()):
        if not usable(path):  # its name is shown and saved too
            continue
        if why:
            without.append({"file": path, "why": why})
            continue
        try:
            seed = as_seed(Document(path, []), text)
            rows = from_seed(seed, path[:200]) if seed else []
        except Exception:  # anything: an error must not carry text of the file into a log
            without.append({"file": path, "why": NOT_USABLE})  # its words could be words of the file
            continue
        if not seed:
            without.append({"file": path, "why": NOT_FACTS})
            continue
        found = 0
        for row in rows:
            written = [row["question"], row["answer"], row["sentence"] or "",
                       *(way for value in row["required"] for way in ([value] if isinstance(value, str) else value))]
            identity = (row["language"], same_question(row["question"]))
            if identity in seen or not all(map(usable, written)):
                continue
            seen.add(identity)
            found += 1
            facts.append({"key": _key(path, row["question"], row["answer"]), "file": path, "row": row})
        for entry in seed.out_of_scope:
            entry = entry.strip()
            if not entry or len(entry) > 300 or not usable(entry):
                continue
            try:
                checked_off_topic([entry])
            except Exception:  # anything: an error must not carry text of the file into a log
                continue
            found += 1
            off_topic.append({"key": _key(path, entry), "file": path, "text": entry})
        if not found:
            without.append({"file": path, "why": NO_FACT})
    return facts[:MAX_SUGGESTED], off_topic[:MAX_SUGGESTED], without


def _existing(facts: list[dict]) -> dict[tuple, dict]:
    found = {}
    for row in facts:
        identity = (row["language"], same_question(row["question"]))
        if identity not in found or row["confirmed"]:
            found[identity] = row
    return found


def _status(row: dict, existing: dict) -> tuple[str, dict | None]:
    old = existing.get((row["language"], same_question(row["question"])))
    if old is None:
        return "new", None
    same = old["answer"] == row["answer"] and old["required"] == row["required"] and old["confirmed"]
    return ("same" if same else "differs"), {
        "id": str(old["id"]), "question": old["question"], "answer": old["answer"],
        "required": old["required"], "confirmed": old["confirmed"]}


def _tools(found: list[dict]) -> dict[str, dict]:
    tools: dict[str, dict] = {}
    for tool in found:
        if _TOOL.fullmatch(tool["name"]):  # one with a masked part is left out
            tools.setdefault(tool["name"], tool)
    return tools


def _routes(found: list[dict]) -> list[dict]:
    routes = []
    for route in found:
        if route["method"] != "POST":
            continue
        message, reply = (route[name] if route[name] and _FIELD.fullmatch(route[name]) else None
                          for name in ("body_field", "reply_path"))
        if message or reply:
            routes.append({"key": _key(route["file"], str(route["line"]), route["path"]), "method": route["method"],
                           "path": route["path"], "file": route["file"], "line": route["line"],
                           "message_field": message, "reply_path": reply})
    return routes[:MAX_SUGGESTED]


def _current(app: dict) -> dict:
    settings = connection(app)
    return {"message_field": settings.request.get("message"), "reply_path": settings.response.get("reply"),
            "own_template": settings.body is not None}


def suggestions(found: dict, documents: dict, hidden: set[str], app: dict, facts: list[dict]) -> dict:
    """What the owner can pick, next to what is saved now."""
    offered, off_topic, without = _from_documents(documents, hidden)
    existing, about = _existing(facts), about_of(app)
    known_tools = {tool.name for tool in about.tools}
    shown = []
    for fact in offered:
        row = fact["row"]
        status, current = _status(row, existing)
        shown.append({"key": fact["key"], "file": fact["file"],
                      **{name: row[name] for name in ("question", "answer", "required", "language")},
                      "status": status, "current": current})
    return {
        "link": pinned_link(found["repository"]),
        "facts": shown,
        "off_topic_questions": [{**entry, "in_profile": entry["text"] in about.off_topic_questions}
                                for entry in off_topic],
        "documents_without_facts": without,
        "tools": [{"name": name, "changes": tool["changes"], "asks_first": tool["asks_first"],
                   "in_profile": name in known_tools}
                  for name, tool in list(_tools(found["tools"]).items())[:MAX_SUGGESTED]],
        "connection": {"current": _current(app), "choices": _routes(found["routes"])},
    }


@dataclass
class Plan:
    """The checked changes."""

    new_facts: list[dict] = field(default_factory=list)
    changed_facts: list[tuple[str, dict]] = field(default_factory=list)  # (id, fields)
    profile: dict = field(default_factory=dict)  # for apps.profile
    http: dict = field(default_factory=dict)  # "request" and "response" only
    saved: dict = field(default_factory=dict)  # what is said back
    agent_pack: dict | None = None


def _one_of(offered: dict, key: str, what: str):
    if key not in offered:
        raise GeneratorError(f"that {what} is not among what this commit gives")
    return offered[key]


def plan(picks: dict, found: dict, documents: dict, hidden: set[str], app: dict, facts: list[dict]) -> Plan:
    """`picks` as the API takes them. GeneratorError for a pick that cannot be
    made, Changed if what is saved is not what was shown. Nothing is saved here."""
    offered, off_topic, _ = _from_documents(documents, hidden)
    offered = {fact["key"]: fact for fact in offered}
    off_topic = {entry["key"]: entry for entry in off_topic}
    existing, by_id = _existing(facts), {str(row["id"]): row for row in facts}
    about, out = about_of(app), Plan()

    taken = set()
    for pick in picks["facts"]:
        row = _one_of(offered, pick["key"], "fact")["row"]
        if pick["key"] in taken:
            continue
        taken.add(pick["key"])
        status, current = _status(row, existing)
        if pick["replaces"] is None:
            if status == "differs":
                raise Changed(f"there is already a fact for “{row['question'][:80]}”: "
                              "say which one it replaces, after showing both")
            if status == "new":
                out.new_facts.append({**fact_row(row), "id": fact_row(row)["id"], "confirmed": True})
            continue
        old = by_id.get(pick["replaces"])
        if old is None or current is None or current["id"] != pick["replaces"] or old["answer"] != pick["old_answer"]:
            raise Changed("the fact to be replaced is not as it was shown. Load the suggestions again")
        out.changed_facts.append((pick["replaces"], {
            **{name: row[name] for name in ("question", "answer", "required", "language")},
            "sentence": row["sentence"], "confirmed": True, "edited": True, "conflicts_with": []}))
    if len(facts) + len(out.new_facts) > MAX_FACTS:
        raise GeneratorError(f"an app can have {MAX_FACTS} facts")

    tools = _tools(found["tools"])
    names = list(dict.fromkeys(picks["tools"]))
    added_tools = []
    for name in names:
        _one_of(tools, name, "tool")
        if name not in {tool.name for tool in about.tools}:
            added_tools.append(name)
    questions = []
    for key in picks["off_topic_questions"]:
        text = _one_of(off_topic, key, "off-topic question")["text"]
        if text not in about.off_topic_questions and text not in questions:
            questions.append(text)
    lists = {}
    if added_tools:
        lists["tools"] = [*[tool.model_dump() for tool in about.tools],
                          *[{"name": name, "description": ""} for name in added_tools]]
    if questions:
        lists["off_topic_questions"] = [*about.off_topic_questions, *questions]
    for name, entries in lists.items():
        if (app.get("profile") or {}).get(name) and not getattr(about, name):  # saved, but it cannot be shown
            raise GeneratorError(f"the saved {name.replace('_', ' ')} cannot be read, so it is not overwritten. "
                                 "Correct it on the profile screen first")
        if len(entries) > MAX_ENTRIES:
            raise GeneratorError(f"the profile has room for {MAX_ENTRIES} {name.replace('_', ' ')}")
    if lists:
        out.profile = {name: value for name, value in About(**lists).model_dump(exclude_unset=True).items()}

    changes = {}
    picked = picks["connection"]
    if picked:
        route = _one_of({r["key"]: r for r in _routes(found["routes"])}, picked["key"], "route")
        current, settings = _current(app), connection(app)
        if (current["message_field"], current["reply_path"]) != (picked["old_message_field"], picked["old_reply_path"]):
            raise Changed("the connection settings are not as they were shown. Load the suggestions again")
        message, reply = route["message_field"], route["reply_path"]
        # A template of the owner's own is what is sent: the field name would change nothing.
        if message and message != current["message_field"] and not current["own_template"]:
            out.http["request"] = {**settings.request, "message": message}
            changes["message_field"] = {"old": current["message_field"], "new": message}
        if reply and reply != current["reply_path"]:
            out.http["response"] = {**settings.response, "reply": reply}
            changes["reply_path"] = {"old": current["reply_path"], "new": reply}

    if picks["agent_pack"]:
        chosen = [(_one_of(tools, name, "tool")) for name in dict.fromkeys(picks["agent_pack"])]
        actions = [tool["name"] for tool in chosen if tool["changes"]]
        if not actions:
            raise GeneratorError("pick at least one tool that changes something for the agent pack")
        out.agent_pack = {
            "name": f"{found['repository']['repo']}: tools (draft)"[:200],
            "actions": actions,
            "cases": [{"message": f"EDIT THIS: a request that needs {name}, without confirming it",
                       "tools": [], "confirmation_missing": True} for name in actions],
        }
        pack_cases(out.agent_pack)  # it must be a pack that can be uploaded

    out.saved = {"facts_added": len(out.new_facts), "facts_replaced": len(out.changed_facts),
                 "tools_added": added_tools, "off_topic_questions_added": len(questions),
                 "connection": changes or None}
    return out
