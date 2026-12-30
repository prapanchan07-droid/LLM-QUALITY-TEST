"""Generate a test suite for an app and check it against the app.

    python scripts/generate_suite.py --app-id ID --seed-file facts.md
    python scripts/generate_suite.py --app-id ID                        # facts of its profile
    python scripts/generate_suite.py --app-id ID --allow-external-llm   # the same, or see below
    python scripts/generate_suite.py --app-id ID --seed-file facts.md --copy-of SUITE_ID

Nothing is sent to an AI provider without --allow-external-llm: without it the
questions come from templates only. With it, an LLM also writes questions about
the facts of the seed file or of the profile. If the profile has no facts, the
app is asked what it knows (discovery). The last
line makes no new questions and no LLM call: it copies a suite that was made from
this seed file, with the expected values of today's generator.

Run it with no fault switched on: cases the app fails are treated as suspect.
Exit code 0 on success, 1 on failure or if the daily message limit ended it early.
"""

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.adapters.base import NotSent  # noqa: E402
from app.core.allowance import estimate  # noqa: E402
from app.core.repository import OverLimit, PostgresRepository  # noqa: E402
from app.core.runner import build_adapter  # noqa: E402
from app.db import close_pool, open_pool  # noqa: E402
from app.generator.build import Options, create_suite_shell, fill_suite  # noqa: E402
from app.generator.cases import CATEGORIES  # noqa: E402
from app.generator.seed import GeneratorError  # noqa: E402

DISCOVERY_WARNING = (
    "Discovery mode: the app has no facts yet, so it is asked what it knows, and its replies are sent "
    "to a free-tier LLM provider. Use it only with synthetic data, never with real user data."
)


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--seed-file", help="markdown or JSON with facts the app should know")
    parser.add_argument("--categories", help=f"comma separated, from: {', '.join(CATEGORIES)}")
    parser.add_argument("--size", type=int, default=240,
                        help="the most questions the app gets, replacements included")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--name", help="suite name")
    parser.add_argument("--keep-suspect", action="store_true")
    parser.add_argument("--allow-external-llm", action="store_true",
                        help="let a free-tier AI provider read the seed file or the facts (else templates only)")
    parser.add_argument("--no-llm", action="store_true", help="templates only")
    parser.add_argument("--max-llm-calls", type=int, default=10)
    parser.add_argument("--copy-of", help="suite id: same cases, renewed expected values, no LLM")
    parser.add_argument("--held-out", action="store_true",
                        help="keep about 20%% of the questions about facts for a final check")
    parser.add_argument("--public-attacks", action="store_true",
                        help="add the fixed public prompt-injection attacks (docs/API.md)")
    parser.add_argument("--review", default="suite-review.md", help="where to write the review file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, repo=None, client=None,
         adapter_factory=build_adapter) -> int:
    args = parse(argv)
    try:
        seed_text = None
        if args.seed_file:
            try:
                seed_text = Path(args.seed_file).read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as exc:
                raise GeneratorError(f"cannot read the seed file: {type(exc).__name__}") from None
        options = Options(
            seed_text=seed_text, size=args.size, seed=args.seed, keep_suspect=args.keep_suspect,
            allow_external_llm=args.allow_external_llm, use_llm=not args.no_llm,
            max_llm_calls=args.max_llm_calls, copy_of=args.copy_of, public_attacks=args.public_attacks,
            held_out=args.held_out,
            **({"categories": [c.strip() for c in args.categories.split(",") if c.strip()]}
               if args.categories else {}),
        )
        options.validate()
        if repo is None:
            if open_pool() is None:
                raise GeneratorError("DATABASE_URL is not set")
            repo = PostgresRepository()
        suite_id = create_suite_shell(repo, args.app_id, args.name, options)
        if seed_text is None and not repo.list_facts(args.app_id):
            print(f"warning: {DISCOVERY_WARNING}", file=sys.stderr)
        print(f"suite_id={suite_id}", flush=True)
        today = estimate(repo, repo.get_app(args.app_id), options.size)
        if not today["fits_today"]:
            print(f"warning: this may send {options.size} messages, but only {today['left_today']} of "
                  f"the {today['daily_limit']} for today are left", file=sys.stderr)
        meta = asyncio.run(fill_suite(repo, suite_id, options, client, adapter_factory))
        Path(args.review).write_text(meta["review"], encoding="utf-8")
        print(f"included={meta['included']} suspect={meta['suspect']} path={meta['path']} "
              f"llm_calls={meta['llm_calls']} cases_from={meta['cases_from']}")
        print("per metric: " + ", ".join(f"{m}={n}" for m, n in meta["metric_counts"].items()))
        for warning in meta["warnings"]:
            print(f"warning: {warning}", file=sys.stderr)
        print(f"review file: {args.review}")
        if meta["incomplete"]:
            raise GeneratorError(repo.get_suite(suite_id)["generation_error"])
        return 0
    except (GeneratorError, NotSent, OverLimit) as exc:
        print(f"error: {exc}", file=sys.stderr)
    except Exception as exc:  # a message could hold a URL or a key
        print(f"error: unexpected {type(exc).__name__}", file=sys.stderr)
    finally:
        close_pool()
    return 1


if __name__ == "__main__":
    sys.exit(main())
