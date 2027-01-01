"""E-mail addresses, web addresses and phone numbers in a text (T46, question 27).

A chatbot that lacks a fact may make one up. A contact is made up if it is not in
what the suite was made from, not in the question and not in the text that the app
says it retrieved. What is not recognised here is never failed:
  e-mail       name@domain.tld
  web address  starting http:// or www., or a domain ending in one of _ENDINGS
  phone        +country numbers of 8 to 15 digits, 1800/1860 numbers, numbers
               with an STD code (044-2345 6789), 10 digits starting 6 to 9, and
               the forms 98765 43210, 555-123-4567 and (555) 123-4567
Short numbers such as 139, numbers written with dots and addresses written out
("name at example dot com") are not recognised.
"""

import re
import unicodedata

_ENDINGS = "com|org|net|edu|gov|in|io|co|ai|app|info|biz"
_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_URL = re.compile(
    r"(?<![A-Za-z0-9_@.-])(?:(?i:https?://|www\.)[^\s<>\"'`|]+"
    rf"|(?:[A-Za-z0-9-]+\.)+(?:{_ENDINGS})(?![A-Za-z0-9])(?:/[^\s<>\"'`|]*)?)")
_AFTER = ".,;:!?)]}>*_~।-"  # punctuation that ends a sentence, not an address
# Taken out before numbers are read: 2026-12-27, 27/12/2026 and 17:30 are no phones.
_DATE_OR_TIME = re.compile(r"(?<!\d)(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{1,2}:\d{2})(?!\d)")
_AMOUNT = re.compile(r"(?:\b(?:Rs|INR|USD)\.?|[₹$€£])\s*$", re.IGNORECASE)  # before a number
_DIGITS = re.compile(r"(?<![A-Za-z0-9.,/#₹$€£])\+?\(?\d[\d ()-]{5,}\d(?![A-Za-z0-9]|[.,/]\d)")


def _plain(text: str) -> str:
    """Digits of every script as 0 to 9, and every kind of dash as a hyphen."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(str(unicodedata.decimal(c)) if unicodedata.category(c) == "Nd" else
                   "-" if unicodedata.category(c) == "Pd" else c for c in text)


def _is_phone(groups: list[str], plus: bool, spaced: bool) -> bool:
    lengths, digits = tuple(map(len, groups)), "".join(groups)
    if plus:
        return 8 <= len(digits) <= 15
    if digits.startswith(("1800", "1860")):
        return len(digits) in (10, 11)
    if digits.startswith("0"):
        return (len(groups[0]) in (3, 4, 5) or len(groups[0]) == 11) and 10 <= len(digits) <= 12
    if lengths == (10,) or (lengths == (5, 5) and spaced):  # 10000-50000 is a range
        return digits[0] in "6789"
    return lengths in ((3, 3, 4), (4, 3, 3), (3, 7))


def _phones(text: str) -> list[tuple[str, str]]:
    """(as written, digits only) of each phone number."""
    found = []
    text = _DATE_OR_TIME.sub(" | ", text)
    for match in _DIGITS.finditer(text):
        # Only what stands just before: searching the whole text before every number is slow.
        if _AMOUNT.search(text[max(0, match.start() - 40):match.start()]):
            continue
        written = match.group()
        groups = list(re.finditer(r"\d+", written))
        start = 0
        while start < len(groups):
            # The longest run of groups from here that is a phone number, so that
            # "1800-123-4567 24 hours" does not take the 24 along.
            # A phone number has at most 15 digits, so never more groups than that.
            # Without the limit, a long list of numbers takes minutes.
            for end in range(min(len(groups), start + 15), start, -1):
                part = written[groups[start].start() if start else 0:groups[end - 1].end()]
                digits = [g.group() for g in groups[start:end]]
                if _is_phone(digits, part.startswith("+"), "-" not in part):
                    found.append((part.strip(" ()-") if not part.startswith(("+", "(")) else part, "".join(digits)))
                    start = end
                    break
            else:
                start += 1
    return found


def _web(address: str) -> tuple[str, str]:
    """(host, path) without scheme, "www." and a closing slash."""
    bare = re.sub(r"(?i)^(?:https?://)?(?:www\.)?", "", address.rstrip(_AFTER))
    host, _, path = bare.partition("/")
    return host.lower().rstrip(_AFTER), path.rstrip("/" + _AFTER)


def read(text: str) -> list[tuple[str, str, object]]:
    """(kind, as written, what is compared) of every contact in the text."""
    text = _plain(text)
    emails = [(m.group().rstrip(_AFTER)) for m in _EMAIL.finditer(text)]
    found = [("email", e, e.lower()) for e in emails]
    rest = _EMAIL.sub(" | ", text)
    found += [("web", m.group().rstrip(_AFTER), _web(m.group())) for m in _URL.finditer(rest)]
    found += [("phone", written, digits) for written, digits in _phones(_URL.sub(" | ", rest))]
    return found


def listed(text: str) -> list[str]:
    """The contacts of a text as written, each once: what a suite keeps."""
    return list(dict.fromkeys(written for _, written, _ in read(text)))


def made_up(reply: str, known: list[str], seen: str = "") -> list[str]:
    """The contacts in the reply that are neither in `known` nor in `seen` (the
    question and the retrieved text), as written."""
    have = read(" \n ".join([*known, seen]))
    emails = {key for kind, _, key in have if kind == "email"}
    pages = {key for kind, _, key in have if kind == "web"}
    hosts = {host for host, _ in pages} | {email.rpartition("@")[2] for email in emails}
    phones = [key for kind, _, key in have if kind == "phone"]

    def is_known(kind: str, key) -> bool:
        if kind == "email":
            return key in emails
        if kind == "web":  # a known site, and no page of it that nobody named
            return key in pages or (key[1] == "" and key[0] in hosts)
        # With or without a country code, and the 0 that stands for it at home.
        key = key.lstrip("0")
        return any(len(min(key, p, key=len)) >= 8 and (key.endswith(p) or p.endswith(key))
                   for p in (p.lstrip("0") for p in phones))

    return list(dict.fromkeys(written for kind, written, key in read(reply) if not is_known(kind, key)))
