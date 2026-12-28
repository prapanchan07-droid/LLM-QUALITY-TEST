"""Repository analysis from the command line (T56).

    analyse_repo.py --api-url URL --app APP_ID https://github.com/owner/repo [--json]

It asks the API, which reads the repository without running anything in it and
stores nothing. The admin key is read from the QE_ADMIN_KEY environment variable
only. Exit code: 0 done, 2 could not run.
"""

import argparse
import json
import os
import sys
from urllib.parse import urlsplit

import httpx

TIMEOUT_S = 120  # the server stops an analysis after 60


class CliError(Exception):
    pass


def ask(api_url: str, app_id: str, link: str, transport=None) -> dict:
    key = os.environ.get("QE_ADMIN_KEY", "")
    parts = urlsplit(api_url)
    if key and parts.scheme == "http" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        print("warning: sending the admin key over plain http", file=sys.stderr)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with httpx.Client(base_url=api_url, headers=headers, timeout=TIMEOUT_S, transport=transport) as http:
            response = http.post(f"/apps/{app_id}/repo-analysis", json={"url": link})
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise CliError(f"cannot reach the API: {type(exc).__name__}") from None
    if response.status_code == 401:
        raise CliError("the API refused the request (401): set QE_ADMIN_KEY to the server's key")
    try:
        data = response.json()
    except ValueError:
        raise CliError(f"the API answered HTTP {response.status_code} without JSON") from None
    if response.status_code != 200:
        detail = data.get("detail") if isinstance(data, dict) else None
        raise CliError(f"HTTP {response.status_code}: {detail or 'no detail'}")
    return data


def plain(value) -> str:
    """Text from a repository must not steer the terminal."""
    return "".join(c if c.isprintable() else "?" for c in str(value))


def _at(item: dict) -> str:
    if not item.get("file"):
        return ""
    return plain(item["file"]) + (f":{item['line']}" if item.get("line") else "")


def lines(found: dict) -> list[str]:
    """The result for a person to read. --json gives all of it."""
    repository, files = found["repository"], found["files"]
    out = [f"{plain(repository['owner'])}/{plain(repository['repo'])} at {plain(repository['ref'])} "
           f"({repository['commit'][:10]}){' folder ' + plain(repository['folder']) if repository['folder'] else ''}",
           f"files read: {files['read']} of {files['in_folder']}"
           + ("" if found["not_read"]["complete"] else " (NOT ALL: see --json)")]

    def section(title: str, rows: list[str]) -> None:
        out.append(f"\n{title}: {len(rows) if rows else 'none found'}")
        out.extend(f"  {row}" for row in rows)

    section("Secrets", [f"{plain(s['kind'])}  {_at(s)}" for s in found["secrets"]])
    section("Concerns", [f"{plain(c['check'])}  {_at(c)}" for c in found["concerns"]])
    section("Services", [f"{plain(s['name'])}  ({plain(s['file'])})" for s in found["services"]])
    section("Settings", [f"{s['setting']} = {plain(s['value'])}  {_at(s)}" for s in found["settings"]])
    section("System prompts", [f"{plain(p['name'])}  {_at(p)}"
                               + (" (built in code)" if p["built_in_code"] else f" ({p['characters']} characters)")
                               for p in found["prompts"]])
    section("Chat routes", [f"{r['method']} {plain(r['path'])}  send '{plain(r['body_field'])}', read "
                            f"'{plain(r['reply_path'])}'  {_at(r)}" for r in found["routes"]])
    section("Tools", [f"{plain(t['name'])}{'  changes something' if t['changes'] else ''}  {_at(t)}"
                      for t in found["tools"]])
    section("Documents", [f"{plain(d['file'])}"
                          + (f"  NOT TO SEND: {plain(d['not_to_send'])}" if d["not_to_send"] else "")
                          for d in found["documents"]])
    section("Private phrases (shortened)", [f"{plain(p['phrase'])}  {_at(p)}" for p in found["private_phrases"]])
    out.append("")
    out.extend(f"Note: {plain(note)}" for note in found["not_done"])
    out.append(f"Analyses left today: {found['analyses_left_today']}")
    return out


def main(argv=None, transport=None) -> int:
    parser = argparse.ArgumentParser(description="Check a public GitHub repository through the platform's API")
    parser.add_argument("link", help="https://github.com/owner/repo, or .../tree/branch/folder")
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--app", required=True, help="id of the app the analysis is for")
    parser.add_argument("--json", action="store_true", help="print the whole result as JSON")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # a console that cannot show a character
    try:
        found = ask(args.api_url, args.app, args.link, transport)
    except CliError as exc:
        print(f"error: {plain(exc)}", file=sys.stderr)
        return 2
    print(json.dumps(found, indent=2) if args.json else "\n".join(lines(found)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
