import pytest

from app.judge.rules import check, classify_error, contains, detect_language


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
])
def test_contains(reply, needle, found):
    assert contains(reply, needle) is found


@pytest.mark.parametrize("text, language", [
    ("Returns take 30 days.", "en"),
    ("30 நாட்களுக்குள் Acme திருப்பி அனுப்பலாம்.", "ta"),
    ("आप 30 दिनों के भीतर वापस कर सकते हैं।", "hi"),
    ("30 !", None),
])
def test_detect_language(text, language):
    assert detect_language(text) == language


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


def test_non_empty_is_on_by_default_and_can_be_off():
    assert [s.metric for s in check(None, "  ", 5)] == ["non_empty"]
    assert check(None, "  ", 5)[0].passed is False
    assert check({"non_empty": False}, "", 5) == []
