"""Calibrate the faithfulness judge against RAGTruth's human labels (T11).

    python scripts/calibrate_judge.py              # continue; run once a day
    python scripts/calibrate_judge.py --report     # print results, no requests
    python scripts/calibrate_judge.py --judge claude --model claude-haiku-5-5 --set dev [--env-file PATH]

Gemini's free tier allows 20 requests a day for the judge's model, and a full
calibration needs 36. Progress is kept in backend/.calibration/.
Order: 60 dev answers; if kappa is at least 0.6 (or with --final), the 90 test
answers once, then 30 of them again to see whether the judge agrees with itself.
--set judges one set only. The test set still waits for the whole dev set and its
kappa, unless --final.

--judge claude is paid (QE_ANTHROPIC_KEY) and needs --set. It has the same
answers, prompt and order, and its own progress file, progress-<model>.jsonl, so
Gemini's verdicts are never touched. --model picks a model with a price in
models.yaml, and its spending cap holds. --env-file names another folder's .env:
only the judge's key is read from it, and that folder's counts of requests and
money are used.

Exit code 0: finished or nothing left to do today. 1: an error. 3: the test set
may not be judged yet (dev kappa under 0.6, or the dev set not finished).
"""

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.llm_client import CACHE_DIR, build_client  # noqa: E402
from app.core.providers import ProviderError  # noqa: E402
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
KEYS = {"gemini": "GEMINI_API_KEY", "claude": "QE_ANTHROPIC_KEY"}
# Requests of one run. Claude's test set with its repeats takes 24.
MAX_CALLS = {"gemini": PER_DAY, "claude": 40}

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
            allowance: int = PER_DAY, sets: tuple = ("dev", "test"), provider: str | None = None) -> str:
    """Do the next requests of the chosen sets. Returns "done", "limit", "failed",
    "prompt" or "dev first"."""
    seen = progress.test_prompts(sample)
    if seen - {prompt}:
        raise ValueError(f"the test set was already used with {', '.join(sorted(seen))}")
    allowance = min(allowance, MAX_REQUESTS - progress.requests)
    first = client.budget.run_count
    dev = [s for s in sample if s.split == "dev"]
    test = [s for s in sample if s.split == "test"]
    for items, name in ((dev, "main"), (test, "main"), (test[:cal.REPEATED], "repeat")):
        if ("dev" if items is dev else "test") not in sets:
            continue
        if items is not dev and not final and not seen:
            if not all((prompt, "main", s.id) in progress.verdicts for s in dev):
                return "dev first"
            kappa = cal.compare_to_humans(dev, progress, prompt)["overall"].get("kappa", 0)
            if kappa < cal.TARGET_KAPPA:
                return "prompt"
        left = allowance - (client.budget.run_count - first)
        outcome = cal.run_pass(client, items, progress, prompt, system, name, left, provider)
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


def count_tokens(provider) -> list[int]:
    """[input, output] of the requests from now on, failed ones included where
    the provider says what they used."""
    used, generate = [0, 0], provider.generate

    def counted(request):
        try:
            reply = generate(request)
        except ProviderError as exc:
            for i, n in enumerate(exc.usage or ()):
                used[i] += n
            raise
        used[0] += reply.input_tokens or 0
        used[1] += reply.output_tokens or 0
        return reply

    provider.generate = counted
    return used


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", action="store_true", help="print results, send nothing")
    parser.add_argument("--prompt", default=PROMPT_VERSION, choices=sorted(PROMPTS))
    parser.add_argument("--final", action="store_true",
                        help="go on to the test set although dev kappa is under the target")
    parser.add_argument("--max-calls", type=int, help="requests in this run (20; claude: 40)")
    parser.add_argument("--judge", default="gemini", choices=sorted(KEYS))
    parser.add_argument("--model", help="a Claude model with a price in models.yaml")
    parser.add_argument("--set", choices=("dev", "test"), help="judge this set only (claude needs it)")
    parser.add_argument("--env-file", type=Path, help="the .env to take the judge's key from")
    args = parser.parse_args(argv)
    claude = args.judge == "claude"
    max_calls = MAX_CALLS[args.judge] if args.max_calls is None else args.max_calls
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.model and not claude:
            raise ValueError("--model is for --judge claude")
        if claude and not (args.set or args.report):
            raise ValueError("--judge claude needs --set dev or --set test")
        if max_calls < 1:
            raise ValueError("--max-calls must be at least 1")
        cache = CACHE_DIR
        if args.env_file:
            if not args.env_file.is_file():
                raise ValueError(f"there is no file {args.env_file}")
            value = dotenv_values(args.env_file).get(KEYS[args.judge])
            if value:
                os.environ.setdefault(KEYS[args.judge], value)
            cache = args.env_file.resolve().parent / "backend" / ".llm_cache"
        client = provider = used = outcome = None
        if claude or not args.report:
            client = build_client(cache_dir=cache)
            provider = next(p for p in client.providers if p.name == args.judge)
        if args.model:
            priced = sorted(getattr(provider, "prices", {}))
            if args.model not in priced:  # without a price there is no spending cap
                raise ValueError(f"--model needs a price in models.yaml: {', '.join(priced)}")
            provider.models = {**provider.models, "judge": args.model}
        sample = load_sample(FOLDER)
        # Gemini keeps the file it has always had, each Claude model its own.
        name = f"progress-{provider.models['judge']}.jsonl" if claude else "progress.jsonl"
        progress = cal.Progress(FOLDER / name)
        if not args.report:
            if claude:
                if not client.ready("claude"):
                    raise ValueError(f"no key for claude ({KEYS['claude']})")
                client.budget.per_run = max_calls
                # No retry that the limit would not let through: its error would hide the real one.
                client.max_retries = min(client.max_retries, max_calls - 1)
            else:
                # One judge model: a silent fallback would mix two judges.
                client.providers = [p for p in client.providers if p.name == "gemini"]
            used = count_tokens(provider)
            outcome = advance(client, sample, progress, args.prompt, PROMPTS[args.prompt],
                              args.final, max_calls, (args.set,) if args.set else ("dev", "test"),
                              "claude" if claude else None)
        if claude:
            print(f"Judge: claude:{provider.models['judge']}")
        print(report(sample, progress))
        if used:
            price = (f" Their price: ${provider.cost_usd(provider.models['judge'], *used):.4f}."
                     if provider.paid else "")
            print(f"\nTokens in this run: {used[0]} in, {used[1]} out.{price}")
            if provider.paid:
                print(f"Spent on claude so far, counted in {cache}: at most "
                      f"${client.budget.spent_usd('claude'):.4f} of ${provider.spend_cap_usd:.2f}.")
    except (ValueError, OSError, httpx.HTTPError) as exc:
        text = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(f"error: {text}", file=sys.stderr)
        return 1
    if outcome:
        print("\n" + {
            "done": f"Finished: the {args.set} set is complete." if args.set
                    else "Finished: every pass is complete.",
            "limit": "Stopped at the request limit. Run again "
                     f"{'' if claude else 'tomorrow '}to continue.",
            "failed": "Stopped without verdicts, for the reason above. Run again later to continue."
                      if claude else "Stopped: the provider gave no answer. Run again later to continue.",
            "dev first": "The test set waits for the dev set: run --set dev first, or pass --final.",
            "prompt": f"Dev kappa is under {cal.TARGET_KAPPA}. Try another prompt on dev, or pass "
                      "--final to measure this one on the test set.",
        }[outcome])
    return 3 if outcome in ("prompt", "dev first") else 0


if __name__ == "__main__":
    sys.exit(main())
