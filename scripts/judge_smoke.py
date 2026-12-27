"""Live check of the judge on the stored demo run: real Gemini free-tier calls.

    python scripts/judge_smoke.py --allow-external-llm [run_id]

At most 10 results, 5 per call, within a budget of 15 requests. Prints verdicts
only and stores nothing. Not for tests or CI.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import seed_demo  # noqa: E402
from app.core.evaluator import judge_item  # noqa: E402
from app.core.llm_client import build_client  # noqa: E402
from app.core.repository import PostgresRepository  # noqa: E402
from app.db import close_pool, open_pool  # noqa: E402
from app.judge.llm_judge import judge  # noqa: E402

MAX_ITEMS = 10
BUDGET = 15


def pick_run(repo, run_id: str | None) -> dict | None:
    if run_id:
        return repo.get_run(run_id)
    app = repo.find_app(seed_demo.APP_NAME)
    suite = app and repo.find_suite(app["id"], seed_demo.SUITE_NAME)
    runs = repo.list_runs(suite["id"]) if suite else []
    return next((r for r in runs if r["status"] == "completed"), None)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--allow-external-llm" not in args:
        print("This sends stored replies to Gemini's free tier: add --allow-external-llm.", file=sys.stderr)
        return 2
    args.remove("--allow-external-llm")
    if open_pool() is None:
        print("DATABASE_URL is not set. Add it to .env.", file=sys.stderr)
        return 1
    try:
        repo = PostgresRepository()
        run = pick_run(repo, args[0] if args else None)
        if run is None:
            print("No completed demo run. Seed and run the suite first.", file=sys.stderr)
            return 1
        cases = {c["id"]: c for c in repo.list_cases(run["suite_id"])}
        results = sorted(repo.list_results(run["id"]), key=lambda r: r["test_case_id"])
        items = [
            item for r in results if not r["error"]
            if (item := judge_item(r, cases[r["test_case_id"]]))
        ][:MAX_ITEMS]
    finally:
        close_pool()

    client = build_client()
    # Gemini only: a silent fallback would not prove that Gemini works.
    client.providers = [p for p in client.providers if p.name == "gemini"]
    client.budget.per_run = BUDGET
    verdicts = judge(client, items)

    print(f"run {run['id']}: {len(verdicts)} of {len(items)} items judged, "
          f"{client.budget.run_count} requests used (budget {BUDGET})")
    for number, item in enumerate(items, 1):
        for score in verdicts.get(item.key, []):
            verdict = "pass" if score.passed else "fail"
            print(f"  {number:2} {score.metric:12} {verdict} {score.value:.2f} [{score.judge}]")
    return 0 if items and len(verdicts) == len(items) else 1


if __name__ == "__main__":
    sys.exit(main())
