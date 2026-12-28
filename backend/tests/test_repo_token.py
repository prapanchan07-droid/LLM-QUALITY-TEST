"""The optional GitHub token of repository analysis: where it goes, and where it never does."""

import logging

import httpx
import pytest

from app.repo_analysis import RateLimited, RepoError, Unreachable
from app.repo_analysis.service import analyse_link
from test_repo_endpoint import LINK, client, github, make_app, post, repo, turns  # noqa: F401 (fixtures)
from test_repo_reading import API, CODELOAD, SHA, Github, reply

TOKEN = "github_pat_" + "FAKE0fake1" * 4  # made up


def sent(github):
    """(host, the Authorization header or None) of every request."""
    return [(r.url.host, r.headers.get("authorization")) for r in github.asked]


def test_token_goes_to_the_api_and_not_to_the_download_host():
    github = Github()
    github.fetch(token=TOKEN)
    hosts = {host for host, _ in sent(github)}
    assert hosts == {"api.github.com", "codeload.github.com"}
    for host, header in sent(github):
        assert header == (f"Bearer {TOKEN}" if host == "api.github.com" else None)


@pytest.mark.parametrize("token", [None, "", "   \n"])
def test_without_a_token_no_request_has_one(token):
    github = Github()
    assert github.fetch(token=token).commit.sha == SHA
    assert not any(header for _, header in sent(github))


def test_spaces_around_the_token_are_not_part_of_it():
    github = Github()
    github.fetch(token=f"  {TOKEN}\n")
    assert sent(github)[0][1] == f"Bearer {TOKEN}"


def test_a_renamed_repository_keeps_the_token_on_the_api():
    github = Github()
    new = "https://api.github.com/repositories/1"
    github.answers[API] = reply(301, {}, location=new)
    github.answers[new] = reply(200, {"default_branch": "main", "private": False})
    github.answers[f"{API}/tarball/{SHA}"] = reply(301, {}, location=f"{new}/tarball/{SHA}")
    github.answers[f"{new}/tarball/{SHA}"] = reply(302, b"", location=CODELOAD)
    github.fetch(token=TOKEN)
    assert str(github.asked[-1].url) == CODELOAD
    for host, header in sent(github):
        assert header == (f"Bearer {TOKEN}" if host == "api.github.com" else None)


@pytest.mark.parametrize("address", [
    "https://evil.example/x", "http://api.github.com/repos/octo/bot",
    "https://api.github.com.evil.example/x", "https://api.github.com@evil.example/x",
    "https://evil.example@api.github.com/x", "https://api.github.com:8443/x",
])
def test_a_redirect_elsewhere_is_not_followed_and_gets_no_token(address):
    for url in (API, f"{API}/tarball/{SHA}"):
        github = Github()
        github.answers[url] = reply(302, b"", location=address)
        with pytest.raises(RepoError):
            github.fetch(token=TOKEN)
        assert all(r.url.host == "api.github.com" and r.url.scheme == "https" for r in github.asked)


@pytest.mark.parametrize("about", [
    {"private": True}, {"private": True, "visibility": "private"}, {"private": False, "visibility": "internal"},
    {"private": False, "visibility": "private"}, {"default_branch": "main"}, {"private": None}, {"private": "false"},
])
def test_a_repository_that_is_not_said_to_be_public_is_refused_although_the_token_can_see_it(about):
    github = Github()
    github.answers[API] = reply(200, {"default_branch": "main", **about})
    with pytest.raises(RepoError, match="no public repository"):
        github.fetch(token=TOKEN)
    assert len(github.asked) == 1  # nothing of it is asked for


@pytest.mark.parametrize("token", ["two words", "line\nbreak", "tök", "a" * 300, "quo\"te"])
def test_a_value_that_is_no_token_is_not_sent_and_not_repeated(token):
    github = Github()
    with pytest.raises(Unreachable) as caught:
        github.fetch(token=token)
    assert token not in str(caught.value) and not github.asked


def test_a_token_that_github_refuses_is_said_without_showing_it():
    github = Github()
    github.answers[API] = reply(401, {"message": "Bad credentials"})
    with pytest.raises(Unreachable, match="QE_GITHUB_TOKEN") as caught:
        github.fetch(token=TOKEN)
    assert TOKEN not in str(caught.value)


def test_a_401_without_a_token_blames_no_token():
    github = Github()
    github.answers[API] = reply(401, {})
    with pytest.raises(RepoError, match="HTTP 401"):
        github.fetch()


def test_the_download_host_refusing_is_not_blamed_on_the_token():
    github = Github()
    github.answers[CODELOAD] = reply(401, b"")
    with pytest.raises(RepoError, match="HTTP 401"):
        github.fetch(token=TOKEN)


def test_the_used_up_limit_names_the_right_allowance():
    for token, words in ((None, "without a token"), (TOKEN, "for the server's token")):
        github = Github()
        github.answers[API] = reply(403, {}, x_ratelimit_remaining="0", x_ratelimit_reset="1900000000")
        with pytest.raises(RateLimited, match=words):
            github.fetch(token=token)


def test_the_result_does_not_hold_the_token():
    found = analyse_link(LINK, token=TOKEN, transport=httpx.MockTransport(Github()))
    assert TOKEN not in str(found)


def test_the_endpoint_uses_the_token_of_the_server_and_never_shows_or_logs_it(
        repo, client, github, monkeypatch, caplog, capsys):
    monkeypatch.setenv("QE_GITHUB_TOKEN", TOKEN)
    caplog.set_level(logging.DEBUG)
    app_id = make_app(repo)
    good = post(client, app_id)
    assert good.status_code == 200 and sent(github)[0][1] == f"Bearer {TOKEN}"
    github.answers[API] = reply(401, {})
    refused = post(client, app_id)
    assert refused.status_code == 502 and "QE_GITHUB_TOKEN" in refused.json()["detail"]
    assert good.json()["analyses_left_today"] == 9
    printed = capsys.readouterr()
    for text in (good.text, refused.text, str(good.headers), str(refused.headers), caplog.text,
                 printed.out, printed.err):
        assert TOKEN not in text


def test_the_endpoint_without_a_token_sends_none(repo, client, github):
    assert post(client, make_app(repo)).status_code == 200
    assert not any(header for _, header in sent(github))
