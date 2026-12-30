"""Keys entered on screen (T37): stored encrypted, sent to the app, never returned or logged."""

import base64
import json
import logging
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters import keys
from app.adapters.http_chat import HttpChatAdapter
from app.api import routes
from app.api.routes import get_adapter_factory
from app.main import app
from test_access import ANNA, OWNER, as_admin, as_user, operations, repo, sign_in, things  # noqa: F401

MASTER = base64.b64encode(bytes(range(32))).decode()
KEY = "sk-entered-on-screen-0123456789"
OLD = "server-variable-key-abcdefgh"
APP = {"name": "new", "endpoint_url": "https://bot.example/chat", "auth_env_var": "MOCK_APP_TEST_KEY"}


@pytest.fixture(autouse=True)
def master(monkeypatch):
    monkeypatch.setenv("QE_MASTER_KEY", MASTER)
    monkeypatch.setenv("MOCK_APP_TEST_KEY", OLD)


@pytest.fixture
def sent(repo):
    """What the app receives. It repeats the key in its reply, as a bad app might."""
    received = []

    def answer(request):
        received.append(request.headers.get("authorization"))
        return httpx.Response(200, json={"reply": f"you sent {request.headers.get('authorization')}"})

    app.dependency_overrides[get_adapter_factory] = lambda: lambda a: HttpChatAdapter(
        a["endpoint_url"], a["auth_env_var"], transport=httpx.MockTransport(answer))
    return received


@pytest.fixture
def client(repo):
    return TestClient(app)


def make(client):
    return client.post("/apps", json=APP).json()["id"]


def save(client, app_id, key=KEY):
    return client.post(f"/apps/{app_id}/key", json={"key": key})


def test_the_key_is_stored_encrypted_and_not_returned(client, repo):
    app_id = make(client)
    response = save(client, app_id)

    assert response.status_code == 200
    assert response.json()["key_is_set"] is True and response.json()["key_saved_at"]
    assert KEY not in response.text
    stored = repo.app_keys[app_id]
    assert KEY.encode() not in stored["ciphertext"] + stored["nonce"]
    assert keys.stored_key(repo, repo.get_app(app_id)) == KEY


def test_the_stored_key_is_sent_and_comes_before_the_variable(client, sent):
    app_id = make(client)
    client.post(f"/apps/{app_id}/connection/test")
    save(client, app_id)
    found = client.post(f"/apps/{app_id}/connection/test")

    assert sent == [f"Bearer {OLD}", f"Bearer {KEY}"]
    assert found.json()["ok"] and KEY not in found.text


def test_a_run_uses_it_and_stores_no_trace_of_it(client, repo, sent):
    app_id = make(client)
    save(client, app_id)
    version = client.post(f"/apps/{app_id}/versions", json={"label": "v1"}).json()["id"]
    suite = repo.create_suite(app_id, "s", "base", [
        {"category": "c", "input": {"message": "hello", "language": "en"}, "expected": {"non_empty": True}}])

    run = client.post("/runs", json={"app_version_id": version, "suite_id": suite, "repeats": 1}).json()["id"]

    assert sent == [f"Bearer {KEY}"]
    assert client.get(f"/runs/{run}/results").json()[0]["response"]["text"] == "you sent Bearer [REDACTED]"
    assert KEY not in json.dumps([repo.runs, repo.results], default=str)


def test_no_route_returns_a_key(client, repo, sent):
    ids = things(repo, None, "a")
    repo.apps[ids["app_id"]]["endpoint_url"] = APP["endpoint_url"]
    assert save(client, ids["app_id"]).status_code == 200
    seen = []
    for method, path in operations():
        if method == "GET":
            query = f"?app_id={ids['app_id']}" if path == "/estimate" else ""
            seen.append(client.get(path.format(**ids) + query).text)
    seen.append(client.post(f"/apps/{ids['app_id']}/connection", json={"timeout_s": 5}).text)

    assert len(seen) > 20 and not any(KEY in text or MASTER in text for text in seen)


@pytest.mark.parametrize("body", [
    {"key": "short"}, {"key": KEY + "\n\x07x"}, {"key": KEY * 30}, {"api_key": KEY}, {"key": [KEY]},
    {"key": {"value": KEY}}, [KEY], KEY,
])
def test_a_refused_request_does_not_repeat_the_key(client, body):
    response = client.post(f"/apps/{make(client)}/key", json=body)

    assert response.status_code == 422
    assert "sk-entered" not in response.text and "short" not in response.text


def test_a_broken_body_does_not_repeat_the_key(client):
    response = client.post(f"/apps/{make(client)}/key", content=f'{{"key": "{KEY}" oops',
                           headers={"Content-Type": "application/json"})

    assert response.status_code == 422 and KEY not in response.text


def test_the_key_is_not_logged(client, sent, caplog):
    with caplog.at_level(logging.DEBUG):
        app_id = make(client)
        save(client, app_id)
        client.post(f"/apps/{app_id}/connection/test")
        save(client, app_id, "short")
        client.post(f"/apps/{app_id}/key/delete")

    assert KEY not in caplog.text and MASTER not in caplog.text


def test_settings_that_hold_the_key_are_refused(client):
    app_id = make(client)
    client.post(f"/apps/{app_id}/connection", json={"body": {"q": "{{question}}", "k": KEY}})
    assert save(client, app_id).status_code == 422

    client.post(f"/apps/{app_id}/connection", json={"body": None})
    assert save(client, app_id).status_code == 200
    assert client.post(f"/apps/{app_id}/connection",
                       json={"body": {"q": "{{question}}", "k": KEY}}).status_code == 422


def test_replacing_and_deleting(client, sent):
    app_id = make(client)
    save(client, app_id)
    save(client, app_id, "  another-key-987654321  ")
    client.post(f"/apps/{app_id}/connection/test")
    assert client.post(f"/apps/{app_id}/key/delete").json()["key_saved_at"] is None
    client.post(f"/apps/{app_id}/connection/test")

    assert sent == ["Bearer another-key-987654321", f"Bearer {OLD}"]


def test_a_copied_or_changed_key_cannot_be_read(client, repo, caplog):
    first, second = make(client), make(client)
    save(client, first)
    repo.app_keys[second] = dict(repo.app_keys[first])
    assert keys.stored_key(repo, repo.get_app(second)) is None
    changed = bytearray(repo.app_keys[first]["ciphertext"])
    changed[0] ^= 1
    repo.app_keys[first]["ciphertext"] = bytes(changed)
    assert keys.stored_key(repo, repo.get_app(first)) is None
    assert "cannot be read" in caplog.text and KEY not in caplog.text


def test_another_master_key_cannot_read_it(client, repo, monkeypatch):
    app_id = make(client)
    save(client, app_id)
    monkeypatch.setenv("QE_MASTER_KEY", base64.b64encode(os.urandom(32)).decode())
    assert keys.stored_key(repo, repo.get_app(app_id)) is None


@pytest.mark.parametrize("value", ["", "not base64 !", base64.b64encode(b"too short").decode()])
def test_without_a_master_key_nothing_is_stored_or_asked(client, repo, monkeypatch, value):
    app_id = make(client)
    monkeypatch.setenv("QE_MASTER_KEY", value)
    monkeypatch.setattr(repo, "get_app_key", lambda app_id: pytest.fail("the table may not exist yet"))

    response = save(client, app_id)

    assert response.status_code == 409 and response.json()["detail"] == keys.NO_MASTER_KEY
    assert not repo.app_keys
    assert client.get(f"/apps/{app_id}/connection").json()["key_is_set"] is True  # the variable
    assert client.post("/apps", json={**APP, "auth_env_var": None}).status_code == 422


def test_another_user_connects_an_app_with_a_stored_key(sign_in, repo, monkeypatch):
    monkeypatch.setattr(routes, "check_public_url", lambda url: None)
    received = []

    async def answer(self, request):
        received.append((request.url.host, request.headers["authorization"]))
        return httpx.Response(200, json={"reply": "hi"})

    anna = as_user(ANNA)
    app_id = anna.post("/apps", json={**APP, "auth_env_var": None}).json()["id"]
    assert anna.get(f"/apps/{app_id}/connection").json()["key_is_set"] is False
    assert save(anna, app_id).status_code == 200

    public_adapter = lambda a: HttpChatAdapter(a["endpoint_url"], None, public_only=True,
                                               transport=type("T", (httpx.AsyncBaseTransport,), {
                                                   "handle_async_request": answer})())
    app.dependency_overrides[get_adapter_factory] = lambda: public_adapter
    monkeypatch.setattr("socket.getaddrinfo",
                        lambda name, port, *a, **k: [(2, 1, 6, "", ("93.184.216.34", port))])

    assert anna.post(f"/apps/{app_id}/connection/test").json()["ok"]
    assert received == [("93.184.216.34", f"Bearer {KEY}")]
    assert as_admin().post(f"/apps/{app_id}/key", json={"key": KEY}).status_code == 404  # not the operator's
