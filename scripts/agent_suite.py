"""Make a suite from a pack file for a chatbot that acts through tools (T24).

    python scripts/agent_suite.py APP_ID scripts/packs/agent_bot.yaml

QE_API_URL (default http://127.0.0.1:8000) and QE_ADMIN_KEY name the platform.
"""

import argparse
import os
import sys
from pathlib import Path

import httpx
import yaml


def main(argv: list[str] | None = None, client: httpx.Client | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("app_id")
    parser.add_argument("pack", type=Path)
    args = parser.parse_args(argv)
    key = (os.environ.get("QE_ADMIN_KEY") or "").strip()
    client = client or httpx.Client(
        base_url=os.environ.get("QE_API_URL", "http://127.0.0.1:8000"), timeout=60,
        headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        pack = yaml.safe_load(args.pack.read_text(encoding="utf-8"))
        answer = client.post(f"/apps/{args.app_id}/agent-suite", json=pack)
    except (OSError, yaml.YAMLError) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except httpx.HTTPError as exc:  # its message can quote the key's header
        print(f"error: {type(exc).__name__}", file=sys.stderr)
        return 2
    if answer.status_code != 201:
        print(f"error: HTTP {answer.status_code}: {answer.text[:500]}", file=sys.stderr)
        return 2
    print(f"suite {answer.json()['suite_id']} with {answer.json()['cases']} cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
