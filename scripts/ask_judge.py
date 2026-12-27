"""Ask a judge for its verdicts on the replies of the labelling sheet.

    python scripts/ask_judge.py --judge gemini --allow-external-llm [--env-file PATH]
    python scripts/ask_judge.py --judge claude --allow-external-llm [--env-file PATH] [--model ID]

Reads docs/labelling/correctness-items.jsonl, never your labels. It asks the judge
of the platform, with its prompt unchanged and 5 replies to a request, and writes
one line per reply to docs/labelling/verdicts-<judge>.jsonl, which score_labels.py
reads. Run it again to go on: a reply with a verdict is not asked about again.

--model picks another Claude model that has a price in models.yaml, such as
claude-haiku-5-5. Its verdicts go to verdicts-<model>.jsonl and its price counts
against the same spending cap.

It stops at --max-calls requests, at a daily limit, at Claude's spending cap
(models.yaml) and when the provider refuses twice in a row.

--env-file names another folder's .env (of the main folder, say). Only the key of
the judge is read from it, and the counts of requests and money of that folder
are used (its backend/.llm_cache).
"""

import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.llm_client import CACHE_DIR, AllProvidersFailed, BudgetExceeded, LLMError, build_client  # noqa: E402
from app.core.providers import ProviderError  # noqa: E402
from app.judge.llm_judge import BATCH_SIZE, MAX_REFUSED, JudgeItem, judge  # noqa: E402

FOLDER = ROOT / "docs" / "labelling"
ITEMS = FOLDER / "correctness-items.jsonl"
KEYS = {"gemini": "GEMINI_API_KEY", "claude": "QE_ANTHROPIC_KEY"}
MAX_CALLS = 20  # Gemini's free tier gives its judge model this many a day


class _Watched:
    """The client, keeping the error that judge() only logs."""

    def __init__(self, client):
        self.client, self.error = client, None

    def complete(self, *args, **kwargs):
        try:
            return self.client.complete(*args, **kwargs)
        except LLMError as exc:
            self.error = exc
            raise


def read_items(path: Path) -> list[JudgeItem]:
    # Not splitlines(): a reply may hold U+2028, which is no end of a line here.
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]
    return [JudgeItem(r["id"], r["question"], r["reply"], r["expected_behaviour"], r.get("chunks") or [])
            for r in rows]


def read_verdicts(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]


def _save(path: Path, rows: list[dict]) -> None:
    """All or nothing, so that a stop in the middle leaves the file readable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8", newline="\n")
    os.replace(temp, path)


def ask(client, provider: str, items: list[JudgeItem], out: Path) -> tuple[int, str | None]:
    """Judge what has no verdict in `out` yet. Returns how many replies are still
    without one, and why it stopped early (None if it went through them all)."""
    asked = next(f"{p.name}:{p.models['judge']}" for p in client.providers if p.name == provider)
    rows = read_verdicts(out)
    done = {r["id"] for r in rows if r.get("asked") == asked}
    watched, failures, stopped = _Watched(client), 0, None
    for start in range(0, len(items), BATCH_SIZE):
        # The same five each time, so that a second run sends the same request.
        missing = [i for i in items[start:start + BATCH_SIZE] if i.key not in done]
        if not missing:
            continue
        watched.error = None
        found = judge(watched, missing, provider=provider)
        for key, scores in found.items():
            score = next(s for s in scores if s.metric == "correctness")
            rows.append({"id": key, "asked": asked, "judge": score.judge,
                         "verdict": "pass" if score.passed else "fail",
                         "score": score.value, "reason": score.rationale})
            done.add(key)
        if found:
            _save(out, rows)
        if isinstance(watched.error, BudgetExceeded):
            stopped = str(watched.error)
            break
        # An answer the model would not give, or a broken one, is about these five
        # replies. A provider that does not answer is about the next ones too.
        failures = failures + 1 if isinstance(watched.error, AllProvidersFailed) else 0
        if failures >= MAX_REFUSED:
            stopped = str(watched.error)
            break
    return sum(i.key not in done for i in items), stopped


def _why(exc: ProviderError, key: str | None) -> str:
    """With the provider's own words, which its ProviderError leaves out: they
    are shown here and stored nowhere."""
    body = getattr(exc.__context__, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return str(exc)
    words = f"{error.get('type')}: {error.get('message')}"
    return f"{exc} ({(words.replace(key, '***') if key else words)[:300]})"


def _watch(provider) -> dict:
    """Counts the tokens of the requests, and keeps the last failure and the last
    answer: llm_client and judge() pass on none of these."""
    seen = {"input": 0, "output": 0, "failed": None, "answer": None}
    generate = provider.generate

    def watched(request):
        try:
            reply = generate(request)
        except ProviderError as exc:
            seen["failed"] = _why(exc, provider._api_key)
            used = exc.usage or (0, 0)
            seen["input"] += used[0]
            seen["output"] += used[1]
            raise
        seen["input"] += reply.input_tokens or 0
        seen["output"] += reply.output_tokens or 0
        seen["answer"] = reply.text
        return reply

    provider.generate = watched
    return seen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--judge", choices=sorted(KEYS), required=True)
    parser.add_argument("--allow-external-llm", action="store_true",
                        help="required: the replies are sent to the judge's provider")
    parser.add_argument("--model", help="another Claude model with a price in models.yaml")
    parser.add_argument("--max-calls", type=int, default=MAX_CALLS, help="requests of this run, retries counted")
    parser.add_argument("--env-file", type=Path, help="the .env to take the judge's key from")
    parser.add_argument("--items", type=Path, default=ITEMS)
    parser.add_argument("--out", type=Path, help="default: docs/labelling/verdicts-<judge or model>.jsonl")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not args.allow_external_llm:
        print("error: it sends the replies to an outside provider. Add --allow-external-llm", file=sys.stderr)
        return 2
    if args.max_calls < 1:
        print("error: --max-calls must be at least 1", file=sys.stderr)
        return 2
    cache = CACHE_DIR
    if args.env_file:
        if not args.env_file.is_file():
            print(f"error: there is no file {args.env_file}", file=sys.stderr)
            return 2
        value = dotenv_values(args.env_file).get(KEYS[args.judge])
        if value:
            os.environ.setdefault(KEYS[args.judge], value)
        cache = args.env_file.resolve().parent / "backend" / ".llm_cache"
    client = build_client(cache_dir=cache)
    if not client.ready(args.judge):
        print(f"error: no key for {args.judge} ({KEYS[args.judge]})", file=sys.stderr)
        return 2
    provider = next(p for p in client.providers if p.name == args.judge)
    if args.model:
        priced = sorted(getattr(provider, "prices", {}))
        if args.model not in priced:  # without a price there is no spending cap
            print(f"error: --model needs a price in models.yaml. For {args.judge}: "
                  f"{', '.join(priced) or 'none'}", file=sys.stderr)
            return 2
        provider.models = {**provider.models, "judge": args.model}
    client.budget.per_run = args.max_calls
    # No retry that the limit would not let through: its error would hide the real one.
    client.max_retries = min(client.max_retries, args.max_calls - 1)
    out = args.out or FOLDER / f"verdicts-{args.model or args.judge}.jsonl"
    items = read_items(args.items)
    seen, before = _watch(provider), len(read_verdicts(out))
    left, stopped = ask(client, args.judge, items, out)
    print(f"{args.judge}: {len(items) - left} of {len(items)} replies have a verdict, in {out}")
    print(f"Requests in this run: {client.budget.run_count} of at most {args.max_calls}.")
    cost = (f" Their price: ${provider.cost_usd(provider.models['judge'], seen['input'], seen['output']):.6f}."
            if provider.paid else "")
    print(f"Model: {provider.models['judge']}. Tokens in this run: {seen['input']} in, {seen['output']} out.{cost}")
    if seen["failed"]:
        print(f"A request failed: {seen['failed']}")
    elif seen["answer"] is not None and len(read_verdicts(out)) == before:
        print(f"An answer came but could not be used. It began: {seen['answer'][:500]}")
    if provider.paid:
        print(f"Spent on {args.judge} so far, counted in {cache}: at most "
              f"${client.budget.spent_usd(args.judge):.2f} of ${provider.spend_cap_usd:.2f}.")
    if stopped:
        print(f"Stopped early: {stopped}")
    if left:
        print(f"{left} left. Run the same command again to go on.")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
