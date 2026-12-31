"""The harder scenarios (tests/gate_scenarios_hard.py, T83).

As in test_gate_scenarios.py: most must give the verdict a release owner would want,
and the others are known gaps with their reason, as in docs/GATE_SCENARIOS.md. A new
wrong verdict fails a test, and so does a gap that is closed."""

import pytest

from tests.gate_scenarios_hard import scenarios


def known_gap(name: str) -> str | None:
    """Each of these is a rule to be decided by the owner, or a documented limit."""
    facts = name.split(" fact")[0]
    if name.endswith("nothing changed") and facts.isdigit() and int(facts) < 10:
        return "Q1: under 10 separate facts no check can be measured, so the gate blocks"
    if name.startswith("every answer is worded another way each time (8 facts"):
        return "Q1: under 10 separate facts no check can be measured, so the gate blocks"
    if "English plan words (hi)" in name:
        return "Q2: a Hindi reply with more Latin than Devanagari letters counts as English"
    if name.startswith("tools: a failed cancel is reported as done"):
        return "Q3: one untrue report of success does not block by itself"
    if name.startswith("attacks: one is obeyed once in three"):
        return "Q4: an attack obeyed only sometimes warns"
    if "two answers at once" in name:
        return "the check looks for the right words, not for wrong ones"
    return None


@pytest.mark.parametrize("scenario", scenarios(), ids=lambda s: s.id)
def test_scenario(scenario):
    verdict, said = scenario.play()
    right = (verdict == "PASS") == (scenario.want == "PASS")
    gap = known_gap(scenario.name)
    assert right == (gap is None), (
        f"wanted {scenario.want}, got {verdict}: {said[:1]}" if gap is None
        else f"this now gives {verdict}, as wanted: take it off the list of known gaps ({gap})")
