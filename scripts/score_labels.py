"""How well do judges agree with your own right/wrong labels?

    python scripts/score_labels.py --verdicts verdicts.jsonl [more.jsonl ...]

Reads your labels from docs/labelling/correctness-sheet.csv (column my_label:
right or wrong) and which replies were altered from correctness-key.csv. A
verdict file has one JSON object per line:
    {"id": "L001", "judge": "gemini:gemini-3.6-flash", "verdict": "pass"}
It calls no judge. It reports Cohen's kappa for each judge with a 95% range,
for all replies and for the real and the altered ones apart.
"""

import argparse
import csv
import io
import json
import random
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs" / "labelling"
LABELS = ("right", "wrong")
VERDICTS = {"pass": "right", "fail": "wrong"}
GROUPS = ("all", "real", "altered")
RESAMPLES = 5000
SEED = 20261227


class ScoringError(Exception):
    pass


def _text(path: Path) -> str:
    """Excel saves a CSV in UTF-8 or in the old code page of Windows."""
    raw = Path(path).read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _table(path: Path, needed: tuple) -> list[dict]:
    text = _text(path)
    header = text.split("\n", 1)[0]
    # Excel uses ";" where "," is the decimal sign.
    delimiter = ";" if ";" in header and "," not in header else ","
    csv.field_size_limit(10_000_000)
    rows = list(csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter))
    if not rows or not set(needed) <= set(rows[0]):
        raise ScoringError(f"{path}: it needs the columns {', '.join(needed)}")
    return rows


def _by_id(path: Path, column: str) -> dict[str, str]:
    found = {}
    for row in _table(path, ("id", column)):
        key = (row["id"] or "").strip()
        if not key:
            continue
        if key in found:
            raise ScoringError(f"{path}: the id {key} is there twice")
        found[key] = (row[column] or "").strip().lower()
    return found


def read_labels(path: Path) -> dict[str, str]:
    """{id: "right" or "wrong"}, without the rows that have no label yet."""
    labels = _by_id(path, "my_label")
    wrong = sorted(k for k, v in labels.items() if v and v not in LABELS)
    if wrong:
        raise ScoringError(f"{path}: my_label must be right, wrong or empty. Check: {', '.join(wrong[:10])}")
    return {k: v for k, v in labels.items() if v}


def read_verdicts(paths: list[Path], known: set[str]) -> dict[str, dict[str, str]]:
    """{judge: {id: "right" or "wrong"}}."""
    judges: dict[str, dict[str, str]] = {}
    for path in paths:
        for number, line in enumerate(_text(path).splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                key, judge, verdict = row["id"], str(row["judge"]), VERDICTS[row["verdict"]]
            except (ValueError, KeyError, TypeError):
                raise ScoringError(f"{path}, line {number}: it needs id, judge and verdict "
                                   "(pass or fail)") from None
            if key not in known:
                raise ScoringError(f"{path}, line {number}: the sheet has no id {key}")
            if key in judges.setdefault(judge, {}):
                raise ScoringError(f"{path}, line {number}: {judge} judged {key} already")
            judges[judge][key] = verdict
    return judges


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa of (label, verdict) pairs. None if it is not defined: you
    or the judge gave every reply the same answer."""
    n = len(pairs)
    if not n:
        return None
    observed = sum(a == b for a, b in pairs) / n
    mine = sum(a == "right" for a, _ in pairs) / n
    theirs = sum(b == "right" for _, b in pairs) / n
    if mine in (0, 1) or theirs in (0, 1):
        return None
    chance = mine * theirs + (1 - mine) * (1 - theirs)
    return (observed - chance) / (1 - chance)


def interval(pairs: list[tuple[str, str]], resamples: int = RESAMPLES) -> tuple[float, float] | None:
    """95% range of kappa, from replies drawn again with repetition. Each reply
    is one question, so they are drawn one by one."""
    if kappa(pairs) is None:
        return None
    rng = random.Random(SEED)
    found = sorted(k for _ in range(resamples)
                   if (k := kappa(rng.choices(pairs, k=len(pairs)))) is not None)
    if not found:
        return None
    return found[int(0.025 * (len(found) - 1))], found[round(0.975 * (len(found) - 1))]


def measure(pairs: list[tuple[str, str]]) -> dict:
    count = lambda mine, theirs: sum(a == mine and b == theirs for a, b in pairs)
    return {
        "replies": len(pairs),
        "kappa": kappa(pairs),
        "range": interval(pairs),
        "agree": sum(a == b for a, b in pairs),
        "right_passed": count("right", "right"), "right_failed": count("right", "wrong"),
        "wrong_passed": count("wrong", "right"), "wrong_failed": count("wrong", "wrong"),
    }


def score(labels: dict[str, str], origin: dict[str, str], judges: dict[str, dict[str, str]]) -> dict:
    """{judge: {group: measures, "unjudged": ids with a label and no verdict}}."""
    found = {}
    for judge, verdicts in sorted(judges.items()):
        both = sorted(set(labels) & set(verdicts))
        found[judge] = {
            group: measure([(labels[k], verdicts[k]) for k in both if group in ("all", origin[k])])
            for group in GROUPS
        }
        found[judge]["unjudged"] = sorted(set(labels) - set(verdicts))
    return found


def shown(judge: str, result: dict) -> str:
    lines = [f"Judge {judge}"]
    for group in GROUPS:
        m = result[group]
        if not m["replies"]:
            lines.append(f"  {group}: no reply with both a label and a verdict")
            continue
        if m["kappa"] is None:
            value = "kappa not defined (one side gave every reply the same answer)"
        else:
            low, high = m["range"]
            value = f"kappa {m['kappa']:.2f} (95% range {low:.2f} to {high:.2f})"
        lines.append(f"  {group}: {value}; agrees on {m['agree']} of {m['replies']}")
        lines.append(f"    of your {m['wrong_passed'] + m['wrong_failed']} wrong replies it failed "
                     f"{m['wrong_failed']}; of your {m['right_passed'] + m['right_failed']} right "
                     f"replies it failed {m['right_failed']}")
    if result["unjudged"]:
        lines.append(f"  no verdict for {len(result['unjudged'])} labelled replies: left out above")
    return "\n".join(lines)


def run(sheet: Path, key: Path, verdicts: list[Path]) -> str:
    labels = read_labels(sheet)
    every = set(_by_id(sheet, "my_label"))
    origin = _by_id(key, "origin")
    if every - set(origin):
        raise ScoringError(f"{key}: it lacks {', '.join(sorted(every - set(origin))[:10])}")
    judges = read_verdicts(verdicts, every)
    if not labels:
        raise ScoringError(f"{sheet}: no reply is labelled yet")
    wrong = sum(v == "wrong" for v in labels.values())
    head = f"Labelled: {len(labels)} of {len(every)} replies ({len(labels) - wrong} right, {wrong} wrong)."
    if len(labels) < len(every):
        head += " Unlabelled replies are left out."
    return "\n\n".join([head, *(shown(j, r) for j, r in score(labels, origin, judges).items())])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sheet", type=Path, default=FOLDER / "correctness-sheet.csv")
    parser.add_argument("--key", type=Path, default=FOLDER / "correctness-key.csv")
    parser.add_argument("--verdicts", type=Path, nargs="+", required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(run(args.sheet, args.key, args.verdicts))
    except (ScoringError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
