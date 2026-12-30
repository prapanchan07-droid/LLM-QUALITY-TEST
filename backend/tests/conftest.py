import socket

import pytest

import fake_secrets
from app.api import access, auth

_connect, _getaddrinfo = socket.socket.connect, socket.getaddrinfo


@pytest.fixture(autouse=True)
def no_admin_key(monkeypatch):
    """No key and no sign-in, whatever .env says, and TestClient counts as this
    machine. test_auth.py puts the real check back."""
    for name in ("QE_ADMIN_KEY", "QE_SUPABASE_URL", "QE_SUPABASE_JWT_SECRET", "QE_OPERATOR_ID", "QE_MASTER_KEY",
                 "QE_GITHUB_TOKEN", "NVIDIA_API_KEY", "QE_USER_MAX_APPS", "QE_USER_MAX_SUITES",
                 "QE_USER_DAILY_MESSAGES", "QE_ACCOUNT_CHECK"):
        monkeypatch.setenv(name, "")
    access._accounts.clear()
    monkeypatch.setattr(auth, "from_this_computer", lambda host, headers: True)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Fail any test that tries to leave this machine."""

    def guarded(sock, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"network call attempted: {address[0]}")
        return _connect(sock, address)

    def no_dns(host, *args, **kwargs):
        if host in ("127.0.0.1", "::1"):  # an address already: nobody is asked
            return _getaddrinfo(host, *args, **kwargs)
        raise AssertionError(f"DNS lookup attempted: {host}")

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "getaddrinfo", no_dns)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """A failure report must not print the made-up secrets in full (T55)."""
    report = yield
    if report.failed and fake_secrets.shown(str(report.longrepr)):
        report.longrepr = fake_secrets.scrub(str(report.longrepr))
    report.sections = [(name, fake_secrets.scrub(content)) for name, content in report.sections]
    return report
