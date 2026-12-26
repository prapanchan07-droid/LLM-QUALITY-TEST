"""The admin key (Q7), requests from this computer (T35) and CORS with them."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import check_auth_env_var
from app.api import auth
from app.api.routes import get_repository
from app.main import app
from fake_repo import FakeRepository

REAL_CHECK = auth.from_this_computer
KEY = "unit-test-admin-key-1234567890"
PATHS = ["/runs", "/comparisons", "/gate", "/docs", "/openapi.json", "/nowhere"]


@pytest.fixture(autouse=True)
def real_check(monkeypatch):
    monkeypatch.setattr(auth, "from_this_computer", REAL_CHECK)
    app.dependency_overrides[get_repository] = FakeRepository
    yield
    app.dependency_overrides.clear()


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


def client(host="127.0.0.1", url="http://127.0.0.1:8000"):
    return TestClient(app, client=(host, 5000), base_url=url)


@pytest.mark.parametrize("path", PATHS)
def test_key_required_everywhere_except_health(monkeypatch, path):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    local = client()

    assert local.get(path).status_code == 401
    assert local.get(path, headers=bearer("wrong")).status_code == 401
    assert local.get(path, headers={"Authorization": KEY}).status_code == 401
    assert local.get(path, headers=bearer(KEY)).status_code != 401
    assert local.get("/health").status_code == 200


def test_writes_need_the_key(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    assert client().post("/runs", json={}).status_code == 401


def test_without_a_key_only_loopback_is_served():
    remote = client("203.0.113.5")

    assert client().get("/runs").status_code == 200
    assert remote.get("/runs").status_code == 401
    assert remote.get("/runs", headers=bearer("")).status_code == 401
    assert remote.get("/health").status_code == 200


def test_without_sign_in_the_right_key_does_not_open_it_to_other_computers(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    for remote in (client("203.0.113.5"), client("192.168.1.20", "http://192.168.1.10:8000")):
        refused = remote.get("/runs", headers=bearer(KEY))
        assert refused.status_code == 401
        assert "sign-in is not set up" in refused.json()["detail"]
    assert client().get("/runs", headers=bearer(KEY)).status_code == 200


@pytest.mark.parametrize("url", ["http://localhost:8000", "http://127.0.0.1", "http://[::1]:8000"])
def test_the_names_of_this_computer(url):
    assert client(url=url).get("/runs").status_code == 200


@pytest.mark.parametrize("url", ["https://qe.example.com", "http://127.0.0.1.example.com:8000",
                                 "http://192.168.1.10:8000"])
def test_a_local_proxy_or_tunnel_that_names_another_host_is_refused(url):
    assert client(url=url).get("/runs").status_code == 401


@pytest.mark.parametrize("header", ["X-Forwarded-For", "Forwarded", "X-Real-IP", "X-Forwarded-Host",
                                    "CF-Connecting-IP"])
def test_a_local_proxy_that_says_it_forwards_is_refused(header):
    assert client().get("/runs", headers={header: "203.0.113.5"}).status_code == 401


def test_with_a_key_loopback_needs_it_too(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    assert client().get("/runs").status_code == 401


def test_startup_warns_once_without_a_key_and_never_logs_it(monkeypatch, caplog):
    with caplog.at_level(logging.DEBUG):
        with client() as local:
            local.get("/health")
        assert caplog.text.count("QE_ADMIN_KEY is empty") == 1
        caplog.clear()
        monkeypatch.setenv("QE_ADMIN_KEY", KEY)
        with client() as local:
            local.get("/runs")
            local.get("/runs", headers=bearer(KEY))
    assert "QE_ADMIN_KEY is empty" not in caplog.text
    assert KEY not in caplog.text


def test_cors_allows_the_header_and_a_401_is_readable(monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", KEY)
    local, origin = client(), "http://localhost:5173"

    preflight = local.options("/runs", headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert preflight.status_code == 200
    assert "Authorization" in preflight.headers["access-control-allow-headers"]
    refused = local.get("/runs", headers={"Origin": origin})
    assert refused.status_code == 401
    assert refused.headers["access-control-allow-origin"] == origin


def test_the_admin_key_cannot_be_sent_to_an_app_under_test():
    with pytest.raises(ValueError):
        check_auth_env_var("QE_ADMIN_KEY")
