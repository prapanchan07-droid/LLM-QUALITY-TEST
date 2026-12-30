"""Limits of a user who is not the operator, and a deleted user losing access (T75)."""

import base64
import logging

import pytest
from fastapi.testclient import TestClient

from app.api import access, routes
from app.core import user_limits
from app.core.allowance import limits
from app.core.imports import import_records
from app.core.repository import TooManySuites
from app.generator.build import Options, create_suite_shell
from app.main import app
from app.packs.records import read as read_records
from test_access import ANNA, BEN, OWNER, as_admin, as_user, operations, repo, sign_in, things, world  # noqa: F401

NEW_APP = {"name": "new", "endpoint_url": "https://app.test/chat"}
PACK = {"name": "Follow-ups", "cases": [{"history": [{"role": "user", "content": "Do you deliver?"},
                                                    {"role": "assistant", "content": "Yes. {{question}}"}],
                                        "message": "How long does it take?", "must_contain": ["3 days"]}]}


@pytest.fixture(autouse=True)
def public_url(monkeypatch):
    monkeypatch.setattr(routes, "check_public_url", lambda url: None)  # tests/test_outbound.py


def mine(repo, user):
    return [a for a in repo.apps.values() if a.get("owner_id") == user]


def suites_of(repo, user):
    return [s for s in repo.suites.values() if repo.apps[s["app_id"]].get("owner_id") == user]


# Apps.

def test_the_default_is_ten_apps(world, repo):
    anna = as_user(ANNA)
    codes = [anna.post("/apps", json=NEW_APP).status_code for _ in range(10)]

    assert codes == [201] * 9 + [429] and len(mine(repo, ANNA)) == 10


def test_the_limit_of_apps_is_each_users_own_and_archived_apps_count(world, repo, monkeypatch):
    monkeypatch.setenv("QE_USER_MAX_APPS", "2")
    anna = as_user(ANNA)
    assert anna.post("/apps", json=NEW_APP).status_code == 201
    assert anna.post(f"/apps/{world['anna']['app_id']}/archive").status_code == 200

    refused = anna.post("/apps", json=NEW_APP)

    assert refused.status_code == 429
    assert "you have 2 apps, and at most 2 are allowed" in refused.json()["detail"]
    assert as_user(BEN).post("/apps", json=NEW_APP).status_code == 201


def test_the_operator_has_no_limit_of_apps(world, repo, monkeypatch):
    monkeypatch.setenv("QE_USER_MAX_APPS", "0")
    body = {**NEW_APP, "auth_env_var": "MOCK_APP_TEST_KEY"}

    assert [as_admin().post("/apps", json=body).status_code for _ in range(3)] == [201] * 3
    assert as_user(OWNER).post("/apps", json=body).status_code == 201


def test_nothing_is_limited_while_sign_in_is_off(repo, monkeypatch):
    for name in ("QE_USER_MAX_APPS", "QE_USER_MAX_SUITES", "QE_USER_DAILY_MESSAGES"):
        monkeypatch.setenv(name, "0")
    repo.account_active = lambda user_id: pytest.fail("no account is checked without sign-in")
    client = TestClient(app)
    body = {**NEW_APP, "auth_env_var": "MOCK_APP_TEST_KEY"}

    made = client.post("/apps", json={**body, "daily_limit": 5000}).json()["id"]

    assert client.post(f"/apps/{made}/conversation-suite", json=PACK).status_code == 201
    assert limits(repo, repo.apps[made]) == {"daily_limit": 5000, "sent_today": 0, "left_today": 5000}


# Test sets.

RECORDING = b"question,reply\nWhen do you open?,At 9.\n"


def recording():
    return {"filename": "log.csv", "version_label": "recorded", "suite_name": "from a recording",
            "content_base64": base64.b64encode(RECORDING).decode()}


def requests_that_make_a_suite(own):
    base = f"/apps/{own['app_id']}"
    return {"conversation": (f"{base}/conversation-suite", PACK), "imports": (f"{base}/imports", recording()),
            "generate": (f"{base}/generate-suite", {})}


@pytest.mark.parametrize("kind", ["conversation", "imports", "generate"])
def test_no_new_test_set_over_the_limit(world, repo, monkeypatch, kind):
    async def nothing(*args, **rest):
        pass

    monkeypatch.setattr(routes, "fill_in_background", nothing)
    anna = as_user(ANNA)
    anna.post(f"/apps/{world['anna']['app_id']}/profile/facts/{world['anna']['fact_id']}",
              json={"confirmed": True})
    monkeypatch.setenv("QE_USER_MAX_SUITES", "1")  # she has one
    path, body = requests_that_make_a_suite(world["anna"])[kind]

    refused = anna.post(path, json=body)

    assert refused.status_code == 429, refused.text
    assert "you have 1 test sets, and at most 1 are allowed" in refused.json()["detail"]
    assert len(suites_of(repo, ANNA)) == 1

    monkeypatch.setenv("QE_USER_MAX_SUITES", "2")
    assert anna.post(path, json=body).status_code in (200, 201, 202)
    assert len(suites_of(repo, ANNA)) == 2


def test_test_sets_are_counted_over_all_apps_of_the_user(world, repo, monkeypatch):
    anna = as_user(ANNA)
    second = anna.post("/apps", json=NEW_APP).json()["id"]
    monkeypatch.setenv("QE_USER_MAX_SUITES", "1")

    assert anna.post(f"/apps/{second}/conversation-suite", json=PACK).status_code == 429
    assert as_user(BEN).post(f"/apps/{world['ben']['app_id']}/conversation-suite", json=PACK).status_code == 429


def test_the_command_line_and_the_library_keep_to_the_limit_too(world, repo, monkeypatch):
    monkeypatch.setenv("QE_USER_MAX_SUITES", "1")
    theirs = world["anna"]["app_id"]

    with pytest.raises(TooManySuites):
        create_suite_shell(repo, theirs, None, Options(use_llm=False, seed_text="We open at 9."))
    with pytest.raises(TooManySuites):
        import_records(repo, repo.get_app(theirs), read_records("log.csv", RECORDING), "log.csv", "recorded",
                       "from a recording")


def test_the_operator_has_no_limit_of_test_sets(world, repo, monkeypatch):
    monkeypatch.setenv("QE_USER_MAX_SUITES", "0")

    response = as_admin().post(f"/apps/{world['nobody']['app_id']}/conversation-suite", json=PACK)

    assert response.status_code == 201, response.text


# Messages a day.

def test_the_daily_messages_of_a_user_are_a_setting(world, repo, monkeypatch):
    own = repo.apps[world["anna"]["app_id"]]
    assert limits(repo, own)["left_today"] == 2000

    monkeypatch.setenv("QE_USER_DAILY_MESSAGES", "5")

    assert (limits(repo, own)["daily_limit"], limits(repo, own)["left_today"]) == (5, 5)
    refused = as_user(ANNA).post("/apps", json={**NEW_APP, "daily_limit": 6})
    assert (refused.status_code, refused.json()["detail"]) == (422, "daily_limit can be at most 5")
    assert as_user(ANNA).post("/apps", json={**NEW_APP, "daily_limit": 5}).status_code == 201


@pytest.mark.parametrize("value", ["ten", "-1", "2.5", " "])
def test_a_setting_that_is_no_number_gives_the_default(monkeypatch, caplog, value):
    monkeypatch.setenv("QE_USER_MAX_APPS", value)

    with caplog.at_level(logging.WARNING):
        assert user_limits.max_apps() == user_limits.MAX_APPS
    assert ("QE_USER_MAX_APPS" in caplog.text) == bool(value.strip())


# A deleted or blocked user.

@pytest.mark.parametrize("method, path", operations())
def test_a_deleted_user_is_refused_on_every_route(world, repo, method, path):
    if path in ("/health", "/me"):
        pytest.skip("they show nothing of anybody")
    repo.gone = {ANNA}

    response = as_user(ANNA).request(method, path.format(**world["anna"]), json={})

    assert (response.status_code, response.json()["detail"]) == (401, "this account was deleted or blocked")


def test_the_others_keep_their_access(world, repo):
    repo.gone = {ANNA}

    assert as_user(BEN).get("/apps").status_code == 200
    assert as_admin().get("/apps").status_code == 200
    assert as_user(OWNER).get("/apps").status_code == 200


def test_the_operator_is_not_asked_about(world, repo):
    repo.account_active = lambda user_id: pytest.fail("the operator is not checked")

    assert as_user(OWNER).get("/apps").status_code == 200
    assert as_admin().get("/apps").status_code == 200


def test_access_ends_within_half_a_minute(world, repo, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(access.time, "monotonic", lambda: now[0])
    anna = as_user(ANNA)
    assert anna.get("/apps").status_code == 200
    repo.gone = {ANNA}

    now[0] += access.ACCOUNT_SECONDS - 1
    assert anna.get("/apps").status_code == 200  # the last answer is still remembered
    now[0] += 1
    assert anna.get("/apps").status_code == 401
    assert access.ACCOUNT_SECONDS <= 30


def test_accounts_that_cannot_be_read_refuse_other_users(world, repo, caplog):
    repo.account_active = lambda user_id: None

    with caplog.at_level(logging.ERROR):
        response = as_user(ANNA).get("/apps")

    assert response.status_code == 503 and "tell the operator" in response.json()["detail"]
    assert "QE_ACCOUNT_CHECK" in caplog.text
    assert as_admin().get("/apps").status_code == 200


def test_the_check_can_be_turned_off(world, repo, monkeypatch):
    monkeypatch.setenv("QE_ACCOUNT_CHECK", "off")
    repo.account_active = lambda user_id: pytest.fail("the check is off")

    assert as_user(ANNA).get("/apps").status_code == 200
