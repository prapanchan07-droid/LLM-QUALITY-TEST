"""Tests for archiving and restoring apps (migration 017)."""

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import UndefinedColumn

from app.api.auth import Caller, current_caller
from app.api.routes import ARCHIVE_MIGRATION, get_repository
from app.core.imports import import_records
from app.core.marks import NO_CONTINUE, NO_NEW_SUITE
from app.core.repository import PostgresRepository
from app.core.runner import continue_run, create_run
from app.generator.build import Options, create_suite_shell
from app.generator.seed import GeneratorError
from app.main import app
from app.packs.records import Record
from fake_repo import FakeRepository


def _client(repo: FakeRepository, caller: Caller | None = None) -> TestClient:
    app.dependency_overrides[get_repository] = lambda: repo
    if caller is not None:
        app.dependency_overrides[current_caller] = lambda: caller
    return TestClient(app)


def _setup_app(repo: FakeRepository, owner_id: str | None = None):
    app_id = repo.create_app("Old Bot", "http://127.0.0.1:8001/chat", "MOCK_APP_TEST_KEY", {}, owner_id=owner_id)
    version_id = repo.create_version(app_id, "v1", None)
    suite_id = repo.create_suite(
        app_id,
        "basic",
        "manual",
        [{"category": "grounded", "input": {"message": "Hi"}, "expected": {"non_empty": True}}],
    )
    return app_id, version_id, suite_id


def test_archive_hides_app_blocks_new_runs_keeps_old_data_and_restores():
    repo = FakeRepository()
    app_id, version_id, suite_id = _setup_app(repo)
    client = _client(repo)
    try:
        # Start a run before archiving.
        r0 = client.post("/runs", json={"app_version_id": version_id, "suite_id": suite_id})
        assert r0.status_code == 202
        run_id = r0.json()["id"]

        # Archive the app.
        arch = client.post(f"/apps/{app_id}/archive")
        assert arch.status_code == 200
        assert arch.json()["id"] == app_id
        assert arch.json()["archived_at"] is not None

        # Hidden by default, shown with include_archived=true.
        assert client.get("/apps").json() == []
        listed = client.get("/apps?include_archived=true").json()
        assert len(listed) == 1
        assert listed[0]["id"] == app_id
        assert listed[0]["archived_at"] is not None

        # Cannot start new runs while archived.
        r1 = client.post("/runs", json={"app_version_id": version_id, "suite_id": suite_id})
        assert r1.status_code == 422
        assert "archived" in r1.json()["detail"].lower()

        # Old runs stay readable.
        assert client.get(f"/runs/{run_id}").status_code == 200
        assert any(r["id"] == run_id for r in client.get("/runs").json())

        # Restore the app.
        rest = client.post(f"/apps/{app_id}/restore")
        assert rest.status_code == 200
        assert rest.json() == {"id": app_id, "archived_at": None}

        # Visible again and can start new runs.
        assert len(client.get("/apps").json()) == 1
        r2 = client.post("/runs", json={"app_version_id": version_id, "suite_id": suite_id})
        assert r2.status_code == 202
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("path, body", [
    ("generate-suite", {"seed_text": "## Facts\nQ: How long?\nA: 30 days.", "use_llm": False}),
    ("agent-suite", {}),
    ("conversation-suite", {}),
    ("imports", {"filename": "r.jsonl", "content_base64": "", "version_label": "v", "suite_name": "s"}),
])
def test_an_archived_app_takes_no_new_test_set(path, body):
    repo = FakeRepository()
    app_id, _, _ = _setup_app(repo)
    repo.set_app_archived(app_id, True)
    client = _client(repo)
    try:
        refused = client.post(f"/apps/{app_id}/{path}", json=body)
        assert (refused.status_code, refused.json()["detail"]) == (409, NO_NEW_SUITE)
        assert len(repo.list_suites(app_id)) == 1 and not repo.runs
    finally:
        app.dependency_overrides.clear()


def test_the_same_functions_refuse_from_the_command_line():
    repo = FakeRepository()
    app_id, _, _ = _setup_app(repo)
    repo.set_app_archived(app_id, True)
    record = Record(question="Hi", reply="Hello")

    with pytest.raises(GeneratorError, match="archived"):
        create_suite_shell(repo, app_id, "s", Options(seed_text="## Facts\nQ: How long?\nA: 30 days.", use_llm=False))
    with pytest.raises(GeneratorError, match="archived"):
        import_records(repo, repo.get_app(app_id), [record], "r.jsonl", "v", suite_name="s")
    assert len(repo.list_suites(app_id)) == 1 and not repo.runs


def test_a_run_of_an_archived_app_cannot_be_continued():
    repo = FakeRepository()
    app_id, version_id, suite_id = _setup_app(repo)
    run_id = create_run(repo, version_id, suite_id)
    repo.set_run_status(run_id, "running")
    repo.set_run_status(run_id, "failed", "interrupted")
    repo.set_app_archived(app_id, True)
    client = _client(repo)
    try:
        refused = client.post(f"/runs/{run_id}/continue")
        assert (refused.status_code, refused.json()["detail"]) == (409, NO_CONTINUE)
        assert repo.get_run(run_id)["status"] == "failed"

        repo.set_app_archived(app_id, False)
        assert continue_run(repo, repo.get_run(run_id)) == 1  # nothing is sent: it is only made pending
    finally:
        app.dependency_overrides.clear()


def test_archive_and_restore_respect_owner_checks():
    repo = FakeRepository()
    app_id, _, _ = _setup_app(repo, owner_id="11111111-1111-1111-1111-111111111111")
    other = Caller(user_id="22222222-2222-2222-2222-222222222222", operator=False)
    owner = Caller(user_id="11111111-1111-1111-1111-111111111111", operator=False)
    client = _client(repo, caller=other)
    try:
        assert client.post(f"/apps/{app_id}/archive").status_code == 404
        assert client.post(f"/apps/{app_id}/restore").status_code == 404

        app.dependency_overrides[current_caller] = lambda: owner
        assert client.post(f"/apps/{app_id}/archive").status_code == 200
        assert client.post(f"/apps/{app_id}/restore").status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_archive_and_restore_explain_missing_migration_017():
    class NoMigration017(FakeRepository):
        def set_app_archived(self, app_id, archived):
            return False

    repo = NoMigration017()
    app_id, _, _ = _setup_app(repo)
    client = _client(repo)
    try:
        r_arch = client.post(f"/apps/{app_id}/archive")
        assert r_arch.status_code == 503
        assert r_arch.json()["detail"] == ARCHIVE_MIGRATION

        r_rest = client.post(f"/apps/{app_id}/restore")
        assert r_rest.status_code == 503
        assert r_rest.json()["detail"] == ARCHIVE_MIGRATION
    finally:
        app.dependency_overrides.clear()


def test_postgres_list_apps_falls_back_when_column_missing(monkeypatch):
    repo = PostgresRepository()
    calls = []

    def fake_all(sql, params=()):
        calls.append(sql)
        if "archived_at" in sql:
            raise UndefinedColumn("column archived_at does not exist")
        return [{"id": "a1", "name": "Legacy Bot", "created_at": "2026-01-01T00:00:00Z"}]

    monkeypatch.setattr(repo, "_all", fake_all)
    rows = repo.list_apps(10)
    assert rows == [{"id": "a1", "name": "Legacy Bot", "created_at": "2026-01-01T00:00:00Z"}]
    assert len(calls) == 2
    assert "archived_at" not in calls[1]

    rows_inc = repo.list_apps(10, include_archived=True)
    assert rows_inc == [{"id": "a1", "name": "Legacy Bot", "created_at": "2026-01-01T00:00:00Z", "archived_at": None}]
