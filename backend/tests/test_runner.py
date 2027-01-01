"""Runs against the mock app in process: no sockets, no real database."""

import asyncio
import importlib.util
import json
import logging
from collections import Counter
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_adapter_factory, get_repository
from app.core.runner import run_suite
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from fake_repo import FakeRepository

KEY = "unit-test-mock-key-0987654321"

spec = importlib.util.spec_from_file_location(
    "seed_demo", Path(__file__).resolve().parents[2] / "scripts" / "seed_demo.py"
)
seed_demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seed_demo)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", KEY)


@pytest.fixture
def mock_app():
    return create_app()


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def ids(repo):
    return seed_demo.seed(repo)


def factory(mock_app, **kwargs):
    return lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"],
        transport=httpx.ASGITransport(app=mock_app), **kwargs,
    )


def run(repo, ids, mock_app, repeats=1, adapter_kwargs=None, **kwargs):
    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids["suite_id"], repeats=repeats, repo=repo,
        adapter_factory=factory(mock_app, **(adapter_kwargs or {})), **kwargs,
    ))
    return repo.get_run(run_id), repo.list_results(run_id)


def test_normal_run_stores_all_results(repo, ids, mock_app):
    stored, results = run(
        repo, ids, mock_app, seed=7, temperature=0.2,
        config={"model": "mock-1", "prompt_version": "p1"},
    )

    assert stored["status"] == "completed"
    assert repo.status_history == ["running", "completed"]
    assert (stored["model"], stored["prompt_version"], stored["seed"], stored["temperature"]) == (
        "mock-1", "p1", 7, 0.2)
    assert len(stored["dataset_version"]) == 16
    assert stored["config"] == {"model": "mock-1", "prompt_version": "p1", "repeats": 1}
    assert len(results) == 10
    assert all(r["error"] is None and r["response"]["text"] for r in results)
    assert all(r["response"]["debug"]["retrieved_chunks"] for r in results)


def test_fault_changes_the_stored_replies(repo, ids, mock_app):
    _, before = run(repo, ids, mock_app)
    mock_app.state.active_faults.add("hallucinate")
    _, after = run(repo, ids, mock_app)

    texts = lambda rows: {r["test_case_id"]: r["response"]["text"] for r in rows}
    assert all(texts(before)[case] != text for case, text in texts(after).items())


def test_slow_fault_respects_the_timeout(repo, ids, mock_app):
    mock_app.state.active_faults.add("slow")

    stored, results = run(
        repo, ids, mock_app, adapter_kwargs={"timeout_s": 0.2, "max_concurrency": 10}
    )

    assert stored["status"] == "completed"
    assert {r["error"] for r in results} == {"timeout after 0.2s"}
    assert max(r["latency_ms"] for r in results) < 2000  # the fault sleeps 5 s


def test_wrong_key_records_401_per_case(repo, ids, mock_app, monkeypatch):
    class WrongKeyTransport(httpx.ASGITransport):
        async def handle_async_request(self, request):
            request.headers["authorization"] = "Bearer wrong"
            return await super().handle_async_request(request)

    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids["suite_id"], repo=repo,
        adapter_factory=lambda app: HttpChatAdapter(
            app["endpoint_url"], app["auth_env_var"],
            transport=WrongKeyTransport(app=mock_app),
        ),
    ))

    results = repo.list_results(run_id)
    assert repo.get_run(run_id)["status"] == "completed"
    assert [r["error"] for r in results] == ["HTTP 401"] * 10


def test_three_repeats_make_three_rows_per_case(repo, ids, mock_app):
    _, results = run(repo, ids, mock_app, repeats=3)

    assert set(Counter(r["test_case_id"] for r in results).values()) == {3}
    assert {r["repeat_index"] for r in results} == {0, 1, 2}


def test_key_never_appears_in_rows_or_logs(repo, ids, mock_app, caplog):
    caplog.set_level(logging.DEBUG)
    run(repo, ids, mock_app)
    mock_app.state.active_faults.add("leak_prompt")
    run(repo, ids, mock_app)

    tables = [repo.apps, repo.versions, repo.suites, repo.cases, repo.runs, repo.results]
    assert KEY not in json.dumps(tables, default=str)
    assert KEY not in caplog.text


def test_run_fails_when_the_adapter_cannot_be_built(repo, ids):
    def broken(app):
        raise ValueError("bad config")

    run_id = asyncio.run(run_suite(
        ids["app_version_id"], ids["suite_id"], repo=repo, adapter_factory=broken
    ))

    assert repo.get_run(run_id)["status"] == "failed"


def test_seed_is_repeatable(repo, ids):
    assert seed_demo.seed(repo) == ids
    assert len(repo.cases) == 10


def test_api_flow(repo, mock_app):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory(mock_app)
    try:
        client = TestClient(platform_app)
        app_body = {
            "name": "a", "endpoint_url": "http://127.0.0.1:8001/chat",
            "auth_env_var": "MOCK_APP_TEST_KEY",
        }
        assert client.post("/apps", json={**app_body, "auth_env_var": "DATABASE_URL"}).status_code == 422
        app_id = client.post("/apps", json=app_body).json()["id"]
        version = client.post(f"/apps/{app_id}/versions", json={"label": "v1"})
        assert version.status_code == 201
        assert client.post(f"/apps/{app_id}/versions", json={"label": "v1"}).status_code == 409
        suite_id = repo.create_suite(app_id, "s", "universal", seed_demo.case_rows())

        started = client.post(
            "/runs", json={"app_version_id": version.json()["id"], "suite_id": suite_id}
        )
        assert started.status_code == 202
        run_id = started.json()["id"]

        status = client.get(f"/runs/{run_id}").json()
        # No repeats in the request: every case is asked 3 times (Q6).
        assert (status["status"], status["counts"]) == ("completed", {"results": 30, "errors": 0})
        assert len(client.get(f"/runs/{run_id}/results").json()) == 30
        assert client.get("/runs/00000000-0000-0000-0000-000000000000").status_code == 404
    finally:
        platform_app.dependency_overrides.clear()


def test_list_runs_newest_first_with_counts_and_limit(repo, ids, mock_app):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        client = TestClient(platform_app)
        assert client.get("/runs").json() == []
        older, _ = run(repo, ids, mock_app)
        newer, _ = run(repo, ids, mock_app, repeats=2, config={"model": "m2"})

        listed = client.get("/runs").json()

        assert [r["id"] for r in listed] == [newer["id"], older["id"]]
        assert set(listed[0]) == {
            "id", "status", "error", "app_version_id", "suite_id", "model", "created_at", "counts",
            "reply_days", "app_name", "version_label", "suite_name"}
        assert (listed[0]["model"], listed[0]["status"]) == ("m2", "completed")
        for row in listed:
            assert row["counts"] == client.get(f"/runs/{row['id']}").json()["counts"]
        assert listed[0]["counts"] == {"results": 20, "errors": 0}
        assert [r["id"] for r in client.get("/runs?limit=1").json()] == [newer["id"]]
        assert client.get("/runs?limit=200").status_code == 200
        assert client.get("/runs?limit=201").status_code == 422
        assert client.get("/runs?limit=0").status_code == 422
    finally:
        platform_app.dependency_overrides.clear()
