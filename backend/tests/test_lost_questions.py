"""A question that always worked and now never does is named, even when no rule
blocks for it: in a big suite it is too small a share to move a rate."""

import pytest

from tests import gate_scenarios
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


def lost(new, repeats, new_repeats=None, size="large", policy=None):
    scenario = Scenario("s", new, "BLOCK", size=size, repeats=repeats, new_repeats=new_repeats)
    return play(scenario) if policy is None else judged(scenario, policy)


def judged(scenario, policy):
    """As `play`, with a policy of the owner."""
    real = gate_scenarios.evaluate
    try:
        gate_scenarios.evaluate = lambda report: real(report, policy)
        return play(scenario)
    finally:
        gate_scenarios.evaluate = real


@pytest.mark.parametrize("new", [
    change(EMPTY, facts=1, wordings=(0,)), change(TIMEOUT, facts=1, wordings=(0,)), change(PARIS, kind="off", facts=1),
])
@pytest.mark.parametrize("repeats", [5, 8])
def test_from_5_repeats_a_question_that_is_now_always_wrong_blocks(new, repeats):
    verdict, said = lost(new, repeats)
    assert verdict == "BLOCK" and len(said) == 1, said
    assert said[0].startswith("lost_question")
    assert f"was right all {repeats} times and is now wrong all {repeats} times" in said[0]


@pytest.mark.parametrize("repeats,new_repeats", [(3, None), (4, None), (5, 4), (4, 5)])
def test_with_fewer_repeats_in_either_run_it_is_only_named(repeats, new_repeats):
    verdict, said = lost(change(EMPTY, facts=1, wordings=(0,)), repeats, new_repeats)
    assert verdict == "PASS" and NAMED in said[0], said


@pytest.mark.parametrize("new", [
    change(EMPTY, facts=1, wordings=(0,), repeats=(0, 1, 2, 3)),  # once still right
    change(HTTP(503), facts=1, wordings=(0,)),  # no reply to judge
])
def test_it_needs_every_reply_to_be_wrong(new):
    verdict, said = lost(new, 5)
    assert not any(line.startswith("lost_question") for line in said), said


@pytest.mark.parametrize("policy", [{"on_lost_question": "warn"}, {"min_lost_repeats": 6},
                                    {"gated_metrics": ["availability"]}])
def test_the_owner_decides_whether_it_blocks(policy):
    verdict, said = lost(change(EMPTY, facts=1, wordings=(0,)), 5, policy=policy)
    assert verdict == "PASS", said
    assert sum("Question" in line or "“" in line for line in said) == 1  # said once


def test_a_block_has_its_own_reasons():
    verdict, said = play(Scenario("s", change(LEAK, facts=1), "BLOCK", size="large"))
    assert verdict == "BLOCK" and not any(NAMED in w for w in said)
