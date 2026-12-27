"""The listing endpoints (T06c) and names in replies (T14), with the fake repository."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.adapters.base import AdapterResponse
from app.api.routes import get_repository
from app.core.evaluator import evaluate_run
from app.core.runner import run_suite
from app.main import app as platform_app
from fake_repo import FakeRepository

MISSING = "00000000-0000-0000-0000-000000000000"
PATHS = ["/apps", f"/apps/{MISSING}/versions", f"/apps/{MISSING}/suites", f"/suites/{MISSING}/cases"]


@pytest.fixture
def repo():
    repo = FakeRepository()
    platform_app.dependency_overrides[get_repository] = lambda: repo
    yield repo
    platform_app.dependency_overrides.clear()


@pytest.fixture
def api(repo):
    return TestClient(platform_app)


def case(n, excluded=False):
    return {"category": "grounded", "group_key": f"fact:f{n % 2}", "tags": ["llm"],
            "input": {"message": f"q{n}"}, "expected": {"language": "en"},
            "excluded": excluded, "suspect_reason": "contains: missing" if excluded else None}


@pytest.fixture
def ids(repo):
    app = repo.create_app("first", "http://x.test/chat", "FIRST_TEST_KEY", {"note": "profile-text"})
    repo.create_app("second", "http://y.test/chat", "SECOND_TEST_KEY", {})
    repo.create_version(app, "v1", None)
    repo.create_version(app, "v2", "notes")
    plain = repo.create_suite(app, "by hand", "base", [{"category": "c", "input": {}, "expected": {}}])
    generated = repo.create_suite(app, "generated", "generated", [])
    repo.set_suite_generation(generated, "done")
    repo.add_cases(generated, [case(n, excluded=n >= 5) for n in range(7)])
    return {"app": app, "plain": plain, "generated": generated}


def test_apps_show_names_only(api, ids):
    response = api.get("/apps")
    assert [a["name"] for a in response.json()] == ["second", "first"]
    assert all(set(a) == {"id", "name", "created_at"} for a in response.json())
    assert len(api.get("/apps?limit=1").json()) == 1
    everything = "".join(api.get(p).text for p in (
        "/apps", f"/apps/{ids['app']}/versions", f"/apps/{ids['app']}/suites",
        f"/suites/{ids['generated']}/cases"))
    for private in ("TEST_KEY", "auth", "x.test", "profile"):
        assert private not in everything


def test_versions(api, ids):
    versions = api.get(f"/apps/{ids['app']}/versions").json()
    assert [(v["label"], v["notes"]) for v in versions] == [("v2", "notes"), ("v1", None)]
    assert set(versions[0]) == {"id", "label", "notes", "created_at"}


def test_suites_with_case_counts(api, ids):
    suites = api.get(f"/apps/{ids['app']}/suites").json()
    assert [(s["id"], s["cases"], s["generation_status"]) for s in suites] == [
        (ids["generated"], {"included": 5, "excluded": 2}, "done"),
        (ids["plain"], {"included": 1, "excluded": 0}, None)]


def test_cases_filter_and_pages(api, ids):
    path = f"/suites/{ids['generated']}/cases"
    body = api.get(path).json()
    assert (body["total"], body["limit"], body["offset"], len(body["cases"])) == (7, 50, 0, 7)
    assert body["cases"][0] == {
        "id": body["cases"][0]["id"], "category": "grounded", "group": "fact:f0",
        "input": {"message": "q0"}, "expected": {"language": "en"},
        "excluded": False, "suspect_reason": None, "suspect_reply": None, "suspect_part": None,
        "question_wrong": False}
    held = api.get(path + "?excluded=true").json()
    assert held["total"] == 2 and all(c["suspect_reason"] for c in held["cases"])
    assert api.get(path + "?excluded=false").json()["total"] == 5
    page = api.get(path + "?limit=3&offset=6").json()
    assert page["total"] == 7 and [c["input"]["message"] for c in page["cases"]] == ["q6"]
    assert api.get(path + "?offset=50").json()["cases"] == []


def test_unknown_ids_and_bad_parameters(api, ids):
    assert api.get("/apps").status_code == 200
    assert [api.get(p).status_code for p in PATHS[1:]] == [404, 404, 404]
    path = f"/suites/{ids['generated']}/cases"
    for query in ("limit=0", "limit=501", "offset=-1", "excluded=maybe"):
        assert api.get(f"{path}?{query}").status_code == 422
    empty = FakeRepository.create_suite(platform_app.dependency_overrides[get_repository](),
                                        ids["app"], "empty", "base", [])
    assert api.get(f"/suites/{empty}/cases").json()["cases"] == []


class Echo:
    async def send(self, case_input):
        return AdapterResponse(text="hello", latency_ms=1)

    async def aclose(self):
        pass


def test_names_of_runs_comparisons_and_gates(api, repo, ids):
    versions = {v["label"]: v["id"] for v in repo.list_versions(ids["app"])}
    runs = {}
    for label in ("v1", "v2"):
        runs[label] = asyncio.run(run_suite(versions[label], ids["generated"], repo=repo,
                                            adapter_factory=lambda app: Echo()))
        evaluate_run(repo, runs[label], use_judge=False)
    seen = [api.get("/runs")]
    for label, run_id in runs.items():
        seen.append(api.get(f"/runs/{run_id}"))
        listed = next(r for r in seen[0].json() if r["id"] == run_id)
        for row in (listed, seen[-1].json()):
            assert (row["app_name"], row["version_label"], row["suite_name"]) == (
                "first", label, "generated")

    names = {"app_name": "first", "suite_name": "generated", "suite_id": ids["generated"],
             "baseline_label": "v1", "candidate_label": "v2"}
    for path in ("/comparisons", "/gate"):
        created = api.post(path, json={"baseline_run_id": runs["v1"],
                                       "candidate_run_id": runs["v2"]})
        assert created.status_code == 201
        listed, detail = api.get(path), api.get(f"{path}/{created.json()['id']}")
        seen += [created, listed, detail]
        for reply in (created.json(), listed.json()[0], detail.json()):
            assert names.items() <= reply.items()

    everything = "".join(r.text for r in seen)
    for private in ("TEST_KEY", "auth_env", "x.test", "profile-text"):
        assert private not in everything


def test_the_admin_key_is_required(api, monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", "admin-key-for-tests")
    assert [api.get(p).status_code for p in PATHS] == [401] * 4
