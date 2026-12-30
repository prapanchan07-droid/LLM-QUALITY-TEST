"""Fixes from the security review of 2026-12-29. Every "secret" here is made up
and written in parts, so that no file holds one."""

import pytest
from fastapi.testclient import TestClient

from app.api import auth
from app.api.routes import get_repository
from app.generator.seed import GeneratorError, parse_seed
from app.main import app
from app.packs.records import read
from app.repo_analysis.masking import MASK, find_secrets, mask

from tests.fake_repo import FakeRepository

A, B = "fk9Qz7Lm2Xc4Vb8N", "p3Rt6Yw1Hs5Dj0Ka"

FOUND = {
    "a Bearer token in a command": ("README.md", "curl -H 'Authorization: Bearer " + A + B + "' https://api.test", A + B),
    "an account key": ("conn.yaml", 'conn: "AccountName=x;Account' + "Key=" + A + B + A + '=="', A + B + A + "=="),
    "a Slack webhook": ("a.py", 'HOOK = "https://hooks.slack' + '.com/services/T0FAKE000/B0FAKE000/' + A + B + '"', A + B),
    "a Discord webhook": ("a.py", 'W = "https://discord' + '.com/api/webhooks/123456789012345678/' + A + B + A + '"',
                          A + B + A),
    "a Telegram bot token": ("a.py", 'BOT = "1234567890' + ':AA' + A + B + '"', "AA" + A + B),
    "a key in a web address": ("a.py", 'U = "https://api.test/v1?x=1&api_key=' + A + B + '"', A + B),
}


@pytest.mark.parametrize("path, text, secret", FOUND.values(), ids=FOUND)
def test_the_secret_is_found_and_never_shown(path, text, secret):
    values = {s.value for s in find_secrets({path: text})}
    shown = mask(text, values)
    assert values and secret not in shown and MASK in shown
    assert secret not in mask(text, set())  # also where nothing was looked for first


@pytest.mark.parametrize("text", [
    "Send the header Authorization: Bearer <token>.",
    "curl -H 'Authorization: Bearer $API_KEY' https://api.test",
    "curl -H 'Authorization: Bearer YOUR_API_KEY_123' https://api.test",
    "Bearer authentication-is-required-for-every-request",
    "https://api.test/v1?key=authentication-method-name",
    "https://api.test/v1?page=12345678901234567890",
    "https://hooks.slack.com/services/your/webhook/here",
])
def test_words_that_are_not_secrets_stay(text):
    assert find_secrets({"README.md": text}) == [] and mask(text, set()) == text


# --- another website in the same browser


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "admin_key", lambda: None)
    monkeypatch.setattr(auth, "supabase_url", lambda: "")
    repo = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: repo
    yield TestClient(app, base_url="http://127.0.0.1:8010", client=("127.0.0.1", 5000))
    app.dependency_overrides.clear()


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost.evil.example"])
def test_a_page_of_another_site_cannot_use_the_local_server(client, origin):
    made = client.post("/runs/00000000-0000-0000-0000-000000000000/continue", headers={"Origin": origin})
    assert made.status_code == 401 and "another site" in made.json()["detail"]


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://localhost:5173"}, {"Origin": "http://127.0.0.1:4000"}])
def test_the_dashboard_and_scripts_still_work(client, headers):
    assert client.get("/apps", headers=headers).status_code == 200


# --- files made to break the reader


DEEP = "[" * 200_000 + "]" * 200_000


@pytest.mark.parametrize("name", ["a.json", "a.jsonl"])
def test_a_deeply_nested_import_is_refused_with_a_message(name):
    with pytest.raises(GeneratorError, match="could not be read"):
        read(name, DEEP.encode())


def test_a_deeply_nested_facts_file_is_refused_with_a_message():
    with pytest.raises(GeneratorError):
        parse_seed('{"facts": ' + DEEP + "}")
