from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.main import app


def test_health(monkeypatch):
    # Never touch a real database from tests, even if .env has one.
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    with TestClient(app) as client:
        response = client.get("/health")
    get_settings.cache_clear()

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert db._pool is None
