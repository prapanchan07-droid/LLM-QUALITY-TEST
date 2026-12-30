"""What an app of another user may reach (T36): public https addresses, and no key variable."""

import asyncio
import json
import socket
import ssl
import threading
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from app.adapters import public
from app.adapters.connection_check import try_out
from app.adapters.http_chat import HttpChatAdapter
from app.adapters.keys import app_key, restricted
from app.core.run_settings import snapshot
from app.core.runner import build_adapter
from app.judge.rules import classify_error
from fake_repo import FakeRepository
from test_access import ANNA, OWNER, as_admin, as_user, repo, sign_in, things  # noqa: F401

SECRET = "server-test-key-abcdefgh-123456"
NAMES = {"bot.example": ["93.184.216.34"], "inner.example": ["10.0.0.5"],
         "both.example": ["93.184.216.34", "127.0.0.1"], "v6.example": ["2606:4700::1111"]}


def answers(name, port, *args, **kwargs):
    addresses = NAMES.get(name)
    if addresses is None:
        try:
            socket.inet_pton(socket.AF_INET6 if ":" in name else socket.AF_INET, name)
        except OSError:
            raise socket.gaierror("no such name") from None
        addresses = [name]
    return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port))
            for a in addresses]


@pytest.fixture(autouse=True)
def dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", answers)
    monkeypatch.setenv("MOCK_APP_TEST_KEY", SECRET)


@pytest.mark.parametrize("address", [
    "127.0.0.1", "127.9.9.9", "0.0.0.0", "10.1.2.3", "172.16.0.1", "172.31.255.255", "192.168.1.1",
    "169.254.169.254", "100.64.0.1", "100.100.100.200", "168.63.129.16", "192.0.0.8", "198.18.0.1",
    "224.0.0.1", "240.0.0.1", "255.255.255.255", "::1", "::", "fe80::1", "fe80::1%12", "fd00::1", "fc00::1",
    "ff02::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "2001::1",
    "fec0::1", "3fff::1",
])
def test_not_public(address):
    assert not public.is_public(address)


@pytest.mark.parametrize("address", ["93.184.216.34", "8.8.8.8", "2606:4700::1111", "::ffff:8.8.8.8"])
def test_public(address):
    assert public.is_public(address)


@pytest.mark.parametrize("url", [
    "http://bot.example/chat", "ftp://bot.example", "https://", "https://inner.example/chat",
    "https://both.example/chat", "https://nowhere.example", "https://127.0.0.1:8000/apps",
    "https://[::1]/", "https://169.254.169.254/latest/meta-data", "https://user:pass@bot.example/",
    "https://bot.example@127.0.0.1/", "https://[::ffff:7f00:1]/",
])
def test_addresses_that_are_refused(url):
    with pytest.raises(public.NotPublic):
        public.check_public_url(url)


@pytest.mark.parametrize("url", ["https://bot.example/chat", "https://v6.example:8443/x", "https://8.8.8.8/"])
def test_addresses_that_are_allowed(url):
    public.check_public_url(url)


class Seen(httpx.AsyncBaseTransport):
    def __init__(self):
        self.requests = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        return httpx.Response(200, json={"reply": "hi"})


def adapter(url, seen):
    return HttpChatAdapter(url, None, transport=seen, public_only=True, sleep=no_wait)


async def no_wait(seconds):
    return None


def ask(url, key="k-123456789"):
    seen = Seen()
    one = adapter(url, seen)
    one.read_key = lambda: key
    return asyncio.run(one.send({"message": "hello", "language": "en"})), seen.requests


def test_the_request_goes_to_the_checked_address_under_the_same_name():
    response, sent = ask("https://bot.example:8443/chat?x=1")

    assert response.text == "hi"
    (request,) = sent
    assert str(request.url) == "https://93.184.216.34:8443/chat?x=1"
    assert request.headers["host"] == "bot.example:8443"
    assert request.extensions["sni_hostname"] == "bot.example"  # the certificate is checked for the name
    assert json.loads(request.read())["message"] == "hello"


def test_a_name_that_changes_its_answer_reaches_nothing_private(monkeypatch):
    public.check_public_url("https://bot.example/chat")  # fine when it was saved
    monkeypatch.setitem(NAMES, "bot.example", ["127.0.0.1"])

    response, sent = ask("https://bot.example/chat")

    assert not sent
    assert response.error == f"request failed: {public.REFUSED}"
    assert classify_error(response.error) == "infra_error"


def test_the_warm_up_is_checked_too():
    seen = Seen()
    one = HttpChatAdapter("https://bot.example/chat", None, transport=seen, public_only=True,
                          health_url="https://inner.example/health")
    asyncio.run(one._warm_up())
    assert not seen.requests


def test_no_proxy_from_the_environment(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    one = HttpChatAdapter("https://bot.example/chat", None, public_only=True)
    assert not one._client.trust_env and not one._client._mounts


def test_the_connection_test_says_that_nothing_was_sent():
    seen = Seen()
    one = adapter("https://inner.example/chat", seen)
    one.read_key = lambda: "k-123456789"

    found = asyncio.run(try_out(one, {"message": "hello"}))

    assert (found["ok"], found["problem"], found["answer"]) == (False, "wrong_address", None)
    assert public.REFUSED in found["message"] and not seen.requests


# A real TLS connection: the address is replaced, and the certificate is still checked for the name.

@pytest.fixture
def tls_server(tmp_path, monkeypatch):
    """A server on this computer, with a certificate for bot.example."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bot.example")])
    now = datetime.now(timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName("bot.example")]), critical=False)
                   .sign(key, hashes.SHA256()))
    pem = certificate.public_bytes(serialization.Encoding.PEM)
    (tmp_path / "c.pem").write_bytes(pem + key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            seen["host"] = self.headers["host"]
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"reply": "over tls"}')

        def log_message(self, *args):
            pass

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / "c.pem")
    context.sni_callback = lambda sock, server_name, ctx: seen.update(sni=server_name)

    class Server(HTTPServer):
        def handle_error(self, request, client_address):
            pass

    server = Server(("127.0.0.1", 0), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # For this test only, this computer counts as public.
    monkeypatch.setattr(public, "is_public", lambda address: True)
    monkeypatch.setitem(NAMES, "bot.example", ["127.0.0.1"])
    monkeypatch.setitem(NAMES, "other.example", ["127.0.0.1"])
    yield server.server_address[1], ssl.create_default_context(cadata=pem.decode()), seen
    server.shutdown()
    server.server_close()


def over_tls(url, trust):
    one = HttpChatAdapter(url, None, public_only=True, sleep=no_wait, max_retries=0,
                          transport=httpx.AsyncHTTPTransport(verify=trust, trust_env=False))
    one.read_key = lambda: "k-123456789"
    return asyncio.run(one.send({"message": "hello", "language": "en"}))


def test_tls_checks_the_certificate_for_the_name(tls_server):
    port, trust, seen = tls_server

    response = over_tls(f"https://bot.example:{port}/chat", trust)

    assert (response.text, response.error) == ("over tls", None)
    assert seen == {"sni": "bot.example", "host": f"bot.example:{port}"}


def test_tls_refuses_a_certificate_for_another_name(tls_server):
    port, trust, seen = tls_server

    response = over_tls(f"https://other.example:{port}/chat", trust)

    assert response.text == "" and response.error.startswith("connection error") and "host" not in seen


# Which apps are restricted.

def app_of(owner):
    return {"id": str(uuid.uuid4()), "endpoint_url": "https://bot.example/chat", "owner_id": owner,
            "auth_env_var": "MOCK_APP_TEST_KEY", "profile": {}}


def test_only_the_operators_apps_read_a_variable(sign_in):
    repo_ = FakeRepository()
    for owner in (None, OWNER):
        assert not restricted(app_of(owner)) and app_key(repo_, app_of(owner)) == SECRET
        assert not build_adapter(app_of(owner)).public_only
    theirs = app_of(ANNA)
    assert restricted(theirs) and app_key(repo_, theirs) is None
    one = build_adapter(theirs)
    assert one.public_only and one.auth_env_var is None and one.read_key() is None
    response = asyncio.run(one.send({"message": "hello"}))
    assert classify_error(response.error) == "config_error" and SECRET not in response.error
    assert SECRET not in json.dumps(snapshot(theirs, app_key(repo_, theirs)))


def test_without_an_operator_id_every_owned_app_is_restricted(monkeypatch):
    monkeypatch.setenv("QE_OPERATOR_ID", "")
    assert restricted(app_of(OWNER)) and not restricted(app_of(None))


# What can be saved.

APP = {"name": "new", "endpoint_url": "https://bot.example/chat"}


@pytest.mark.parametrize("change, status", [
    ({}, 201),
    ({"auth_env_var": "MOCK_APP_TEST_KEY"}, 403),
    ({"endpoint_url": "http://bot.example/chat"}, 422),
    ({"endpoint_url": "https://inner.example/chat"}, 422),
    ({"endpoint_url": "https://127.0.0.1:8000/apps"}, 422),
    ({"endpoint_url": "http://localhost:8001/chat"}, 422),
    ({"profile": {"http": {"health_url": "https://inner.example/health"}}}, 422),
    ({"profile": {"http": {"health_url": "https://bot.example/health"}}}, 201),
])
def test_what_another_user_can_create(sign_in, repo, change, status):
    response = as_user(ANNA).post("/apps", json={**APP, **change})

    assert response.status_code == status, response.text
    assert len(repo.apps) == (status == 201)
    assert SECRET not in response.text


def test_what_another_user_can_change(sign_in, repo):
    anna = as_user(ANNA)
    app_id = anna.post("/apps", json=APP).json()["id"]
    change = lambda body: anna.post(f"/apps/{app_id}/connection", json=body)

    assert change({"auth_env_var": "MOCK_APP_TEST_KEY"}).status_code == 403
    assert change({"auth_env_var": None}).status_code in (403, 422)
    assert change({"endpoint_url": "https://inner.example/chat"}).status_code == 422
    assert change({"health_url": "https://inner.example/health"}).status_code == 422
    assert repo.apps[app_id]["endpoint_url"] == APP["endpoint_url"]
    assert repo.apps[app_id]["auth_env_var"] is None
    done = change({"endpoint_url": "https://v6.example/chat", "timeout_s": 5})
    assert done.status_code == 200 and done.json()["key_is_set"] is False


def test_a_setting_cannot_be_used_to_guess_a_server_secret(sign_in, repo):
    anna = as_user(ANNA)
    body = {**APP, "profile": {"http": {"body": {"q": "{{question}}", "x": SECRET}}}}

    assert anna.post("/apps", json=body).status_code == 201  # no variable is compared with it


def test_the_operator_keeps_local_apps_and_variables(sign_in, repo):
    local = {"name": "demo", "endpoint_url": "http://127.0.0.1:8001/chat", "auth_env_var": "MOCK_APP_TEST_KEY"}
    made = as_admin().post("/apps", json=local)

    assert made.status_code == 201
    assert as_admin().post("/apps", json=APP).status_code == 422  # the variable is still needed
    assert as_admin().get(f"/apps/{made.json()['id']}/connection").json()["key_is_set"] is True


def test_another_users_app_sends_no_server_secret(sign_in, repo, monkeypatch):
    theirs = things(repo, ANNA, "anna-app")
    repo.apps[theirs["app_id"]]["endpoint_url"] = "https://bot.example/chat"
    sent = []
    monkeypatch.setattr(public.httpx.AsyncHTTPTransport, "handle_async_request",
                        lambda self, request: sent.append(request))

    found = as_user(ANNA).post(f"/apps/{theirs['app_id']}/connection/test").json()

    assert found["problem"] == "key_not_set" and not sent
