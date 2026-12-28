"""POST /apps/{id}/repo-analysis and its command line script (T56), on a made-up GitHub."""

import json
import logging
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import auth, repo_analysis as api
from app.api.routes import get_repository
from app.main import app
from app.repo_analysis import Limits, TooSlow, service
from fake_repo import FakeRepository
from fake_secrets import FAKE, shown
from test_access import ANNA, BEN, OWNER, as_admin, as_user, sign_in  # noqa: F401 (a fixture)
from test_repo_reading import API, Github, SHA, reply, tgz

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import analyse_repo  # noqa: E402

LINK = "https://github.com/octo/bot"
MARKER = "quokka-marmalade"  # a word that is only in the repository
BOT = f'''
SYSTEM_PROMPT = "You are the help desk. Answer only about the college. Say {MARKER} never."
KEY = "{FAKE["openai"]}"
MODEL = "gpt-4o-mini"
'''
FILES = {"bot.py": BOT.encode(), "docs/faq.md": f"## Forbidden\n- {MARKER.upper()}-77\n## Fees\nRs 10\n".encode(),
         f"data/{MARKER}.txt": b"x"}
FIELDS = {"repository", "files", "secrets", "libraries", "services", "prompts", "private_phrases", "private_unclear",
          "private_sections", "settings", "tools", "documents", "documents_not_listed", "routes", "concerns",
          "not_read", "not_done", "analyses_left_today", "suggestions"}


class Clock:
    now = 1_000_000.0

    def __call__(self):
        Clock.now += 1
        return Clock.now


@pytest.fixture
def github():
    return Github(archive=tgz(FILES))


@pytest.fixture
def turns():
    return api.Turns(clock=Clock())


@pytest.fixture
def repo(github, turns):
    fake = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: fake
    app.dependency_overrides[api.get_transport] = lambda: httpx.MockTransport(github)
    app.dependency_overrides[api.get_turns] = lambda: turns
    yield fake
    app.dependency_overrides.clear()


def make_app(repo, owner=None):
    return repo.create_app("bot", "http://app.test/chat", None, {}, owner_id=owner)


def post(client, app_id, url=LINK):
    return client.post(f"/apps/{app_id}/repo-analysis", json={"url": url})


@pytest.fixture
def client():
    return TestClient(app)


def test_an_analysis(repo, client):
    response = post(client, make_app(repo))
    assert response.status_code == 200
    found = response.json()
    assert set(found) == FIELDS
    assert found["repository"] == {"owner": "octo", "repo": "bot", "ref": "main", "commit": SHA, "folder": ""}
    assert found["files"] == {"in_folder": 3, "read": 3}
    assert [(s["kind"], s["file"], s["line"]) for s in found["secrets"]] == [("OpenAI API key", "bot.py", 3)]
    assert found["settings"][0] == {"setting": "model", "value": "gpt-4o-mini", "file": "bot.py", "line": 4}
    assert found["analyses_left_today"] == 9
    assert response.headers["cache-control"] == "no-store"
    leaked = shown(response.text)
    assert not leaked
    assert f"{MARKER}-77" not in response.text.lower()


def test_nothing_is_stored_and_nothing_of_the_repository_is_logged(repo, client, caplog):
    app_id = make_app(repo)
    def stored() -> dict:
        return {name: repr(value) for name, value in vars(repo).items() if isinstance(value, (dict, list, set))}

    before = stored()
    caplog.set_level(logging.DEBUG)
    assert post(client, app_id).status_code == 200
    assert before and stored() == before
    logged = caplog.text.lower()
    assert MARKER not in logged and "help desk" not in logged
    leaked = shown(caplog.text)
    assert not leaked


def test_an_unexpected_error_shows_and_logs_only_its_kind(repo, client, turns, caplog, monkeypatch):
    def fail(*args, **kwargs):
        raise KeyError(f"{MARKER} {FAKE['openai']}")

    monkeypatch.setattr(api, "analyse_link", fail)
    caplog.set_level(logging.DEBUG)
    response = post(client, make_app(repo))
    assert (response.status_code, response.json()) == (500, {"detail": api.FAILED})
    assert "failed: KeyError" in caplog.text and MARKER not in caplog.text
    leaked = shown(caplog.text + response.text)
    assert not leaked
    assert isinstance(turns.take(""), float)  # the turn was ended, so the next one starts


def test_only_the_operator(repo, sign_in):  # noqa: F811
    anna, ben, owner = make_app(repo, ANNA), make_app(repo, BEN), make_app(repo, OWNER)
    refused = post(as_user(ANNA), anna)
    assert (refused.status_code, refused.json()["detail"]) == (403, api.OPERATOR_ONLY)
    assert post(as_user(ANNA), ben).status_code == 404  # another user's app is as if it did not exist
    assert TestClient(app, client=("203.0.113.5", 5000)).post(f"/apps/{owner}/repo-analysis",
                                                              json={"url": LINK}).status_code == 401
    assert post(as_user(OWNER), owner).json()["analyses_left_today"] == 9
    assert post(as_admin(), owner).json()["analyses_left_today"] == 8


def test_from_another_computer_without_sign_in(repo, monkeypatch):
    monkeypatch.setattr(auth, "from_this_computer", lambda host, headers: False)
    assert post(TestClient(app, client=("203.0.113.5", 5000)), make_app(repo)).status_code == 401


@pytest.mark.parametrize("body", [{}, {"url": ""}, {"url": LINK, "more": 1}, {"url": 3}, {"url": "x" * 2001}])
def test_a_body_that_is_refused(repo, client, github, body):
    assert client.post(f"/apps/{make_app(repo)}/repo-analysis", json=body).status_code == 422
    assert github.asked == []


def test_a_wrong_link_or_app_costs_no_turn(repo, client, github, turns):
    app_id = make_app(repo)
    response = post(client, app_id, "https://gitlab.com/a/b")
    assert response.status_code == 422 and "github.com/owner/repo" in response.json()["detail"]
    assert post(client, "0" * 8 + "-0000-0000-0000-" + "0" * 12).status_code == 404
    assert github.asked == [] and post(client, app_id).json()["analyses_left_today"] == 9


@pytest.mark.parametrize("headers, expected", [
    ({"x_ratelimit_remaining": "0", "x_ratelimit_reset": "4000000000"}, "2096-10-02T07:06:40Z"),
    ({"retry_after": "120"}, None),
])
def test_githubs_limit_says_when_to_try_again(repo, client, github, turns, headers, expected):
    github.answers[API] = reply(403, {}, **headers)
    started = time.time()
    response = post(client, make_app(repo))
    body = response.json()
    assert response.status_code == 429 and "Try again after" in body["detail"]
    assert int(response.headers["retry-after"]) >= 100
    if expected:
        assert body["retry_at"] == expected and "07:06 UTC" in body["detail"]
    else:
        assert int(response.headers["retry-after"]) <= 121 + (time.time() - started)
    assert turns.done("", 0, True) == api.PER_DAY  # not counted


@pytest.mark.parametrize("answer, status, counted", [
    (reply(404, {}), 422, 1), (reply(500, {}), 502, 0), (reply(403, {}), 422, 1),
])
def test_how_github_failures_are_answered(repo, client, github, turns, answer, status, counted):
    github.answers[API] = answer
    assert post(client, make_app(repo)).status_code == status
    assert turns.done("", 0, True) == api.PER_DAY - counted


def test_github_that_cannot_be_reached(repo, client, turns):
    def down(request):
        raise httpx.ConnectError("no")

    app.dependency_overrides[api.get_transport] = lambda: httpx.MockTransport(down)
    assert post(client, make_app(repo)).status_code == 502
    assert turns.done("", 0, True) == api.PER_DAY


def test_too_slow(repo, client, monkeypatch):
    def slow(*args, **kwargs):
        raise TooSlow()

    monkeypatch.setattr(api, "analyse_link", slow)
    response = post(client, make_app(repo))
    assert response.status_code == 504 and "too long" in response.json()["detail"]


def test_the_time_limit_is_for_reading_and_checking_together(monkeypatch, github):
    given = {}

    def note(snapshot, seconds, keep=None):
        given["seconds"] = seconds
        return {}

    monkeypatch.setattr(service, "analyse", note)
    service.analyse_link(LINK, limits=Limits(seconds=30), transport=httpx.MockTransport(github))
    assert 0 < given["seconds"] <= 30  # what reading left of the 30


def test_one_at_a_time(repo, client, turns, github):
    app_id = make_app(repo)
    ticket = turns.take("")
    response = post(client, app_id)
    assert (response.status_code, response.json()) == (429, {"detail": api.BUSY})
    assert github.asked == []
    turns.done("", ticket, False)
    assert post(client, app_id).status_code == 200


def test_ten_a_day(repo, client, turns):
    app_id = make_app(repo)
    assert [post(client, app_id).status_code for _ in range(10)] == [200] * 10
    first = turns._used[""][0]
    response = post(client, app_id)
    assert response.status_code == 429 and "10 repository analyses in 24 hours" in response.json()["detail"]
    assert response.json()["retry_at"] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(first + api.DAY_S))
    Clock.now += api.DAY_S
    assert post(client, app_id).json()["analyses_left_today"] >= 0


def test_each_user_has_their_own_count():
    turns = api.Turns(per_day=1, clock=Clock())
    turns.done("a", turns.take("a"), True)
    assert not isinstance(turns.take("a"), float)
    assert isinstance(turns.take("b"), float)


# --- the command line ---

def answer(status, body):
    return httpx.MockTransport(lambda request: httpx.Response(status, json=body))


def run(capsys, transport, *extra):
    code = analyse_repo.main(["--api-url", "http://127.0.0.1:8000", "--app", "a1", LINK, *extra], transport)
    out = capsys.readouterr()
    return code, out.out, out.err


def result(repo, client) -> dict:
    return post(client, make_app(repo)).json()


def test_the_script_prints_the_result(repo, client, capsys, monkeypatch):
    found = result(repo, client)
    monkeypatch.setenv("QE_ADMIN_KEY", "k" * 20)
    found["tools"] = [{"name": "send\x1b[31m_mail\n", "file": "a.py", "line": 1, "changes": True, "asks_first": False}]
    seen = []
    transport = httpx.MockTransport(lambda request: seen.append(request) or httpx.Response(200, json=found))
    code, out, _ = run(capsys, transport)
    assert code == 0
    assert seen[0].url.path == "/apps/a1/repo-analysis" and json.loads(seen[0].content) == {"url": LINK}
    assert seen[0].headers["authorization"] == "Bearer " + "k" * 20
    assert "OpenAI API key  bot.py:3" in out and "send?[31m_mail?" in out and "\x1b" not in out
    assert "Analyses left today: 9" in out
    code, out, _ = run(capsys, answer(200, found), "--json")
    assert code == 0 and json.loads(out)["tools"] == found["tools"]


@pytest.mark.parametrize("status, body, message", [
    (401, {"detail": "no"}, "QE_ADMIN_KEY"), (429, {"detail": "used up"}, "HTTP 429: used up"),
    (500, [], "HTTP 500"),
])
def test_the_script_says_why_it_could_not_run(capsys, status, body, message):
    code, out, err = run(capsys, answer(status, body))
    assert code == 2 and message in err and not out


def test_the_script_without_an_api(capsys):
    def down(request):
        raise httpx.ConnectError("no")

    code, _, err = run(capsys, httpx.MockTransport(down))
    assert code == 2 and "cannot reach the API" in err
