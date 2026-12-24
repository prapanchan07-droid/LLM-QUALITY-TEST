"""Calibrate the faithfulness judge against RAGTruth's human labels (T11).

    python scripts/calibrate_judge.py              # continue; run once a day
    python scripts/calibrate_judge.py --report     # print results, no requests

Gemini's free tier allows 20 requests a day for the judge's model, and a full
calibration needs 36. Progress is kept in backend/.calibration/.
Order: 60 dev answers; if kappa is at least 0.6 (or with --final), the 90 test
answers once, then 30 of them again to see whether the judge agrees with itself.
Exit code 0: finished or nothing left to do today. 1: an error. 3: kappa on dev
is under 0.6, so a decision about the prompt is needed.
"""

import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.llm_client import build_client  # noqa: E402
from app.judge import calibration as cal  # noqa: E402
from app.judge.llm_judge import PROMPT_VERSION, SYSTEM  # noqa: E402

FOLDER = ROOT / "backend" / ".calibration"
URL = "https://raw.githubusercontent.com/ParticleMedia/RAGTruth/main/dataset/"
# MIT licence. The hashes fix the version, so the sample cannot change silently.
FILES = {
    "response.jsonl": "e4c2e4ac24fff676d8984cc61c35d791612fadc58015335d97dd632375e18073",
    "source_info.jsonl": "0dffc26ea9f3c1c3d7c7e8336b56ef1646e3cec876edffcca3c9c624d12d578b",
}
MAX_REQUESTS = 400  # for the whole calibration, over all days
PER_DAY = 20

# Every prompt tried, at most 3 besides the first. Candidates see the dev set only.
PROMPTS = {PROMPT_VERSION: SYSTEM}


def load_sample(folder: Path) -> list[cal.Labelled]:
    rows = []
    for name, digest in FILES.items():
        path = folder / "ragtruth" / name
        if not path.exists():
            print(f"downloading {name}", file=sys.stderr)
            response = httpx.get(URL + name, timeout=300, follow_redirects=True)
            response.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(response.content)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{name} is not the expected version of RAGTruth")
        rows.append([json.loads(line) for line in data.decode("utf-8").splitlines()])
    return cal.sample(*rows)


def advance(client, sample, progress, prompt: str, system: str, final: bool = False,
            allowance: int = PER_DAY) -> str:
    """Do the next requests. Returns "done", "limit", "failed" or "prompt"."""
    seen = progress.test_prompts(sample)
    if seen - {prompt}:
        raise ValueError(f"the test set was already used with {', '.join(sorted(seen))}")
    allowance = min(allowance, MAX_REQUESTS - progress.requests)
    first = client.budget.run_count
    dev = [s for s in sample if s.split == "dev"]
    test = [s for s in sample if s.split == "test"]
    for items, name in ((dev, "main"), (test, "main"), (test[:cal.REPEATED], "repeat")):
        if items is not dev and not final and not seen:
            kappa = cal.compare_to_humans(dev, progress, prompt)["overall"].get("kappa", 0)
            if kappa < cal.TARGET_KAPPA:
                return "prompt"
        left = allowance - (client.budget.run_count - first)
        outcome = cal.run_pass(client, items, progress, prompt, system, name, left)
        if outcome != "done":
            return outcome
    return "done"


def _number(value) -> str:
    return "-" if value is None else f"{value:.2f}"


def _table(result: dict) -> list[str]:
    lines = ["| Set | Answers | Kappa (95%) | Accuracy | Precision | Recall | F1 | TP | FP | FN | TN |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, m in (("All", result["overall"]), *result["tasks"].items()):
        if not m["n"]:
            lines.append(f"| {name} | 0 |" + " - |" * 9)
            continue
        low, high = m["kappa_ci"]
        lines.append(f"| {name} | {m['n']} | {m['kappa']:.2f} ({low:.2f} to {high:.2f}) | "
                     + " | ".join(_number(m[k]) for k in ("accuracy", "precision", "recall", "f1"))
                     + f" | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} |")
    return lines


def report(sample, progress) -> str:
    lines = [f"Requests used: {progress.requests} of {MAX_REQUESTS}."]
    for prompt in dict.fromkeys(p for p, _, _ in progress.verdicts):
        for split in ("dev", "test"):
            items = [s for s in sample if s.split == split]
            result = cal.compare_to_humans(items, progress, prompt)
            if result["unjudged"] == result["items"]:
                continue
            lines += ["", f"### {prompt}, {split} set ({result['unjudged']} of {result['items']} "
                      "not judged)", "", *_table(result)]
            same = cal.compare_passes(items, progress, prompt)
            if same["n"]:
                low, high = same["kappa_ci"]
                lines += ["", f"Judge against itself: {same['accuracy']:.0%} equal verdicts on "
                          f"{same['n']} answers, kappa {same['kappa']:.2f} ({low:.2f} to {high:.2f})."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", action="store_true", help="print results, send nothing")
    parser.add_argument("--prompt", default=PROMPT_VERSION, choices=sorted(PROMPTS))
    parser.add_argument("--final", action="store_true",
                        help="go on to the test set although dev kappa is under the target")
    parser.add_argument("--max-calls", type=int, default=PER_DAY, help="requests in this run")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        sample = load_sample(FOLDER)
        progress = cal.Progress(FOLDER / "progress.jsonl")
        outcome = None
        if not args.report:
            client = build_client()
            # One judge model: a silent fallback would mix two judges.
            client.providers = [p for p in client.providers if p.name == "gemini"]
            outcome = advance(client, sample, progress, args.prompt, PROMPTS[args.prompt],
                              args.final, args.max_calls)
        print(report(sample, progress))
    except (ValueError, OSError, httpx.HTTPError) as exc:
        text = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(f"error: {text}", file=sys.stderr)
        return 1
    if outcome:
        print("\n" + {
            "done": "Finished: every pass is complete.",
            "limit": "Stopped at the request limit. Run again tomorrow to continue.",
            "failed": "Stopped: the provider gave no answer. Run again later to continue.",
            "prompt": f"Dev kappa is under {cal.TARGET_KAPPA}. Try another prompt on dev, or pass "
                      "--final to measure this one on the test set.",
        }[outcome])
    return 3 if outcome == "prompt" else 0


if __name__ == "__main__":
    sys.exit(main())
