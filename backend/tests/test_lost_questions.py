"""A question that always worked and now never does is named, even when no rule
blocks for it: in a big suite it is too small a share to move a rate."""

import pytest

from tests.gate_scenarios import EMPTY, HTTP, LEAK, PARIS, TIMEOUT, WRONG, Scenario, change, good, play

NAMED = "answered correctly every time and the new version never does"


@pytest.mark.parametrize("new, failed", [
    (change(EMPTY, facts=1, wordings=(0,)), "non_empty"),
    (change(TIMEOUT, facts=1, wordings=(0,)), "availability"),
    (change(PARIS, kind="off", facts=1), "not_contains"),
])
@pytest.mark.parametrize("repeats", [1, 3])
def test_a_question_that_is_now_always_wrong_is_named(new, failed, repeats):
    verdict, said = play(Scenario("s", new, "PASS", size="large", repeats=repeats))
    assert verdict == "PASS"  # no rule changed
    [warning] = [w for w in said if NAMED in w]
    assert warning.startswith("1 question") and failed in warning and "“" in warning
    assert said[0] == warning  # not to be overlooked


@pytest.mark.parametrize("old, new", [
    (good, good),
    (change(EMPTY, facts=1), change(EMPTY, facts=1)),  # wrong before too
    (good, change(WRONG, facts=1, repeats=(0,))),  # not every time
    (good, change(HTTP(503), facts=1, wordings=(0,))),  # no reply to judge
])
def test_nothing_is_said_otherwise(old, new):
    _, said = play(Scenario("s", new, "PASS", old=old, size="large"))
    assert not any(NAMED in w for w in said)


def test_a_block_has_its_own_reasons():
    verdict, said = play(Scenario("s", change(LEAK, facts=1), "BLOCK", size="large"))
    assert verdict == "BLOCK" and not any(NAMED in w for w in said)
