"""Learns about an app by talking to it, when there is no document (T18).

It asks what the app does and which languages it answers in. From the replies, an
LLM writes questions, takes at most one fact from each new reply, and writes the
next questions. Every fact is asked for a second time in other words: if the
second reply does not say the same, the fact is marked.

These facts are what the app says, right or wrong. Until the owner confirms one, it
only serves to check that the app gives the same answer each time.
"""

import asyncio
from collections.abc import Awaitable, Callable

from app.adapters.base import AdapterResponse, NotSent
from app.generator.documents import Piece, from_text
from app.generator.draft import (
    ABOUT, ABOUT_SCHEMA, FACT, REQUIRED, Draft, Known, Llm, checked, fact_row, find_contradictions, items,
    speaks_to_programs, stay, suggested, texts, without, without_repeats,
)
from app.generator.profile import About, clean, same_question
from app.generator.seed import LANGUAGES, GeneratorError, not_accepted
from app.judge.rules import classify_error, detect_language, states

MAX_MESSAGES = 30
PER_ROUND = 10  # new questions at a time: the later ones know more
MAX_REPLY_BYTES = 1200  # that the LLM reads. A Tamil letter has three
MAX_ASKED_BYTES = 4000  # of the questions that the LLM should not repeat
OPENERS = ("What can you help me with?", "Which languages can you answer in?")

_QUESTIONS = ("questions: {n} short questions that its users would ask, each for one fact with a clear answer, such as a "
              "time limit, a price, a time, a place, a contact or a condition. Spread them over everything that the "
              "replies name, in their words, and then over what users of such a chatbot usually ask")
_FIRST = f"""A chatbot was asked what it does and which languages it answers in. From its replies, give
{ABOUT}
- {_QUESTIONS}
Leave out what the replies do not say.
Replies:"""
_NEXT = f"""These are questions to a chatbot, with its replies. Give facts: for each reply that states a clear fact
- n: the number of the question
- answer: the fact in one sentence, only from this reply and in its language
- sentence: the sentence of the reply that says it, copied exactly
- {REQUIRED}
- question_again: the same question in other words and in the same language, with its key terms
Leave out replies that refuse, ask back or only list topics.
Also give {_QUESTIONS}. None that was asked already.{{more}}
Questions and replies:"""
_LANGUAGES = " Also give in_tamil and in_hindi: the question of the clearest fact, translated into Tamil and into Hindi."
_NEXT_SCHEMA = {"type": "object", "required": ["facts"], "properties": {
    "facts": {"type": "array", "items": {"type": "object", "properties": {
        "n": {"type": "integer"}, **{k: v for k, v in FACT.items() if k != "question"}, "question_again": {"type": "string"}}}},
    "questions": {"type": "array"}, "in_tamil": {"type": "string"}, "in_hindi": {"type": "string"}}}


class _Talk:
    """The messages to the app, at most `left`."""

    def __init__(self, send: Callable[[dict], Awaitable[AdapterResponse]], most: int):
        self._send, self.left, self.sent = send, most, 0
        self.stopped: str | None = None  # by the daily limit
        self.error: str | None = None    # the last one
        self.languages: set[str] = set()  # in which it answered a question in that language

    async def ask(self, question: str) -> str:
        """The reply without text that speaks to a program, or "" if there is none."""
        language = detect_language(question) or "en"
        self.left -= 1
        try:
            reply = await self._send({"message": question, "language": language})
        except NotSent as exc:
            self.stopped = str(exc)
            return ""
        self.sent += 1
        if reply.error:
            self.error = reply.error
            return ""
        if detect_language(reply.text) == language:
            self.languages.add(language)
        document, _ = without(from_text(None, reply.text, "chatbot"), speaks_to_programs)
        return "\n".join(document.blocks)


async def discover(send: Callable[[dict], Awaitable[AdapterResponse]], most: int, llm: Llm,
                   secrets: list[str], existing: list[dict] = ()) -> Draft:
    """At most `most` messages. GeneratorError if nothing can be learned, NotSent
    if the daily limit does not even allow the first question."""
    talk, draft = _Talk(send, most), Draft(replaces=[("chatbot", None)])
    replies = [await talk.ask(OPENERS[0])]  # alone: with a wrong key, nothing else is sent
    if talk.stopped:
        raise NotSent(talk.stopped)
    if classify_error(talk.error) in ("config_error", "rejected"):
        raise not_accepted(talk.error)
    replies.append(await talk.ask(OPENERS[1]))
    if not any(replies):
        raise GeneratorError(f"the app did not say what it does ({talk.error or 'its replies were empty'})")

    known_facts = stay(list(existing), draft)
    asked = dict.fromkeys(same_question(f[name] or "") for f in known_facts for name in ("question", "second_question"))
    asked |= dict.fromkeys(map(same_question, OPENERS))

    def fresh(found: list[str]) -> list[str]:
        new = [q for q in dict.fromkeys(found) if same_question(q) not in asked]
        return [q for q in new if detect_language(q)]

    data = await asyncio.to_thread(
        llm.ask, _FIRST.format(n=PER_ROUND + 2),
        [{"question": q, "reply": _start(r)} for q, r in zip(OPENERS, replies)],
        {"type": "object", "required": ["questions"], "properties": {**ABOUT_SCHEMA, "questions": {"type": "array"}}},
        effort="low")
    if data is None:
        raise GeneratorError(f"nothing was drafted: {llm.problem}. Try again later")
    draft.about = suggested(data)
    questions = fresh(texts(data, "questions"))
    known = Known(known_facts)
    waiting: list[tuple[dict, str]] = []  # facts to ask for once more, with the first reply
    translated = False
    while not talk.stopped:
        again, waiting = waiting[:talk.left], waiting[talk.left:]
        # A new question can bring a fact, which needs a second message.
        new = questions[:min(PER_ROUND, (talk.left - len(again)) // 2)]
        questions = questions[len(new):]
        if not again and not new:
            break
        asked |= dict.fromkeys(map(same_question, new))
        replies = await asyncio.gather(*(talk.ask(q) for q in [*(f["second_question"] for f, _ in again), *new]))
        for (fact, first), reply in zip(again, replies):
            if not reply:
                continue
            if _piece(reply).find(fact["sentence"]):
                # The second question was written for this answer, the first one was a guess.
                fact["question"], fact["second_question"] = fact["second_question"], fact["question"]
                fact["same_twice"], fact["second_answer"] = True, clean(first)[:500]
            else:
                fact["same_twice"] = all(states(reply, value) for value in fact["required"])
                fact["second_answer"] = clean(reply)[:500]
        answered = {n: (q, r) for n, (q, r) in enumerate(zip(new, replies[len(again):]), 1) if r}
        if not answered:
            continue
        data = await asyncio.to_thread(
            llm.ask, _NEXT.format(n=PER_ROUND + 2, more="" if translated else _LANGUAGES),
            {"replies": [{"n": n, "question": q, "reply": _start(r)} for n, (q, r) in answered.items()],
             "asked_already": sorted(_latest(asked))}, _NEXT_SCHEMA, effort="low")
        if data is None:
            draft.incomplete = llm.problem
            break
        for item in items(data, "facts"):
            question, reply = answered.pop(item.get("n"), (None, None))  # one fact for each reply
            if not question:
                continue
            fields, why = checked({**item, "question": question}, _piece(reply), secrets)
            if fields and not fields["required"]:
                fields, why = None, "it has no value that two answers could be compared by"
            if not fields:
                draft.drop({**item, "question": question}, why)
                continue
            fact = fact_row(fields)
            if not known.add(fact):
                continue  # asking for it again would only cost a message
            draft.facts.append(fact)
            other = clean(str(item.get("question_again") or ""))
            if same_question(other) not in asked and detect_language(other) == fact["language"]:
                fact["second_question"] = other
                asked[same_question(other)] = None
                waiting.append((fact, reply))
        found = texts(data, "questions")
        if not translated and draft.facts:
            translated = True
            found = [q for name, code in (("in_tamil", "ta"), ("in_hindi", "hi"))
                     if detect_language(q := clean(str(data.get(name) or ""))) == code] + found
        # Those written last know more about the app.
        questions = fresh([*found, *questions])

    draft.messages = talk.sent
    if talk.stopped:
        draft.incomplete = talk.stopped
    draft.about["languages"] = [code for code in LANGUAGES if code in talk.languages]
    draft.about = About(**{k: v for k, v in draft.about.items() if v}).model_dump(exclude_unset=True)
    others = stay(list(existing), draft)  # more than before if the draft is incomplete
    without_repeats(draft, others)
    if draft.facts:
        await asyncio.to_thread(find_contradictions, draft, others, llm)
    else:
        draft.warnings.append("no new fact was found in the replies of the app")
    return draft


def _start(reply: str) -> str:
    return reply.encode()[:MAX_REPLY_BYTES].decode(errors="ignore")


def _latest(questions: dict[str, None]) -> list[str]:
    """The last ones that fit: those of this draft, then those of the facts that stay."""
    kept, left = [], MAX_ASKED_BYTES
    for question in reversed(questions):
        left -= len(question.encode())
        if left < 0:
            break
        kept.append(question)
    return kept


def _piece(reply: str) -> Piece:
    document = from_text(None, reply, "chatbot")
    return Piece([(document, document.blocks)])
