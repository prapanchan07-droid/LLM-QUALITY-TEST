"""Release gate: compare a candidate with a baseline and say pass or block.

    qe_gate.py --api-url URL --baseline-run ID --candidate-run ID
    qe_gate.py --api-url URL --suite ID --candidate-version ID --baseline-run ID
               [--repeats 3] [--judge --allow-external-llm]
    qe_gate.py --report FILE

The admin key is read from the QE_ADMIN_KEY environment variable only.
Exit code: 0 pass, 1 block, 2 the gate could not run.
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402

from app.adapters.secret_names import SECRET_NAME  # noqa: E402
from app.core.root_cause import PARTS, ROOT_CAUSES  # noqa: E402
from app.gate.gate import DEFAULT_POLICY, GateError, evaluate, make_policy  # noqa: E402

EXIT = {"pass": 0, "block": 1}
POLL_SECONDS = 5
# Of the connection settings that differ, only numbers and texts like the name of a
# model are printed. Anything else may be a prompt.
PRINTABLE = re.compile(r"[A-Za-z0-9_./:@+-]{0,60}")
MAX_SETTINGS = 20
# uvicorn closes a connection after 5 idle seconds. Reusing one at that moment
# fails, and a failed POST /runs must not be repeated, so drop idle ones sooner.
KEEPALIVE_SECONDS = 2


class CliError(Exception):
    pass


def progress(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


class Api:
    def __init__(self, url: str, transport=None):
        key = os.environ.get("QE_ADMIN_KEY", "")
        parts = urlsplit(url)
        if key and parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
            progress("warning: sending the admin key over plain http")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.http = httpx.Client(base_url=url, headers=headers, timeout=120, transport=transport,
                                 limits=httpx.Limits(keepalive_expiry=KEEPALIVE_SECONDS))

    def call(self, method: str, path: str, **kwargs):
        try:
            response = self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise CliError(f"cannot reach the API: {type(exc).__name__}") from None
        if response.status_code == 401:
            raise CliError("the API refused the request (401): set QE_ADMIN_KEY to the server's key")
        if not response.is_success:
            try:
                detail = response.json()["detail"]
            except (ValueError, KeyError, TypeError):
                detail = "no detail"
            raise CliError(f"{method} {path} failed with HTTP {response.status_code}: {detail}")
        try:
            return response.json()
        except ValueError:
            raise CliError(f"{method} {path} did not return JSON") from None


def run_candidate(api: Api, args, sleep=time.sleep, clock=time.monotonic) -> str:
    """Run the suite for the candidate version and evaluate it. Returns the run id."""
    deadline = clock() + args.timeout

    def wait(path: str, done, label: str) -> dict:
        while True:
            body = api.call("GET", path)
            if done(body):
                return body
            if clock() >= deadline:
                raise CliError(f"timed out after {args.timeout:.0f} s waiting for the {label}")
            sleep(POLL_SECONDS)

    run_id = api.call("POST", "/runs", json={
        "app_version_id": args.candidate_version, "suite_id": args.suite,
        "repeats": args.repeats,
    })["id"]
    progress(f"started candidate run {run_id}")
    run = wait(f"/runs/{run_id}", lambda r: r["status"] in ("completed", "failed"), "run")
    progress(f"run {run['status']}: {run['counts']['results']} of {run['expected_results']} results"
             + (f" ({run['error']})" if run.get("error") else ""))
    claude = args.judge and args.judge_by == "claude"
    api.call("POST", f"/runs/{run_id}/evaluate", params={
        "judge": str(args.judge).lower(), "allow_external_llm": str(args.allow_external_llm).lower(),
        **({"judge_by": "claude", "allow_claude": str(args.allow_claude).lower()} if claude else {})})
    progress("evaluating")
    summary = wait(f"/runs/{run_id}/summary",
                   lambda s: s["evaluation_status"] in ("done", "failed"), "evaluation")
    if summary["evaluation_status"] == "failed":
        raise CliError(f"evaluation failed: {summary['evaluation_error']}")
    return run_id


def from_report(path: str, overrides: dict) -> dict:
    """Gate a saved comparison, or the JSON this tool wrote, without any API."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise CliError(f"cannot read the report: {type(exc).__name__}") from None
    report = data.get("comparison", data) if isinstance(data, dict) else None
    if not isinstance(report, dict):
        raise CliError("the report is not a comparison")
    policy = make_policy(overrides)
    return {**evaluate(report, policy), "policy": policy,
            "baseline_run_id": report.get("baseline_run_id"),
            "candidate_run_id": report.get("candidate_run_id"), "comparison": report}


def _rows(result: dict) -> list[dict]:
    rows = []
    for name, m in result["comparison"]["metrics"].items():
        policy = result["policy"]
        if name in policy["gated_metrics"]:
            gated = "yes"
        elif (name in policy["judge_metrics"] and m["cases_scored"] >= policy["min_judged_cases"]
              and m.get("calibrated", True)):
            gated = "yes"
        else:
            gated = "no"
        rate = lambda side: "-" if side is None else f"{side['pass_rate']:.0%} ({side['passed']}/{side['total']})"
        rows.append({
            "name": name, "cases": m["cases_scored"], "gated": gated,
            "groups": m.get("groups_scored", m["cases_scored"]),
            "baseline": rate(m["baseline"]), "candidate": rate(m["candidate"]),
            "change": "-" if m["delta"] is None else f"{m['delta'] * 100:+.0f}",
            "range": "-" if m["delta_ci"] is None else
                     f"{m['delta_ci'][0] * 100:+.0f} to {m['delta_ci'][1] * 100:+.0f}",
            "verdict": m["verdict"].replace("_", " "),
        })
    return rows


def _causes(result: dict, key: str = "root_causes", known: dict = ROOT_CAUSES) -> tuple[list[dict], str | None]:
    """The causes that occur in either run, and the one that grew most. Empty
    for comparisons stored before the labels existed. With "failed_parts" and
    PARTS the same for the parts of the app."""
    causes = result["comparison"].get(key)
    if causes is None:
        return [], None
    # The database does not keep the order of the keys.
    order = {name: i for i, name in enumerate(known)}
    before, after, change = causes["baseline"], causes["candidate"], causes["change"]
    names = sorted((n for n in before if before[n] or after[n]),
                   key=lambda n: (-change[n], order.get(n, len(order)), n))
    rows = [{"name": n, "meaning": known.get(n, n), "baseline": before[n],
             "candidate": after[n], "change": change[n]} for n in names]
    return rows, causes["grew_most"]


def without_texts(result: dict) -> dict:
    """The output of a CI job can be public, so of a changed prompt only its place
    in the settings is left. The API returns the texts."""
    report = result["comparison"]
    if not report.get("settings_changed"):
        return result

    def private(change: dict) -> bool:
        return bool(SECRET_NAME.search(change["setting"].rpartition(".")[2])) or any(
            isinstance(value, str) and not PRINTABLE.fullmatch(value)
            for value in (change["baseline"], change["candidate"]))

    changed = [{**c, "baseline": None, "candidate": None} if private(c) else c
               for c in report["settings_changed"]]
    return {**result, "comparison": {**report, "settings_changed": changed}}


def _settings(result: dict, code=str) -> tuple[list[tuple], str | None]:
    """[(setting, baseline, candidate)] to print, and a last line. `code` marks
    what comes from the settings."""
    changed = result["comparison"].get("settings_changed", [])  # missing before T17b
    if changed is None:
        return [], "Not known: at least one of the runs is older than this list."

    def shown(value) -> str:
        if value is None:
            return "(not set)"
        return code(value if value and isinstance(value, str) else json.dumps(value))

    rows = []
    for c in changed[:MAX_SETTINGS]:
        values = c["baseline"], c["candidate"]
        rows.append((code(" ".join(c["setting"].split())),
                     *(("(not printed)",) * 2 if values == (None, None) else map(shown, values))))
    more = len(changed) - len(rows)
    return rows, f"{more} more: see settings_changed in the comparison." if more else None


def as_text(result: dict) -> str:
    blocked = result["verdict"] == "block"
    lines = ["BLOCK: do not release this candidate." if blocked
             else "PASS: no reason found to hold back this candidate."]
    if result["reasons"]:
        lines += ["", "Why:"] + [f"  - {r['message']}" for r in result["reasons"]]
    if result["warnings"]:
        lines += ["", "Worth knowing:"] + [f"  - {w}" for w in result["warnings"]]
    lines += ["", "Pass rates, baseline -> candidate:"]
    for r in _rows(result):
        note = "" if r["gated"] == "yes" else " (not gated)"
        lines.append(f"  {r['name']:13} {r['baseline']:>15} -> {r['candidate']:<15} {r['verdict']}{note}")
    causes, top = _causes(result)
    if causes:
        lines += ["", "Why cases failed (number of cases), baseline -> candidate:"]
    for r in causes:
        note = " (grew most)" if r["name"] == top else ""
        lines.append(f"  {r['name']:18} {r['baseline']:>4} -> {r['candidate']:<4} {r['meaning']}{note}")
    parts, top = _causes(result, "failed_parts", PARTS)
    if parts:
        lines += ["", "Which part of the app failed (number of cases), baseline -> candidate:"]
    for r in parts:
        note = " (grew most)" if r["name"] == top else ""
        lines.append(f"  {r['name']:18} {r['baseline']:>4} -> {r['candidate']:<4} {r['meaning']}{note}")
    changed, last = _settings(result)
    if changed or last:
        lines += ["", "Connection settings that differ, baseline -> candidate:"]
    lines += [f"  {name}: " + ("changed, not printed here" if before == after else f"{before} -> {after}")
              for name, before, after in changed]
    lines += [f"  {last}"] if last else []
    return "\n".join(lines)


def _code(text: str) -> str:
    fence = "`" * (1 + max(map(len, re.findall("`+", text)), default=0))
    return f"{fence} {text} {fence}"


def _md(message: str) -> str:
    """Quoted questions and replies as code, so that nothing in them becomes
    markup, a link or a mention."""
    return re.sub("“([^”]*)”", lambda quoted: _code(quoted[1]), message)


def as_markdown(result: dict) -> str:
    report = result["comparison"]
    lines = [
        f"## Release gate: {'BLOCK' if result['verdict'] == 'block' else 'PASS'}",
        "",
        f"Baseline `{result['baseline_run_id']}`, candidate `{result['candidate_run_id']}`, "
        f"{report['cases_compared']} cases.",
        "",
        f"| Metric | Cases | Groups | Baseline | Candidate | Change (points) | {report['confidence']:.0%} range | Result | Gated |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    lines += [
        "| {name} | {cases} | {groups} | {baseline} | {candidate} | {change} | {range} | {verdict} | {gated} |".format(**r)
        for r in _rows(result)
    ]
    causes, top = _causes(result)
    if "root_causes" in report:
        lines += ["", "### Root causes", ""]
        if causes:
            lines += ["| Cause | Meaning | Baseline (cases) | Candidate (cases) | Change |",
                      "|---|---|---|---|---|"]
            lines += [f"| {r['name']} | {r['meaning']} | {r['baseline']} | {r['candidate']} | "
                      f"{r['change']:+d} |" for r in causes]
            lines += ["", f"Grew most: **{top}**." if top else "No cause grew."]
        else:
            lines.append("No case failed.")
    parts, top = _causes(result, "failed_parts", PARTS)
    if parts:
        lines += ["", "### Failed part of the app", "",
                  "| Part | Meaning | Baseline (cases) | Candidate (cases) | Change |", "|---|---|---|---|---|"]
        lines += [f"| {r['name']} | {r['meaning']} | {r['baseline']} | {r['candidate']} | {r['change']:+d} |"
                  for r in parts]
        lines += ["", f"Grew most: **{top}**." if top else "No part grew."]
    changed, last = _settings(result, lambda text: _code(text).replace("|", "\\|"))
    if changed or last:
        lines += ["", "### Connection settings that differ", ""]
    if changed:
        lines += ["| Setting | Baseline | Candidate |", "|---|---|---|"]
        lines += [f"| {' | '.join(row)} |" for row in changed] + [""] * bool(last)
    lines += [last] if last else []
    lines += ["", "### Reasons", ""]
    lines += [f"- **{r['code']}**: {_md(r['message'])}" for r in result["reasons"]] or ["None."]
    lines += ["", "### Warnings", ""]
    lines += [f"- {_md(w)}" for w in result["warnings"]] or ["None."]
    return "\n".join(lines)


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api-url")
    parser.add_argument("--baseline-run")
    parser.add_argument("--candidate-run")
    parser.add_argument("--suite")
    parser.add_argument("--candidate-version")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--judge", action="store_true", help="also use the LLM judge")
    parser.add_argument("--allow-external-llm", action="store_true",
                        help="the judge may send the replies to a free-tier LLM provider")
    parser.add_argument("--judge-by", choices=("gemini", "claude"), default="gemini",
                        help="which judge; claude is paid and is reported only, it never blocks")
    parser.add_argument("--allow-claude", action="store_true",
                        help="the judge may send the replies to Claude, made by Anthropic, a paid service")
    parser.add_argument("--timeout", type=float, default=900, help="seconds for run and evaluation")
    parser.add_argument("--report", help="gate a saved comparison JSON")
    parser.add_argument("--policy", help="JSON file with policy overrides")
    parser.add_argument("--on-inconclusive", choices=("block", "warn", "pass"))
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text")
    args = parser.parse_args(argv)
    if args.judge and not args.allow_external_llm:
        parser.error("--judge sends the app's replies to an external LLM: add --allow-external-llm")
    if args.judge and args.judge_by == "claude" and not args.allow_claude:
        parser.error("--judge-by claude sends the app's replies to Claude, made by Anthropic, a paid service: "
                     "add --allow-claude")
    if not args.report:
        if not (args.api_url and args.baseline_run):
            parser.error("--api-url and --baseline-run are required without --report")
        if bool(args.candidate_run) == bool(args.suite or args.candidate_version):
            parser.error("give --candidate-run, or --suite with --candidate-version")
        if not args.candidate_run and not (args.suite and args.candidate_version):
            parser.error("--suite and --candidate-version go together")
    return args


def main(argv: list[str] | None = None, transport=None, sleep=time.sleep) -> int:
    args = parse(argv)  # argparse exits with 2 on bad arguments
    try:
        overrides = {}
        if args.policy:
            try:
                overrides = json.loads(Path(args.policy).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                raise CliError(f"cannot read the policy file: {type(exc).__name__}") from None
        if args.on_inconclusive:
            overrides = {**overrides, "on_inconclusive": args.on_inconclusive}
        make_policy(overrides)  # fail before spending a run
        if args.report:
            result = from_report(args.report, overrides)
        else:
            api = Api(args.api_url, transport)
            candidate = args.candidate_run or run_candidate(api, args, sleep)
            result = api.call("POST", "/gate", json={
                "baseline_run_id": args.baseline_run, "candidate_run_id": candidate,
                "policy": overrides,
            })
        render = {"text": as_text, "markdown": as_markdown,
                  "json": lambda r: json.dumps(r, indent=2)}[args.format]
        output = render(without_texts(result))
        code = EXIT[result["verdict"]]
        print(output)
    except (CliError, GateError) as exc:
        progress(f"error: {exc}")
        return 2
    except Exception as exc:  # a traceback must never turn into "block"
        progress(f"error: unexpected {type(exc).__name__}")
        return 2
    return code


if __name__ == "__main__":
    # A quoted reply can be in any script, and Windows files default to one.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
