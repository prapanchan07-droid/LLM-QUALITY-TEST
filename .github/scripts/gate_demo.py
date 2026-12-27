"""Steps of .github/workflows/gate-demo.yml that talk to the two local servers.

    gate_demo.py wait             until the API and the mock app answer
    gate_demo.py prepare          app, template-only suite, evaluated baseline
    gate_demo.py fault NAME|none  switch the mock app's fault

Keys come from the environment: QE_ADMIN_KEY and MOCK_APP_TEST_KEY.
"""

import os
import sys
import time
from pathlib import Path

import httpx

API, MOCK = os.environ["API_URL"], os.environ["MOCK_URL"]
SEED = Path(__file__).resolve().parents[2] / "scripts" / "seeds" / "mock_app.md"
MINIMUM_CASES = 100
LIMIT_S = 300


def call(method: str, path: str, base: str = API, key: str = "QE_ADMIN_KEY", **kwargs) -> dict:
    response = httpx.request(method, base + path, timeout=60, **kwargs,
                             headers={"Authorization": f"Bearer {os.environ[key]}"})
    if not response.is_success:
        sys.exit(f"{method} {path}: HTTP {response.status_code} {response.text[:300]}")
    return response.json()


def until(path: str, field: str, done: str) -> dict:
    deadline = time.monotonic() + LIMIT_S
    while time.monotonic() < deadline:
        body = call("GET", path)
        if body[field] == done:
            return body
        if body[field] == "failed":
            sys.exit(f"{path}: failed ({body.get('error') or body.get('evaluation_error')})")
        time.sleep(1)
    sys.exit(f"{path}: not {done} after {LIMIT_S} s")


def wait() -> None:
    for url in (API, MOCK):
        for _ in range(60):
            try:
                if httpx.get(f"{url}/health", timeout=2).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(1)
        else:
            sys.exit(f"{url} does not answer")
    # The random admin key must really be required.
    status = httpx.get(f"{API}/apps", timeout=10).status_code
    if status != 401:
        sys.exit(f"GET /apps without the admin key gave HTTP {status}, expected 401")
    print("both servers answer, and the API needs its admin key")


def prepare() -> None:
    app = call("POST", "/apps", json={
        "name": "gate demo", "endpoint_url": f"{MOCK}/chat", "auth_env_var": "MOCK_APP_TEST_KEY"})["id"]
    version = {label: call("POST", f"/apps/{app}/versions", json={"label": label})["id"]
               for label in ("baseline", "candidate", "candidate-hallucinate")}
    suite = call("POST", f"/apps/{app}/generate-suite", json={
        "seed_text": SEED.read_text(encoding="utf-8"), "use_llm": False})["suite_id"]
    made = until(f"/suites/{suite}/generation", "status", "done")["metadata"]
    print(f"suite: {made['included']} cases, path {made['path']}, {made['llm_calls']} LLM calls")
    if made["path"] != "template" or made["llm_calls"] or made["included"] < MINIMUM_CASES:
        sys.exit("expected a template-only suite with enough cases")

    run = call("POST", "/runs", json={
        "app_version_id": version["baseline"], "suite_id": suite, "repeats": 3})["id"]
    until(f"/runs/{run}", "status", "completed")
    call("POST", f"/runs/{run}/evaluate", params={"judge": "false"})
    until(f"/runs/{run}/summary", "evaluation_status", "done")
    print(f"baseline run {run} is evaluated")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        out.write(f"suite={suite}\nbaseline={run}\ncandidate={version['candidate']}\n"
                  f"hallucinate={version['candidate-hallucinate']}\n")


def fault(name: str) -> None:
    body = call("POST", "/admin/faults", MOCK, "MOCK_APP_TEST_KEY",
                json={"faults": [] if name == "none" else [name]})
    print(f"mock app faults: {body['faults']}")


if __name__ == "__main__":
    {"wait": wait, "prepare": prepare, "fault": fault}[sys.argv[1]](*sys.argv[2:])
