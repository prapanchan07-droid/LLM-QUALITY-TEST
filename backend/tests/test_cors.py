import pytest
from fastapi.testclient import TestClient

from app.main import app, dashboard_origins

client = TestClient(app)


def preflight(origin, method="POST"):
    return client.options("/runs", headers={
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "content-type",
    })


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_dashboard_origins_are_allowed_without_credentials(origin):
    for response in (preflight(origin), preflight(origin, "GET"),
                     client.get("/health", headers={"Origin": origin})):
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert "access-control-allow-credentials" not in response.headers


@pytest.mark.parametrize("origin", [
    "http://localhost:3000", "https://localhost:5173", "http://evil.example", "null",
])
def test_other_origins_are_refused(origin):
    assert preflight(origin).status_code == 400
    response = client.get("/health", headers={"Origin": origin})
    assert "access-control-allow-origin" not in response.headers


def test_a_dashboard_started_on_another_port_is_allowed_on_this_machine_only(monkeypatch):
    """start_demo.ps1 -UiPort: before, that dashboard could not reach the API."""
    monkeypatch.setenv("QE_UI_PORT", "5710")

    assert dashboard_origins() == ["http://localhost:5173", "http://127.0.0.1:5173",
                                   "http://localhost:5710", "http://127.0.0.1:5710"]


@pytest.mark.parametrize("value", ["", "5173", "*", "5710 http://evil.example", "-1"])
def test_a_port_that_is_not_a_new_number_adds_nothing(monkeypatch, value):
    monkeypatch.setenv("QE_UI_PORT", value)

    assert dashboard_origins() == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_only_get_and_post_are_allowed():
    assert preflight("http://localhost:5173", "DELETE").status_code == 400


def test_no_path_ends_with_a_slash():
    """The dashboard calls the API under its own /api (T89). A redirect from a path
    with a slash to one without would lose that prefix."""
    paths = list(app.openapi()["paths"])
    assert len(paths) > 30 and not [p for p in paths if p != "/" and p.endswith("/")]
