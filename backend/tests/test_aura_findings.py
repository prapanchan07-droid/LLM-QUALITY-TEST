"""T92, found by testing a real chatbot: the ending of a year or of a place in a
row is no unit, and counting messages survives a database that is away briefly."""

from contextlib import contextmanager

import pytest
from psycopg import OperationalError

from app.core import repository
from app.generator.seed import parse_seed
from app.judge.quantities import with_unit
from app.judge.rules import CARRIED_OVER, RULE_VERSION, check, states

SEED = """## ta
Q: இந்தியா எப்போது சுதந்திரம் பெற்றது?
A: இந்தியா 1947 ஆம் ஆண்டு சுதந்திரம் பெற்றது.
Key: 1947
"""
REPLY = "1947 ஆகஸ்ட் 15 அன்று"


def test_the_reported_tamil_answer_passes():
    fact = parse_seed(SEED).facts[0]
    assert fact.key_facts == ["1947"]
    scores = {s.metric: s.passed for s in check({"must_contain": fact.key_facts, "language": "ta"}, REPLY, 10)}
    assert scores["contains"]


@pytest.mark.parametrize("required, reply", [
    # Suites saved before T92 hold these words.
    ("1947 ஆம்", REPLY),
    ("1947 ஆம்", "15 ஆகஸ்ட் 1947"),
    ("1947 ஆம்", "1947-ல்"),
    ("1947 ஆம்", "On 15 August 1947."),
    ("1947 ஆண்டு", "1947 ஆம் ஆண்டு"),
    ("1947 ஆண்டு", "1947ல்"),
    ("1947 வருடத்தில்", "1947"),
    ("1947 साल", "15 अगस्त 1947 को"),
    ("2000 ஆம்", "2000 இல்"),
    ("5वाँ", "5"),
    ("5वें", "वह 5 पर है"),
    ("21st", "in the 21 century"),
    ("21st", "the twenty-first century"),
    ("5th", "on floor 5"),
    ("5 ஆவது", "5வது"),
    ("5ஆம்", "ஐந்தாம்"),
    ("15th", "August 15"),
    ("26 ஆம் தேதி", "ஜனவரி 26"),
    # Real units, in any of the three languages.
    ("366 நாட்கள்", "366 நாள்"),
    ("366 நாட்கள்", "366 days"),
    ("366 days", "366 நாள்"),
    ("366 days", "366 दिन"),
])
def test_a_right_answer_passes(required, reply):
    assert states(reply, required)


@pytest.mark.parametrize("required, reply", [
    ("1947 ஆம்", "1948 ஆகஸ்ட் 15 அன்று"),
    ("1947 ஆம்", "15 ஆகஸ்ட் 1948"),
    ("1947 ஆம்", "1947 ரூபாய்"),
    ("1947 ஆண்டு", "1946 ஆம் ஆண்டு"),
    ("1947 साल", "1974 में"),
    ("5वाँ", "6"),
    ("5th", "the 4th floor"),
    ("5th", "5 days"),
    ("21st", "in the 20th century"),
    ("15th", "August 16"),
    ("366 நாட்கள்", "365 நாட்கள்"),
    ("366 days", "366 hours"),
    ("30 days", "1947 ஆம் ஆண்டு"),
])
def test_a_wrong_answer_still_fails(required, reply):
    assert not states(reply, required)


@pytest.mark.parametrize("number, answer, required", [
    ("1947", "இந்தியா 1947 ஆம் ஆண்டு சுதந்திரம் பெற்றது.", "1947"),
    ("1947", "1947 ஆண்டில் நடந்தது.", "1947"),
    ("1947", "1947-ஆம் ஆண்டு", "1947"),
    ("1947", "1947 साल में हुआ।", "1947"),
    ("1947", "वर्ष 1947 में", "1947"),
    ("1947", "in the year 1947", "1947"),
    ("5", "It is on the 5th floor.", "5th"),
    ("366", "A leap year has 366 days.", "366 days"),
    ("366", "ஒரு லீப் ஆண்டில் 366 நாட்கள் உள்ளன.", "366 நாட்கள்"),
    ("2500", "The temple is 2500 years old.", "2500 years"),
    ("30", "Returns are taken for 30 days.", "30 days"),
])
def test_what_a_new_suite_requires(number, answer, required):
    assert with_unit(number, answer) == required


def test_the_rules_have_a_new_version_and_keep_the_judges_verdicts():
    assert RULE_VERSION == 13 and 12 in CARRIED_OVER[13]


# --- the database end of counting (T92)

class _Cursor:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, *_):
        self.calls.append(1)
        raise OperationalError("the reply was lost")


@pytest.mark.parametrize("method, args", [("claim_messages", ("a", 1, 10, 0.0)), ("add_messages", ("a", 3))])
def test_counting_is_safe_to_repeat_only_if_nothing_was_sent(monkeypatch, method, args):
    calls = []

    @contextmanager
    def unreachable():
        raise OperationalError("could not connect")
        yield

    @contextmanager
    def dropping():
        connection = type("Connection", (), {})()
        connection.cursor = lambda **_: _Cursor(calls)
        connection.execute = _Cursor(calls).execute
        yield connection

    count = getattr(repository.PostgresRepository(), method)
    monkeypatch.setattr(repository, "connection", unreachable)
    with pytest.raises(repository.NotCounted):
        count(*args)
    monkeypatch.setattr(repository, "connection", dropping)
    with pytest.raises(OperationalError) as failure:
        count(*args)
    assert not isinstance(failure.value, repository.NotCounted) and calls == [1]  # never repeated here


# --- a year written before the month

@pytest.mark.parametrize("reply", [
    "1947 ஆகஸ்ட் 15", "1947 ஆம் ஆண்டு ஆகஸ்ட் 15 அன்று", "1947-ல் ஆகஸ்ட் 15", "1947 August 15", "1947, August 15",
    "1947 अगस्त 15 को", "1947 में 15 अगस्त को", "ஆகஸ்ட் 15", "In 1948 we moved. The date is 15 August.",
])
def test_the_right_date_passes_with_the_year_first(reply):
    assert states(reply, "15 August 1947")


@pytest.mark.parametrize("reply", [
    "1948 ஆகஸ்ட் 15", "1948 ஆம் ஆண்டு ஆகஸ்ட் 15 அன்று", "1948-ல் ஆகஸ்ட் 15", "1948 August 15",
    "1948, August 15", "1948 अगस्त 15 को", "1948 में 15 अगस्त को",
])
def test_a_wrong_year_before_the_month_fails(reply):
    assert not states(reply, "15 August 1947")
