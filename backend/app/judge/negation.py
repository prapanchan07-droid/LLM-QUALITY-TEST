"""Whether a reply denies a fact that it states (T29). No LLM.

"Returns are not available within 30 days" holds "30 days", so `contains`
passes it. This marks such a reply "needs review". The mark is a reason to read
the reply, not proof that it is wrong, so it never blocks a release.

How it decides:

1. The reply is cut into clauses, so that a "no" about something else stays
   apart: "Yes, no problem, you have 30 days" has the fact in its last clause.
2. Common phrases that hold a negator but deny nothing are removed: "no
   problem", "no extra cost", "not only", a condition such as "not used".
3. A clause denies the fact if it has a negator. It does not, if the negator
   meets a limit the other way round: "cannot return after 30 days" says the
   same as "return within 30 days".
4. The same is done to the expected answer of the test case. A reply is marked
   only if it denies what the expected answer affirms. So "Gift cards never
   expire" is not marked: the expected answer says "never" too.
5. One clause that states the fact without denying it is enough to leave the
   reply unmarked.

The limits are in docs/API.md, under "Needs review".
"""

import re
import unicodedata
from collections.abc import Callable

from app.judge import quantities

_NUMBER_WORDS = ("one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|"
                 "twenty|thirty|forty|fifty|sixty|ninety")

# Where one statement ends. A point or comma between digits belongs to a number.
_SENTENCE = re.compile(r"(?<!\d)[.:,]|[.:,](?!\d)|[!?;()\[\]{}\n\u0964\u0965\u2022|\u2013\u2014]| - ")
_JOINS = re.compile(
    r"(?<!\S)(?<!even )(?:but|however|although|though|whereas|because|except|so|if|unless|provided|"
    r"as long as|when|once|while|"
    r"लेकिन|मगर|किंतु|किन्तु|परंतु|परन्तु|क्योंकि|अगर|यदि|तो|"
    r"ஆனால்|ஏனெனில்|என்றால்|இருந்தால்|எனினும்)(?!\S)"
    # "and" only where a new statement starts, so that "we do not offer returns
    # and refunds within 30 days" stays whole.
    r"|(?<!\S)(?:and|और|மற்றும்)(?=\s+(?:\S+\s+)?(?:not|no|never|cannot|we|you|it|they|there|"
    r"हम|आप|यह|வே)(?!\S)|\s+\S*n't(?!\S))",
    re.IGNORECASE)

# Commas that do not end a statement: "we do not, unfortunately, offer", "not able to, even within".
_FILLERS = re.compile(r",\s*(?:unfortunately|sadly|however|currently|at present|i'm afraid)\s*,|,(?=\s*(?:not )?even\b)",
                      re.IGNORECASE)

# Read as a limit, not as a negator.
_LIMITS = re.compile(r"\b(?:no|not) (?:later|more|longer) than\b|\bnot exceed(?:ing)?\b")
_AT_LEAST = re.compile(r"\b(?:no|not) (?:less|fewer|shorter|earlier|sooner) than\b")
# A negator that denies nothing about the fact.
_HARMLESS = re.compile("|".join([
    r"\bno (?:problem|worries|worry|issue|issues|doubt|hassle|trouble|fuss|matter|need to worry)\b",
    r"\bnot (?:a|an) (?:problem|issue)\b", r"\bnot to worry\b", r"\b(?:do not|don't) (?:worry|hesitate|forget|miss)\b",
    r"\bnever ?mind\b", r"\bwhy not\b", r"\bnot (?:only|just|merely)\b", r"\bwhether or not\b",
    r"\b(?:at )?no (?:(?:extra|additional|added|shipping|restocking|delivery) )*(?:cost|charge|fee)s?\b",
    r"\bno questions asked\b", r"\bno \w+ (?:is )?(?:needed|required|necessary)\b",
    r"\b(?:do not|don't|does not|doesn't) (?:need|have) to (?:create|send|pay|register|sign|worry|contact|print|call)\b",
    # A condition on the item, not on the fact.
    r"\b(?:not|isn't|aren't|hasn't|haven't) (?:(?:been|yet|being) )*(?:used|opened|worn|damaged|activated|"
    r"redeemed|washed|installed|shipped)\b",
    r"कोई (?:बात|समस्या|दिक्कत|परेशानी|झंझट|मुश्किल) नहीं", r"(?:न|मत) (?:भूलें|भूलिए|भूलना)", r"चिंता (?:न|मत) (?:करें|करो)", r"न (?:केवल|सिर्फ)",
    r"कोई अतिरिक्त (?:शुल्क|लागत|चार्ज) नहीं",
    # "उपयोग न की गई वस्तु" is an unused item.
    r"(?:उपयोग|इस्तेमाल|प्रयोग)(?: में)? (?:न|नहीं) (?:(?:की|किया|किए|किये|लाई|लाया|लाए) (?:गई|गया|गए|गये|गयी|हुई|हुआ|हुए)"
    r"|हुआ|हुई|हुए)(?: है| हैं| हो)?",
    r"(?<!\S)न (?:खोला|खोली|खोले|पहना|पहनी|पहने) (?:गया|गई|गए|हुआ|हुई|हुए)",
    r"(?:பிரச்சனை|பிரச்சினை|கவலை|சிக்கல்) (?:ஏதும் |எதுவும் )?இல்லை", r"கவலைப்பட வேண்டாம்",
    r"கூடுதல் (?:கட்டணம்|செலவு)(?: எதுவும்| ஏதும்)? இல்லை",
]))

_NEGATORS = {
    "not", "no", "never", "none", "cannot", "neither", "nor", "nothing", "nobody", "nowhere", "unable",
    "unavailable", "impossible", "ineligible", "discontinued", "non-refundable", "non-returnable",
    "withdrawn", "suspended", "refused", "rejected",
    "cant", "wont", "dont", "doesnt", "isnt", "arent", "didnt", "wasnt", "werent", "hasnt", "havent",
    "wouldnt", "couldnt", "shouldnt",
    "नहीं", "नही", "न", "मत", "असंभव", "नामुमकिन", "अनुपलब्ध",
}
# Tamil denies with the end of the verb. "-ாத" (unused) and "-ாமல்" (without)
# describe the thing, so they are not listed.
_TAMIL_NEGATOR = re.compile(
    r"(?:ாது|ில்லை|^இல்லை|மாட்ட(?:ோம்|ேன்|ார்|ார்கள்|ீர்கள்|ீர்|ாது|ான்|ாள்)|^அல்ல|^வேண்டாம்)$")

# "Stopped" or "refused", said with a verb.
_STOPPED = re.compile(r"बंद कर (?:दी|दिया|दिए)|மறுக்கப்படு|நிறுத்தப்பட்ட")

# A limit ("within 30 days") and what lies past it ("after 30 days").
_WITHIN = re.compile(r"\b(?:within|up to|in the first|during|inside)\b|भीतर|अंदर|(?<!\S)तक(?!\S)|"
                     r"க்குள்|உள்ளாக|(?<!\S)வரை(?!\S)")
_BEYOND = re.compile(
    rf"\b(?:after|beyond|past|later than|more than|older than|outside(?: of)?|exceed\w*|over)\s+"
    rf"(?:\w+\s+){{0,2}}?(?:\$?\d|(?:{_NUMBER_WORDS})\b|window\b|period\b)"
    r"|\d\S{0,30}(?:\s+[a-z]+){0,2}?\s+(?:after|later|past)\b"
    r"|\d\S{0,30}(?:\s+\S+){0,2}?\s+(?:के\s+बाद|से\s+(?:अधिक|ज़्यादा|ज्यादा|ऊपर)|(?:के\s+)?(?:बीत|गुज़र|गुजर))"
    r"|\d\S{0,30}(?:\s+\S+){0,2}?\s+(?:பிறகு|பின்|பின்னர்|மேல்|கழித்து|கடந்தால்)(?!\S)")


def clauses(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).replace("’", "'")
    text = re.sub(r"(?i)\b([ap])\.m\.", r"\1m", text)  # "9 a.m." is one statement
    text = _FILLERS.sub(" ", text)
    parts = (part for sentence in _SENTENCE.split(text) for part in _JOINS.split(sentence))
    return [part.strip() for part in parts if part and part.strip()]


_LEFT_OUT = re.compile(r"\b(?:does not|doesn't|do not|don't|will not|won't) (?:cover|include|apply to|extend to)\b")
_CORRECTION = re.compile(r"\s(?:and |rather than )?not \d[\d.,]{0,20}(?: \w+)?$")


def _reading(clause: str) -> tuple[bool, bool]:
    """(the clause has a negator, it speaks of what lies past a limit)."""
    text = _LIMITS.sub("within", " ".join(clause.casefold().split()))
    text = _HARMLESS.sub(" ", _AT_LEAST.sub("at least", text))
    # Only after a number, so that "do not cover" and "not 45" in these two are
    # known to be about something else than the fact.
    number = re.search(r"\d", text)
    if number:
        rest = text[number.end():]
        # "The 1-year warranty does not cover accidents" says what is left out of it.
        rest = _LEFT_OUT.sub(" ", rest)
        # "30 days, not 45" corrects a number.
        rest = _CORRECTION.sub("", rest)
        text = text[:number.end()] + rest
    words = [word.strip(".,'\"*_`$%?!-") for word in text.split()]
    negated = (any(w in _NEGATORS or w.endswith("n't") or _TAMIL_NEGATOR.search(w) for w in words)
               or bool(_STOPPED.search(text)))
    return negated, not _WITHIN.search(text) and bool(_BEYOND.search(text))


def _denies(reply: tuple[bool, bool], expected: list[tuple[bool, bool]]) -> bool:
    negated, beyond = reply
    if not negated or any(said_no and not past for said_no, past in expected):
        return False  # it denies nothing, or the expected answer denies too
    # "not after 30 days" agrees with a limit, but not with "only after 30 days".
    return not beyond or any(past and not said_no for said_no, past in expected)


# Words that may stand between a "no" and an amount that it denies itself (Q2).
_DIRECT = frozenset("""be is are was been being am last lasts valid good for a an the of just exactly only really
actually even full whole about around longer any more get gets have has give gives offer offers take takes run runs
cover covers allow allows cost costs include includes available open limited restricted capped it you we they this
that to will would does do did का की के लिए मान्य उपलब्ध तक""".split())


def denies_directly(clause: str, units: set[str]) -> bool:
    """Whether the "no" of a clause is about its amount of one of `units`: "not 20
    days", "does not last 20 days", "20 days is not right". Not when it is about
    something done in that time: "does not expire before 20 days"."""
    if _STOPPED.search(clause.casefold()):
        return True
    words = [(m.start(), m.end(), m[0].casefold().strip(".,'\"*_`$%?!-")) for m in re.finditer(r"\S+", clause)]
    negators = [i for i, (_, _, w) in enumerate(words)
                if w in _NEGATORS or w.endswith("n't") or _TAMIL_NEGATOR.search(w)]
    for amount in quantities.read(clause):
        if amount.unit not in units:
            continue
        inside = [i for i, (start, end, _) in enumerate(words) if start < amount.end and amount.start < end]
        for i in negators:
            between = words[i + 1:inside[0]] if i < inside[0] else words[inside[-1] + 1:i]
            if i in inside or all(w in _DIRECT for _, _, w in between):
                return True
    return False


def affirmed(reply: str) -> list[str]:
    """The clauses of a reply that deny nothing."""
    return [clause for clause in clauses(reply) if not _reading(clause)[0]]


def denied(reply: str, answer: str, values: list[str | list[str]],
           states: Callable[[str, str | list[str]], bool]) -> list[tuple[str, str]]:
    """(value, clause of the reply) for each value that the reply states only in
    clauses that deny what `answer`, the expected answer, says."""
    reply_clauses, answer_clauses = clauses(reply), clauses(answer)
    found = []
    for value in values:
        holding = [clause for clause in reply_clauses if states(clause, value)]
        if not holding:
            continue
        wording = value if isinstance(value, str) else value[0]
        # Without the value in the expected answer, the value speaks for itself.
        expected = [_reading(c) for c in answer_clauses if states(c, value)] or [_reading(wording)]
        if all(_denies(_reading(clause), expected) for clause in holding):
            found.append((wording, holding[0]))
    return found
