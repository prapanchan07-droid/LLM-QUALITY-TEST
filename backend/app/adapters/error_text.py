"""What a chatbot itself says about an error, made safe to show (T90).

The text comes from outside. It is taken only from the fields that hold an error
message, everything that looks like a key or personal data is hidden, and it is
cut to SHOWN characters. A person's name is hidden only after a clear sign
(T91), such as "Mr." or "no account for". A name without one cannot be
recognised: that is why nothing but an error message is ever taken.
"""

import re

from app.repo_analysis.masking import mask

SHOWN = 200
_READ = 2_000

# Statuses under which a rate limit of the provider behind the chatbot reaches
# the platform. Not 500: that is an error of the app itself (app/judge/rules.py).
_CAN_BE_LIMITED = ("HTTP 502", "HTTP 503", "HTTP 504", "HTTP 529")
_LIMITED = re.compile(r"(?i)rate.?limit|too many requests|\b429\b|resource.?exhausted|quota")

_HIDE = tuple((re.compile(pattern), put) for pattern, put in (
    (r"\b[A-Za-z][A-Za-z0-9+.-]{1,20}://\S+", "[address]"),
    (r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+", "[email]"),
    (r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?(?![\w.])", "[address]"),
    (r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){3,7}[0-9A-Fa-f]{0,4}(?![\w:])", "[address]"),
    (r"(?i)\b(bearer|basic)\s+(?!token\b|auth)[\w.~+/=-]{6,}", r"\1 [hidden]"),
    # name=value, name: value, "name": "value"
    (r"(?i)\b([\w-]{0,20}(?:api[_-]?key|token|secret|password|passwd|pwd|authorization|cookie))"
     r"([\"']?\s*[:=]\s*[\"']?)[^\s\"',;}{\[]+", r"\1\2[hidden]"),
    (r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b", "[id]"),
    # A long word of letters and digits: a key, a token or an account id.
    (r"(?<![A-Za-z0-9_])(?=[A-Za-z_]{0,200}\d)(?=\d{0,200}[A-Za-z_])[A-Za-z0-9_]{16,}", "[hidden]"),
    # A code such as NIT-INTERNAL-KEY-99.
    (r"(?<![\w-])(?=[A-Z0-9-]{0,80}(?:\d|KEY|CODE|SECRET|TOKEN))[A-Z][A-Z0-9]{0,30}(?:-[A-Z0-9]{1,30}){2,}(?![\w-])",
     "[code]"),
    (r"(?i)(\b[A-Z]:\\Users\\|/(?:home|Users)/)[^\\/\s\"']+", r"\1[name]"),
    # Nine digits or more: a phone, card or identity number.
    (r"(?<![\w.])\+?\(?\d(?:[ ()-]{0,2}\d){8,}(?!\w)", "[number]"),
))

# A name in Latin letters: up to two initials, then up to three capital words.
_WORD = r"[A-Z](?:['\u2019][A-Z])?[a-z]+(?:-[A-Z]?[a-z]+)?(?![A-Za-z0-9_])"
_NAME = rf"(?P<name>(?:[A-Z]\. ?){{0,2}}{_WORD}(?: {_WORD}){{0,2}})"
_ROLE = r"(?:user|customer|student|patient|employee)"
_SIGNS = tuple(re.compile(rf"(?P<sign>{sign}){_NAME}{after}") for sign, after in (
    (r"(?<!\d )\b(?:Mr|Mrs|Ms|Mx|Dr|Prof|Shri|Smt|Thiru)\.? ", ""),  # not "500 Ms"
    (r"\b(?:Dear|Hello|Hi) ", ""),
    (r"(?i:\b(?:account|record|profile)(?: was)?(?: not)?(?: found)? (?:for|of|belonging to)) ", ""),
    (r"(?i:\b(?:logged|signed) in as) ", ""),
    (rf"(?i:\b(?:{_ROLE}|(?:user|customer|student|patient|employee|full|first|last)[ _]?name|account holder)"
     r"[\"']?\s*[:=]\s*[\"']?)", ""),
    (rf"(?i:\b{_ROLE}) ", r"(?=(?:['\u2019]s)? (?:not found|does not|is |has |was |cannot |could not ))"),
))
# Capital words that follow those signs and are no name.
_NOT_NAMES = frozenset("""
a account accounts admin administrator agent all an anthropic api app april august aws azure bad basic bedrock
blocked claude cohere customer default denied developer dr employee enterprise error errors expired forbidden
free friend gateway gemini github google groq group guest id internal invalid january july june key limit llama
madam march may member mistral missing mixtral model monday mr no none not november null nvidia october ollama
openai openrouter organisation organization our patient plan please premium pro project quota rate request
saturday september server service sir student sunday supabase support team that the their there this thursday
tier token try tuesday unauthorized unavailable unknown user value valued vertex wednesday workspace your
december february friday
access authentication authorization balance code credential credentials credit database data email everyone
input license message name password permission profile record role seat secret session status
subscription trial type username world
""".split())


def _without_name(found: re.Match) -> str:
    words = found["name"].split(" ")
    end = next((i for i, word in enumerate(words) if word.lower() in _NOT_NAMES), len(words))
    if not end:
        return found[0]
    return " ".join([found["sign"] + "[name]", *words[end:]])


def _first_text(*values) -> str:
    return next((v for v in values if isinstance(v, str) and v.strip()), "")


def _message(raw) -> str:
    """The error message in what the app sent, as it sent it."""
    if not isinstance(raw, dict):
        return ""
    detail, error = raw.get("detail"), raw.get("error")
    if isinstance(detail, list):  # a validation error: never its "input", which is the request
        detail = "; ".join(d["msg"] for d in detail[:5] if isinstance(d, dict) and isinstance(d.get("msg"), str))
    if isinstance(detail, dict):
        detail = _first_text(detail.get("message"), detail.get("error"))
    if isinstance(error, dict):
        error = _first_text(error.get("message"), error.get("type"))
    text = _first_text(detail, error, raw.get("message"))
    if not text:  # a body that is not JSON: plain text only, no web page
        body = raw.get("body")
        if isinstance(body, str) and not body.lstrip().startswith(("<", "{", "[")):
            text = body
    return text


def _safe(text: str) -> str | None:
    if len(text) > _READ:  # a word cut in half would not be recognised, so it goes
        head = text[:_READ]
        text = head.rsplit(None, 1)[0] if len(head.split()) > 1 else ""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    text = mask(text, set())
    for pattern, put in _HIDE:
        text = pattern.sub(put, text)
    for sign in _SIGNS:
        text = sign.sub(_without_name, text)
    if len(text) > SHOWN:
        text = text[:SHOWN - 1].rstrip() + "…"
    return text or None


def error_detail(error: str | None, raw) -> str | None:
    """The app's own words about a failed request, or None. Not for 401 and 403,
    which may quote a part of the key."""
    if not error or not error.startswith("HTTP ") or error in ("HTTP 401", "HTTP 403"):
        return None
    return _safe(_message(raw))


def rate_limited(error: str | None, raw=None) -> bool:
    """The chatbot, or the AI provider behind it, takes no more requests at the
    moment."""
    if error == "HTTP 429":
        return True
    return error in _CAN_BE_LIMITED and bool(_LIMITED.search(_message(raw)[:_READ]))
