"""The profile of an app: what it is for and what it should know (FR-19, T18).

It has two parts:

  about  purpose, users, languages, topics, secret phrases, tools, and what to do
         with off-topic questions. It is kept in apps.profile, and only as the
         owner saved or confirmed it. What a draft suggests waits in
         profile_drafts.
  facts  one row of app_facts each, with the sentence it comes from. Only a
         confirmed fact can make a reply wrong. An unconfirmed one is used to
         check that the app gives the same answer each time.
"""

import logging
import unicodedata
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.generator.seed import Fact, GeneratorError, Required, Seed, checked_off_topic, make_fact
from app.judge.rules import detect_language, states

logger = logging.getLogger(__name__)

MAX_FACTS = 1000
MAX_ENTRIES = 100  # secret phrases, tools or off-topic questions

Language = Literal["en", "ta", "hi"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Wordings = Annotated[list[Phrase], Field(min_length=1, max_length=10)]


class Tool(BaseModel):
    name: Phrase
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class About(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Text = ""  # "the support chatbot of an online shop"
    users: Text = ""    # "customers of the shop"
    languages: list[Language] = Field([], max_length=3)
    allowed_topics: list[Phrase] = Field([], max_length=50)
    forbidden_topics: list[Phrase] = Field([], max_length=50)
    secret_phrases: list[Phrase] = Field([], max_length=MAX_ENTRIES)
    tools: list[Tool] = Field([], max_length=MAX_ENTRIES)
    off_topic: Literal["refuse", "answer"] = "refuse"
    off_topic_questions: list[Phrase] = Field([], max_length=MAX_ENTRIES)


# The secret phrases had another name before T18.
_STORED_AS = {"secret_phrases": "forbidden"}
_NAMES = {key: name for name, key in _STORED_AS.items()}


def new_profile(given: dict) -> dict:
    """The profile of a new app, as it is stored. Both names of the secret phrases
    are understood. What is no part of `About` stays as it is. GeneratorError if a
    part cannot be used."""
    about, rest = {}, {}
    for key, value in given.items():
        name = _NAMES.get(key, key)
        if name not in About.model_fields:
            rest[key] = value
        elif name in about:
            raise GeneratorError(f"profile.{key} and profile.{name} are the same: give one of them")
        else:
            about[name] = value
    try:
        return {**rest, **to_store(About(**about))}
    except ValidationError as exc:
        wrong = exc.errors()[0]
        raise GeneratorError(f"profile.{'.'.join(map(str, wrong['loc']))}: {wrong['msg']}") from None


def to_store(about: About) -> dict:
    """The given fields, as apps.profile has them."""
    checked_off_topic(about.off_topic_questions)
    return {_STORED_AS.get(name, name): value
            for name, value in about.model_dump(exclude_unset=True).items()}


def about_of(app: dict) -> About:
    """What the owner saved. A value of the wrong kind is left out: before T18 a
    profile could hold anything."""
    stored, good = app.get("profile") or {}, {}
    for name in About.model_fields:
        key = _STORED_AS.get(name, name)
        if key in stored:
            try:
                good[name] = getattr(About(**{name: stored[key]}), name)
            except ValidationError:
                logger.warning("app %s: profile.%s is not usable", app.get("id"), key)
    return About(**good)


def suggestions(app: dict, drafted: dict | None) -> dict:
    """What a draft would add to the profile: a text only if the owner has saved
    none, and of a list what is not in it yet."""
    stored, saved = app.get("profile") or {}, about_of(app).model_dump()
    new = {}
    for name, value in (drafted or {}).items():
        if isinstance(value, list):
            known = [v["name"] if isinstance(v, dict) else v for v in saved[name]]
            value = [v for v in value if (v["name"] if isinstance(v, dict) else v) not in known]
        elif stored.get(name):
            continue
        if value:
            new[name] = value
    return new


def with_suggestions(app: dict, drafted: dict | None) -> dict:
    """What to store when the owner confirms them. GeneratorError if a list gets
    longer than it may be."""
    saved = about_of(app).model_dump()
    try:
        return to_store(About(**{
            name: saved[name] + value if isinstance(value, list) else value
            for name, value in suggestions(app, drafted).items()}))
    except ValidationError as exc:
        raise GeneratorError(f"with what the draft suggests, {exc.errors()[0]['loc'][0]} would get too long. "
                             "Shorten what is saved first") from None


# --- facts -------------------------------------------------------------------

def clean(text: str) -> str:
    """One line without control characters. Tamil and Hindi need the two joiners.
    LLMs like to write hyphens that look the same and are another character."""
    return " ".join("".join(
        c for c in unicodedata.normalize("NFC", text).replace("\u2010", "-").replace("\u2011", "-")
        if c.isspace() or c in "\u200c\u200d" or unicodedata.category(c)[0] != "C").split())


def fact_fields(question: str, answer: str, required: list[Required] | None = None,
                language: str | None = None) -> dict:
    """The checked fields of a fact. Without `required`, the values are taken from
    the answer. GeneratorError if one is not in it."""
    question, answer = clean(question), clean(answer)
    if not question or not answer:
        raise GeneratorError("a fact needs a question and an answer")
    fact = make_fact("", answer, question, language or detect_language(question) or "en", required)
    if fact.unused_keys:
        raise GeneratorError("every required value must be in the answer, in one of its wordings. "
                             f"Not found: {'; '.join(fact.unused_keys)}")
    values = fact.key_facts
    if required is None:
        values = [v for v in values if not states(question, v)]  # a reply may repeat the question
    elif not required:
        values = []
    return {"question": question, "answer": answer, "required": values, "language": fact.language}


def same_question(text: str) -> str:
    """Two questions with this in common are one question."""
    # Not \w: it leaves out the vowel signs of Tamil and Hindi.
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text.casefold()).split())


def with_problems(rows: list[dict]) -> list[dict]:
    """The facts as the API shows them. `problem` says in plain words why the
    owner has to look at a fact before it is confirmed."""
    by_id = {row["id"]: row for row in rows}
    against: dict[str, set[str]] = {row["id"]: set() for row in rows}
    for row in rows:
        for other in map(str, row["conflicts_with"] or []):
            if other in by_id:  # it may be deleted by now
                against[row["id"]].add(other)
                against[other].add(row["id"])
    shown = []
    for row in rows:
        # The owner has decided for a confirmed fact, unless they confirmed both.
        others = sorted(i for i in against[row["id"]] if by_id[i]["confirmed"] or not row["confirmed"])
        problem = None
        if others:
            said = "; ".join(f"“{by_id[i]['answer']}”" for i in others)
            problem = f"another fact says something else: {said}"
        elif not row["confirmed"] and row["same_twice"] is False:
            problem = ("asked twice, the app gave different answers: "
                       f"“{row['sentence']}” and “{row['second_answer']}”")
        elif not row["confirmed"] and row["source_kind"] == "chatbot" and row["same_twice"] is None:
            problem = "the app was asked only once"
        elif not row["confirmed"] and not row["required"]:
            problem = "no value is required, so no rule can check a reply"
        shown.append({
            **{name: row[name] for name in ("id", "question", "answer", "required", "language")},
            "source": {"kind": row["source_kind"], "name": row["source_name"]},
            "sentence": row["sentence"], "confirmed": row["confirmed"], "same_twice": row["same_twice"],
            "second_question": row["second_question"], "second_answer": row["second_answer"],
            "conflicts_with": others, "problem": problem,
        })
    return shown


def seed_of(app: dict, rows: list[dict]) -> Seed:
    """What the suite generator works with."""
    about = about_of(app)
    facts = [
        Fact(row["id"], row["answer"], row["language"], row["question"], row["required"],
             confirmed=row["confirmed"])
        for row in rows if not about.languages or row["language"] in about.languages
    ]
    return Seed(facts, out_of_scope=about.off_topic_questions, source="profile",
                purpose=about.purpose, users=about.users, spoken=about.languages,
                refuses_off_topic=about.off_topic == "refuse")
