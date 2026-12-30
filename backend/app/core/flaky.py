"""Questions that were flaky already and got worse (A1). Standard library only.

A question that sometimes passes and sometimes fails is left out of the pass
rates, so a version that gets all of these wrong was not noticed. Here the old
and the new replies to the questions that were flaky in the baseline are
counted, and a chance figure says whether their fall could be luck.

That figure is computed over the questions that are flaky in either run. The
baseline-flaky ones alone would not do: they were picked because the old run
failed them sometimes, so a second run of the very same chatbot looks different
on them. Taking both runs' flaky questions treats the two runs alike, and then,
for an unchanged chatbot, each difference could as well have had the other
sign. Each question counts once, with all its repeats, so it does not matter how
strongly the repeats of one question move together within a run. Questions that
rephrase one fact share a sign.
"""


def mixed(attempts: list) -> bool:
    return 0 < sum(attempts) < len(attempts)


def chance(differences: list[int]) -> float:
    """How often the two runs of an unchanged chatbot would differ this much or
    more in this direction. `differences`: for each fact, right replies of the
    new run minus those of the old one, over as many replies of each."""
    totals = {0: 1.0}
    for size in (abs(d) for d in differences if d):
        swapped: dict[int, float] = {}
        for total, p in totals.items():
            for other in (total - size, total + size):
                swapped[other] = swapped.get(other, 0.0) + p / 2
        totals = swapped
    observed = sum(differences)
    return min(1.0, sum(p for total, p in totals.items() if total <= observed))


def compare(questions: list[tuple]) -> dict | None:
    """`questions`: (case, group, old attempts, new attempts) of one check, each
    attempt True if right. None unless the questions that were flaky before did
    worse, taken together.

    `old`, `new`: their right replies. `worse`: facts among them that did worse.
    `unreliable`: questions that are flaky in either run, over the same number of
    replies of both. `chance`: see above; None if that number is under 2."""
    before = [(case, group, old, new) for case, group, old, new in questions if mixed(old)]
    if not before:
        return None
    count = lambda side: {"right": sum(sum(q[side]) for q in before), "replies": sum(len(q[side]) for q in before)}
    old, new = count(2), count(3)
    if new["right"] * old["replies"] >= old["right"] * new["replies"]:
        return None
    fell = {case: sum(a) / len(a) - sum(b) / len(b) for case, _, a, b in before}

    differences: dict = {}
    unreliable = 0
    for _, group, a, b in questions:
        both = min(len(a), len(b))
        if mixed(a[:both]) or mixed(b[:both]):
            unreliable += 1
            differences[group] = differences.get(group, 0) + sum(b[:both]) - sum(a[:both])
    return {
        "questions": len(before), "old": old, "new": new,
        "worse": len({group for case, group, _, _ in before if fell[case] > 0}),
        "unreliable": unreliable,
        "chance": chance(list(differences.values())) if unreliable else None,
        "examples": sorted((case for case in fell if fell[case] > 0), key=lambda c: (-fell[c], c))[:3],
    }
