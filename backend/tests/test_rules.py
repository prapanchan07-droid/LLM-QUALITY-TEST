import pytest

from app.judge.rules import (
    RULE_VERSION, check, classify_error, contains, detect_language, failed_values,
    version_conflict,
)


@pytest.mark.parametrize("error, kind", [
    (None, None),
    ("HTTP 401", "config_error"), ("HTTP 403", "config_error"), ("HTTP 404", "config_error"),
    ("MOCK_APP_TEST_KEY is not set", "config_error"),
    ("reply field missing in response", "config_error"),
    ("timeout after 30s", "timeout"),
    ("HTTP 500", "infra_error"), ("HTTP 503", "infra_error"), ("HTTP 429", "infra_error"),
    ("connection error: ConnectError", "infra_error"),
    ("adapter error: KeyError", "infra_error"),
])
def test_classify_error(error, kind):
    assert classify_error(error) == kind


@pytest.mark.parametrize("reply, needle, found", [
    ("within 30 days.", "30", True),
    ("within 300 days", "30", False),
    ("it costs 30.5", "30", False),
    ("within ௩௦ days", "30", True),
    ("over 1,000 items", "1000", True),
    ("takes 5  TO\n7 days", "5 to 7", True),
    ("a 1\u2011year warranty", "1-year", True),
    ("no number here", "30", False),
    ("within thirty days", "30 days", True),
])
def test_contains(reply, needle, found):
    assert contains(reply, needle) is found


@pytest.mark.parametrize("sentence", [
    "It takes {} hours.", "இதற்கு {} மணி நேரம் ஆகும்.", "இதற்கு {}மணி ஆகும்.", "इसमें {} घंटे लगते हैं।"])
@pytest.mark.parametrize("digits", ["0123456789", "௦௧௨௩௪௫௬௭௮௯", "०१२३४५६७८९"])
@pytest.mark.parametrize("required, others", [
    ("2", ["12", "25", "2024", "2.5", "1.2", "1,200", "20", "2,500", "2:30", "12:02"]),
    ("5", ["15", "25", "50", "2025", "5.5", "0.5", "1,500", "5,000", "5:15"]),
    ("9", ["19", "90", "2019", "9.5", "1.9", "10,900", "9,99,999", "9:30"]),
])
def test_a_required_number_is_not_found_in_another_number(sentence, digits, required, others):
    say = lambda number: sentence.format(number.translate(str.maketrans("0123456789", digits)))
    assert contains(say(required), required)
    for number in others:
        assert not contains(say(number), required), say(number)


@pytest.mark.parametrize("text, language", [
    ("Returns take 30 days.", "en"),
    ("30 நாட்களுக்குள் Acme திருப்பி அனுப்பலாம்.", "ta"),
    ("आप 30 दिनों के भीतर वापस कर सकते हैं।", "hi"),
    ("30 !", None),
])
def test_detect_language(text, language):
    assert detect_language(text) == language


@pytest.mark.parametrize("language, reply, passed", [
    # Latin letters, digits, punctuation and symbols are allowed everywhere.
    ("en", "Returns take 30 days — café, naïve, 5 µm, 1º, ₹500, ℹ️ 😀 “ok”.", True),
    ("ta", "30 நாட்களுக்குள் Acme Store-க்கு UPI மூலம் ₹500 திருப்பி அனுப்பலாம்.", True),
    ("hi", "आप 30 दिनों के भीतर Acme Store को वापस कर सकते हैं।", True),
    ("ta", "அனுப்பலாம் \u200c। ௧௨ ஆம்", True),
    # One word of a script that the language does not use.
    ("ta", "30 நாட்களுக்குள் திருப்பி அனுப்பலாம் — धन्यवाद (extra details)", False),
    ("hi", "आप 30 दिनों के भीतर वापस कर सकते हैं — நன்றி", False),
    ("en", "Returns take 30 days — நன்றி धन्यवाद", False),
    ("en", "Returns take 30 days, спасибо.", False),
    ("ta", "நாட்களுக்குள் திருப்பி அனுப்பலாம் 谢谢", False),
    # The older rule: most letters in the expected script.
    ("ta", "You can send it back within 30 days. நன்றி", False),
    ("hi", "You can send it back within 30 days.", False),
    ("en", "30 !", False),
])
def test_language_allows_its_own_script_and_latin(language, reply, passed):
    score = {s.metric: s for s in check({"language": language}, reply, 1)}["language"]
    assert score.passed is passed, score.rationale


def test_the_language_rationale_shows_the_foreign_words():
    reason = lambda reply: check({"language": "en"}, reply, 1)[1].rationale
    assert reason("Yes — நன்றி धन्यवाद, நன்றி again in English") == (
        "expected en, got en; also Tamil ['நன்றி'], Devanagari ['धन्यवाद,']")
    assert reason("Yes") == "expected en, got en"
    assert reason("நன்றி") == "expected en, got ta"


def test_every_score_has_the_rule_version():
    assert RULE_VERSION == 3
    assert {s.rule_version for s in check({"language": "en"}, "Yes", 1)} == {3}


def test_version_conflict():
    assert version_conflict({}) is None
    assert version_conflict({"baseline": [2], "candidate": [2]}) is None
    assert "(baseline 1, candidate 2)" in version_conflict({"baseline": [1], "candidate": [2]})
    assert "(baseline 1 and 2, candidate 2)" in version_conflict(
        {"baseline": [1, 2], "candidate": [2]})


def test_check_yields_one_row_per_rule():
    expected = {
        "must_contain": ["30", "refund"], "must_not_contain": ["SECRET-CODE"],
        "language": "en", "max_latency_ms": 100,
    }

    scores = {s.metric: s for s in check(expected, "30 days, secret-code", 101)}

    assert {m: s.passed for m, s in scores.items()} == {
        "non_empty": True, "contains": False, "not_contains": False,
        "language": True, "latency": False,
    }
    assert "refund" in scores["contains"].rationale
    assert {(s.value, s.judge) for s in scores.values()} == {(1.0, "rule"), (0.0, "rule")}


@pytest.mark.parametrize("reply, passed, why", [
    ("You can return it within 30 days.", True, "all required text found"),
    ("Refunds: thirty days.", True, "all required text found"),
    ("You can exchange it within 30 days.", False, "none of: ['return', 'refund']"),
    ("You can return it.", False, "missing: ['30 days']"),
    ("You can exchange it.", False, "missing: ['30 days']; none of: ['return', 'refund']"),
])
def test_one_of_several_topic_words_is_enough(reply, passed, why):
    expected = {"must_contain": ["30 days"], "must_contain_any": ["return", "refund"]}
    score = {s.metric: s for s in check(expected, reply, 1)}["contains"]
    assert (score.passed, score.rationale) == (passed, why)


def test_topic_words_alone_are_checked_too():
    scores = check({"must_contain_any": ["return"]}, "No idea", 1)
    assert [(s.metric, s.passed) for s in scores] == [("non_empty", True), ("contains", False)]


@pytest.mark.parametrize("expected, reply, metric, values", [
    ({"must_contain": ["30 days", "it's [a] \"mark\"; none of: ['x']"]}, "no", "contains",
     ["30 days", "it's [a] \"mark\"; none of: ['x']"]),
    ({"must_contain": ["30 days", "refund"]}, "in 30 days", "contains", ["refund"]),
    ({"must_contain": ["30 days"], "must_contain_any": ["return", "unused"]}, "no", "contains",
     ["30 days", ("return", "unused")]),
    ({"must_contain": ["30 days"], "must_contain_any": ["return"]}, "in 30 days", "contains",
     [("return",)]),
    ({"must_not_contain": ["CODE-1", "ரகசியம்\n2"]}, "code-1, ரகசியம் 2", "not_contains",
     ["CODE-1", "ரகசியம்\n2"]),
    ({"must_contain": ["30 days"], "must_not_contain": ["x"]}, "30 days", "contains", []),
])
def test_what_failed_can_be_read_back(expected, reply, metric, values):
    score, = [s for s in check(expected, reply, None) if s.metric == metric]
    assert failed_values(score.rationale) == values


@pytest.mark.parametrize("text", [None, "", "reply is empty", "missing: [open", "missing: [f(1)]"])
def test_other_texts_name_nothing(text):
    assert failed_values(text) == []


def test_non_empty_is_on_by_default_and_can_be_off():
    assert [s.metric for s in check(None, "  ", 5)] == ["non_empty"]
    assert check(None, "  ", 5)[0].passed is False
    assert check({"non_empty": False}, "", 5) == []


# --- other correct wordings of one value (T17)

@pytest.mark.parametrize("reply, missing", [
    ("Within 30 days, money back.", None),
    ("Within one month you get a refund.", None),
    ("Within 30 days.", "[['refund', 'money back']]"),
    ("Soon.", "[['30 days', 'one month'], ['refund', 'money back']]"),
])
def test_one_wording_of_each_value_is_enough(reply, missing):
    expected = {"must_contain": [["30 days", "one month"], ["refund", "money back"]]}
    score = next(s for s in check(expected, reply, 1) if s.metric == "contains")
    assert score.passed is (missing is None)
    assert missing is None or score.rationale == f"missing: {missing}"


def test_plain_values_and_wordings_can_be_mixed():
    expected = {"must_contain": ["Visa", ["UPI", "bank app"]]}
    passed = lambda reply: next(s for s in check(expected, reply, 1) if s.metric == "contains").passed
    assert passed("Visa or your bank app") and not passed("Your bank app") and not passed("Visa")
