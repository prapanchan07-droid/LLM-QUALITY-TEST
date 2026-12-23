import pytest
from fastapi.testclient import TestClient

from app.main import app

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


def test_only_get_and_post_are_allowed():
    assert preflight("http://localhost:5173", "DELETE").status_code == 400
