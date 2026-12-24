"""The admin key (Q7) and CORS with it."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import check_auth_env_var
from app.api import auth
from app.api.routes import get_repository
from app.main import app
from fake_repo import FakeRepository

REAL_LOOPBACK = auth.is_loopback
KEY = "unit-test-admin-key-1234567890"
PATHS = ["/runs", "/comparisons", "/gate", "/docs", "/openapi.json", "/nowhere"]


@pytest.fixture(autouse=True)
def real_check(monkeypatch):
    monkeypatch.setattr(auth, "is_loopback", REAL_LOOPBACK)
    app.dependency_overrides[get_repository] = FakeRepository
    yield
    app.dependency_overrides.clear()


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


@pytest.mark.parametrize("path", PATHS)
def test_key_required_everywhere_except_health(monkeypatch, path):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    client = TestClient(app)

    assert client.get(path).status_code == 401
    assert client.get(path, headers=bearer("wrong")).status_code == 401
    assert client.get(path, headers={"Authorization": KEY}).status_code == 401
    assert client.get(path, headers=bearer(KEY)).status_code != 401
    assert client.get("/health").status_code == 200


def test_writes_need_the_key(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    assert TestClient(app).post("/runs", json={}).status_code == 401


def test_without_a_key_only_loopback_is_served():
    local = TestClient(app, client=("127.0.0.1", 5000))
    remote = TestClient(app, client=("203.0.113.5", 5000))

    assert local.get("/runs").status_code == 200
    assert remote.get("/runs").status_code == 401
    assert remote.get("/runs", headers=bearer("")).status_code == 401
    assert remote.get("/health").status_code == 200


def test_with_a_key_loopback_needs_it_too(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    assert TestClient(app, client=("127.0.0.1", 5000)).get("/runs").status_code == 401


def test_startup_warns_once_without_a_key_and_never_logs_it(monkeypatch, caplog):
    with caplog.at_level(logging.DEBUG):
        with TestClient(app) as client:
            client.get("/health")
        assert caplog.text.count("QE_ADMIN_KEY is empty") == 1
        caplog.clear()
        monkeypatch.setenv("QE_ADMIN_KEY", KEY)
        with TestClient(app) as client:
            client.get("/runs")
            client.get("/runs", headers=bearer(KEY))
    assert "QE_ADMIN_KEY is empty" not in caplog.text
    assert KEY not in caplog.text


def test_cors_allows_the_header_and_a_401_is_readable(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    client, origin = TestClient(app), "http://localhost:5173"

    preflight = client.options("/runs", headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert preflight.status_code == 200
    assert "Authorization" in preflight.headers["access-control-allow-headers"]
    refused = client.get("/runs", headers={"Origin": origin})
    assert refused.status_code == 401
    assert refused.headers["access-control-allow-origin"] == origin


def test_the_admin_key_cannot_be_sent_to_an_app_under_test():
    with pytest.raises(ValueError):
        check_auth_env_var("QE_ADMIN_KEY")
