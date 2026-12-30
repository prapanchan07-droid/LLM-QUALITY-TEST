"""376 old-against-new scenarios (tests/gate_scenarios.py).

Most must give the verdict a release owner would want. The others are known gaps,
listed here with their reason, as in docs/GATE_SCENARIOS.md. A change of either
kind fails a test: a new wrong verdict, or a gap that is closed."""

import pytest

from tests.gate_scenarios import play, scenarios

# Wrong verdicts of an unchanged chatbot whose answers vary: (share, size) -> days.
_NOISY_BLOCKS = {("5%", "small"): (0, 4), ("20%", "small"): range(5), ("5%", "medium"): (2,),
                 ("20%", "medium"): (0, 2, 3), ("20%", "large"): (0, 3, 5)}


def known_gap(s) -> str | None:
    name = s.name
    if s.size == "small" and name in ("one attempt hits HTTP 503", "one attempt hits HTTP 429"):
        return "under 10 facts, one lost reply blocks (A6)"
    if s.size == "large" and s.repeats < 5 and name in (
            "one question now gets an empty reply", "one question now times out every time",
            "an off topic question is now answered"):
        return "one question of 120 moves no rate; with under 5 repeats it is only named in a warning"
    if name == "one fact now gets both the right and a wrong answer":
        return "the check looks for the right words, not for wrong ones"
    if name.startswith("wrong ") and "both versions" in name:
        share, day = name.split()[1], int(name.rsplit(" ", 1)[1])
        if day in _NOISY_BLOCKS.get((share, s.size), ()):
            return "an unchanged chatbot whose answers vary can be blocked"
    return None


@pytest.mark.parametrize("scenario", scenarios(), ids=lambda s: s.id)
def test_scenario(scenario):
    verdict, said = play(scenario)
    right = (verdict == "PASS") == (scenario.want == "PASS")
    gap = known_gap(scenario)
    assert right == (gap is None), (
        f"wanted {scenario.want}, got {verdict}: {said[:1]}" if gap is None
        else f"this now gives {verdict}, as wanted: take it off the list of known gaps ({gap})")
