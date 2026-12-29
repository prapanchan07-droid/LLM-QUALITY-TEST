"""How often the gate's rule about flaky questions (A1) blocks an unchanged
chatbot, and how often it notices a real fall. No chatbot, AI or database: made
replies go through the product's own comparison and decision.

    python scripts/simulate_flaky_rule.py          # about 5 minutes
    python scripts/simulate_flaky_rule.py --quick  # a tenth of the trials
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.flaky import compare  # noqa: E402
from app.gate.gate import DEFAULT_POLICY, flaky_outcome  # noqa: E402


def replies(rates, repeats, together, rng, facts, one_draw):
    """Right or wrong for every attempt of one run. `together`: how strongly the
    repeats of a question move together within a run (beta-binomial).
    `one_draw`: the chance that a question follows the draw of its fact."""
    draws, made = {}, []
    for index, rate in enumerate(rates):
        own = rate
        if together and 0 < rate < 1:
            phi = 1 / together - 1
            own = rng.betavariate(rate * phi, (1 - rate) * phi)
        if one_draw:
            shared = draws.setdefault(facts[index], rng.random())
            if rng.random() < one_draw:
                made.append([shared < own] * repeats)
                continue
        made.append([rng.random() < own for _ in range(repeats)])
    return made


def measure(bot, repeats, questions, trials, together=0.0, per_fact=1, one_draw=0.0, change=None,
            new_repeats=None, seed=11):
    """(% of comparisons that block, % that only warn)."""
    rng = random.Random(seed)
    outcomes = {"clear": 0, "unclear": 0}
    for _ in range(trials):
        rates = bot(rng, questions)
        facts = [index // per_fact for index in range(questions)]
        old = replies(rates, repeats, together, rng, facts, one_draw)
        new = replies(change(rates) if change else rates, new_repeats or repeats, together, rng, facts, one_draw)
        found = compare([(i, facts[i], old[i], new[i]) for i in range(questions)])
        outcome = found and flaky_outcome(found, DEFAULT_POLICY)
        if outcome:
            outcomes[outcome] += 1
    return 100 * outcomes["clear"] / trials, 100 * outcomes["unclear"] / trials


BOTS = {
    "70% solid, 30% flaky": lambda r, n: [0.98 if r.random() < 0.7 else r.uniform(0.2, 0.8) for _ in range(n)],
    "any rate": lambda r, n: [r.random() for _ in range(n)],
    "coin flips": lambda r, n: [0.5] * n,
    "10% right": lambda r, n: [0.1] * n,
    "90% right": lambda r, n: [0.9] * n,
}


def unchanged(title, trials, **options):
    rows = [(*measure(bot, repeats, size, trials if size < 100 else trials // 4, **options), name, repeats, size)
            for name, bot in BOTS.items() for repeats in (3, 5) for size in (10, 30, 100, 240)]
    worst = max(rows)
    print(f"{title:44} blocks: mean {sum(r[0] for r in rows) / len(rows):.2f}% worst {worst[0]:.2f}% "
          f"({worst[2]}, {worst[3]} repeats, {worst[4]} questions) | warns: mean "
          f"{sum(r[1] for r in rows) / len(rows):.1f}% worst {max(r[1] for r in rows):.1f}%")


def falling(share, to):
    def change(rates):
        some = round(len(rates) * share)
        return [to if index < some else rate for index, rate in enumerate(rates)]
    return change


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="a tenth of the trials")
    scale = 10 if parser.parse_args().quick else 1
    trials = 4000 // scale

    print("The same chatbot twice:")
    unchanged("independent repeats", trials)
    for together in (0.2, 0.4, 0.8):
        unchanged(f"repeats move together ({together})", trials // 2, together=together)
    unchanged("4 rephrasings of a fact, half move together", trials // 2, per_fact=4, one_draw=0.5)
    unchanged("old run 3 repeats, new run 5", trials // 2, new_repeats=5)

    print("\nReal falls, % of comparisons blocked|only warned. Every question was right 2 times in 3.")
    for label, share, to in (("all become always wrong", 1, 0.0), ("half become always wrong", 0.5, 0.0),
                             ("all fall to 1 in 3", 1, 0.33), ("all fall to 1 in 2", 1, 0.5)):
        for repeats in (3, 5):
            cells = []
            for size in (3, 5, 10, 20, 30, 100):
                blocked, warned = measure(lambda r, n: [2 / 3] * n, repeats, size, 1000 // scale,
                                          change=falling(share, to))
                cells.append(f"{size}q {blocked:3.0f}|{warned:2.0f}")
            print(f"  {label:26} {repeats} repeats  " + "  ".join(cells))


if __name__ == "__main__":
    main()
