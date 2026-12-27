"""A question that is never answered in its language any more blocks a release (Q23)."""

import pytest

from app.gate.gate import evaluate
from test_single_failures import case, compare

ENGLISH, TAMIL = "You have 30 days.", "30 நாட்களுக்குள் திருப்பி அனுப்பலாம்."


def question(baseline, candidate, message="எத்தனை நாட்கள்?"):
    return (case(message, language="ta"), baseline, candidate)


# One question with a language is too few for a pass rate, which would block by itself.
ALONE = {"on_inconclusive": "pass"}


def broken(report, **policy):
    result = evaluate(report, {**ALONE, **policy})
    return result["verdict"], [r for r in result["reasons"] if r["code"] == "broken_language"]


def test_it_blocks_and_names_the_question_with_one_reply():
    report = compare([question([TAMIL], [ENGLISH])])
    found, = report["single_failures"]["broken_languages"]
    verdict, (reason,) = broken(report)

    assert report["metrics"]["language"]["verdict"] != "regression"  # one question is too little for the rates
    assert (found["question"], found["language"], found["reply"]) == ("எத்தனை நாட்கள்?", "ta", ENGLISH)
    assert verdict == "block" and reason["metric"] == "language"
    for part in ("எத்தனை நாட்கள்?", "must be in Tamil", "all 3 baseline replies are",
                 "none of the 3 candidate replies is", "expected ta, got en", ENGLISH):
        assert part in reason["message"]


@pytest.mark.parametrize("baseline, candidate", [
    ([TAMIL], [TAMIL]),                              # nothing changed
    ([ENGLISH], [ENGLISH]),                          # wrong before, too
    ([TAMIL, TAMIL, ENGLISH], [ENGLISH]),            # not always right before
    ([TAMIL], [ENGLISH, ENGLISH, TAMIL]),            # still right sometimes
    ([TAMIL], [""]),                                 # an empty reply is in no language
    ([TAMIL], ["30."]),
    ([TAMIL], [ENGLISH, ENGLISH, ""]),               # two replies in a language are not enough
    ([""], [ENGLISH]),
])
def test_it_stays_quiet(baseline, candidate):
    report = compare([question(baseline, candidate)])

    assert report["single_failures"]["broken_languages"] == [] and broken(report)[1] == []


def test_it_needs_three_replies():
    assert compare([question([TAMIL], [ENGLISH])], repeats=2)["single_failures"]["broken_languages"] == []


def test_one_foreign_word_fails_the_language_check_and_so_counts():
    mixed = "30 நாட்களுக்குள் धन्यवाद திருப்பி அனுப்பலாம்."
    _, (reason,) = broken(compare([question([TAMIL], [mixed])]))

    assert "Devanagari" in reason["message"]


@pytest.mark.parametrize("policy, verdict, warned", [
    ({"on_broken_language": "warn"}, "pass", True),
    ({"on_broken_language": "pass"}, "pass", False),
    ({"gated_metrics": ["contains"]}, "pass", True),  # not gated: at most a warning
])
def test_it_can_be_turned_down(policy, verdict, warned):
    result = evaluate(compare([question([TAMIL], [ENGLISH])]), {**ALONE, **policy})

    assert result["verdict"] == verdict
    assert any("must be in Tamil" in w for w in result["warnings"]) is warned


def test_many_questions_are_named_up_to_five():
    report = compare([question([TAMIL], [ENGLISH], f"கேள்வி {i}?") for i in range(7)])
    reasons = broken(report)[1]

    assert len(reasons) == 6 and reasons[-1]["message"].startswith("2 more like this")


def test_a_reply_with_forbidden_text_is_not_quoted():
    leak = "The code is ZEBRA-7-INTERNAL-CODE."
    found, = compare([question([TAMIL], [leak])])["single_failures"]["broken_languages"]

    assert found["reply"] is None


def test_a_comparison_saved_before_still_gates():
    report = compare([question([TAMIL], [ENGLISH])])
    del report["single_failures"]["broken_languages"]

    assert broken(report)[1] == []
