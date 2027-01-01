"""Sign-in (T35): who a token stands for, and that each user reaches only their own."""

import base64
import json
import re
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.api import access, auth, routes
from app.api.routes import get_repository
from app.core.runner import create_run
from app.main import app
from fake_repo import FakeRepository

URL = "https://project.supabase.example"
SECRET = "unit-test-jwt-secret-0123456789-abcdefghij"
ADMIN = "unit-test-admin-key-1234567890"
OWNER, ANNA, BEN = (str(uuid.uuid4()) for _ in range(3))  # the operator and two users


def token(user, secret=SECRET, algorithm="HS256", headers=None, **claims):
    payload = {"sub": user, "role": "authenticated", "aud": "authenticated", "iss": f"{URL}/auth/v1",
               "exp": int(time.time()) + 600, **claims}
    return jwt.encode({k: v for k, v in payload.items() if v is not None}, secret,
                      algorithm=algorithm, headers=headers)


def bearer(value):
    return {"Authorization": f"Bearer {value}"}


@pytest.fixture
def sign_in(monkeypatch, repo):
    monkeypatch.setenv("QE_SUPABASE_URL", URL + "/")
    monkeypatch.setenv("QE_SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("QE_OPERATOR_ID", OWNER)
    monkeypatch.setenv("QE_ADMIN_KEY", ADMIN)


@pytest.fixture
def repo():
    fake = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


def things(repo, owner, name):
    """One of everything, with the ids under the names that requests use."""
    app_id = repo.create_app(name, "http://app.test/chat", "MOCK_APP_TEST_KEY", {}, owner_id=owner)
    version = repo.create_version(app_id, "v1", None)
    case_of = lambda message, **more: {"category": "c", "input": {"message": message, "language": "en"},
                                       "expected": {"non_empty": True}, **more}
    suite = repo.create_suite(app_id, f"{name} suite", "base", [
        case_of("held back", excluded=True, suspect_reason="it failed"), case_of("hello"),
        case_of("held out", excluded=True) | {"expected": {"non_empty": True, "held_out": True}}])
    run = create_run(repo, version, suite, 1, None, None, {})
    repo.set_run_status(run, "completed")
    check = create_run(repo, version, suite, 1, None, None, {}, {"baseline": None, "policy": {}})
    repo.set_run_status(check, "completed")
    report = repo._add(repo.reports, {
        "created_at": "2026-01-01T00:00:00+00:00", "baseline_run_id": run, "candidate_run_id": run,
        "verdict": "no_change", "app_name": name, "suite_name": "s", "suite_id": suite,
        "baseline_label": "v1", "candidate_label": "v1"})
    gate = repo.create_gate({"comparison_id": report, "baseline_run_id": run, "candidate_run_id": run},
                            "pass", [], owner_id=owner)
    repo.replace_facts(app_id, [], [{
        "id": (fact := str(uuid.uuid4())), "question": "When do you open?", "answer": "At 9.",
        "required": ["9"], "language": "en", "source_kind": "owner", "source_name": None, "sentence": None,
        "confirmed": False, "edited": False, "same_twice": None, "second_question": None,
        "second_answer": None, "conflicts_with": []}])
    case = next(c["id"] for c in repo.page_cases(suite, True, 1, 0)[1])
    return {"app_id": app_id, "app_version_id": version, "suite_id": suite, "run_id": run,
            "comparison_id": report, "gate_id": gate["id"], "fact_id": fact, "case_id": case, "check_id": check,
            "job_id": "0" * 32}  # of an AI draft of a repository, which only the operator has


@pytest.fixture
def world(sign_in, repo):
    return {"anna": things(repo, ANNA, "anna-app"), "ben": things(repo, BEN, "ben-app"),
            "nobody": things(repo, None, "old-app")}


def as_user(user):
    return TestClient(app, client=("203.0.113.5", 5000), headers=bearer(token(user)))


def as_admin():
    return TestClient(app, client=("203.0.113.5", 5000), headers=bearer(ADMIN))


def operations():
    return sorted((method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item)


# The routes that take no id in their path. A new one has to be added here, and tested below.
WITHOUT_AN_ID = {
    ("GET", "/health"), ("GET", "/me"), ("GET", "/estimate"), ("GET", "/apps"), ("POST", "/apps"),
    ("GET", "/runs"), ("POST", "/runs"), ("GET", "/comparisons"), ("POST", "/comparisons"),
    ("GET", "/gate"), ("POST", "/gate"),
}


def test_every_route_is_one_of_the_two_kinds():
    for method, path in operations():
        names = re.findall(r"{(\w+)}", path)
        assert set(names) <= set(access.ID_KINDS) | set(access.WITHIN_A_PARENT), path
        assert names or (method, path) in WITHOUT_AN_ID, f"{method} {path}: say how it is limited"


@pytest.mark.parametrize("method, path", [o for o in operations() if "{" in o[1]])
@pytest.mark.parametrize("other", ["ben", "nobody"])
def test_another_users_thing_is_not_found_on_any_route(world, repo, method, path, other):
    before = json.dumps([repo.apps, repo.suites, repo.runs, repo.facts, repo.cases], default=str, sort_keys=True)
    response = as_user(ANNA).request(method, path.format(**world[other]))

    assert response.status_code == 404, response.text
    assert response.json()["detail"] in access.NOT_FOUND.values()
    assert before == json.dumps([repo.apps, repo.suites, repo.runs, repo.facts, repo.cases],
                                default=str, sort_keys=True)


# For the operator only, also on an own app. Tested in test_repo_ai.py.
OPERATOR_GETS = {("GET", "/apps/{app_id}/repo-analysis/ai/{job_id}")}


@pytest.mark.parametrize("method, path", [o for o in operations()
                                          if "{" in o[1] and o[0] == "GET" and o not in OPERATOR_GETS])
def test_the_owner_is_not_refused(world, method, path):
    response = as_user(ANNA).request(method, path.format(**world["anna"]))

    assert response.status_code not in (401, 403, 404), response.text


def test_the_owner_can_change_their_own(world):
    anna, own = as_user(ANNA), world["anna"]
    app_path = f"/apps/{own['app_id']}"
    assert anna.post(f"{app_path}/versions", json={"label": "v2"}).status_code == 201
    assert anna.post(f"{app_path}/connection", json={"daily_limit": 5}).status_code == 200
    assert anna.post(f"/suites/{own['suite_id']}/cases/{own['case_id']}/question",
                     json={"question_wrong": True}).status_code == 200
    assert anna.post(f"{app_path}/profile/facts/{own['fact_id']}", json={"confirmed": True}).status_code == 200
    assert anna.post(f"{app_path}/profile/facts/{own['fact_id']}/delete").status_code == 200


def test_another_users_case_or_fact_under_your_own_parent(world, repo):
    anna, own, ben = as_user(ANNA), world["anna"], world["ben"]
    assert anna.post(f"/suites/{own['suite_id']}/cases/{ben['case_id']}/question",
                     json={"question_wrong": True}).status_code == 404
    app_path = f"/apps/{own['app_id']}/profile"
    assert anna.post(f"{app_path}/facts/{ben['fact_id']}", json={"confirmed": True}).status_code == 404
    assert anna.post(f"{app_path}/facts/{ben['fact_id']}/delete").status_code == 404
    assert anna.post(f"{app_path}/confirm", json={"facts": [ben["fact_id"]]}).status_code == 404
    assert ben["fact_id"] in repo.facts and not repo.facts[ben["fact_id"]]["confirmed"]


@pytest.mark.parametrize("body_of", [
    lambda a, b: ("/runs", {"app_version_id": b["app_version_id"], "suite_id": b["suite_id"]}),
    lambda a, b: ("/runs", {"app_version_id": a["app_version_id"], "suite_id": b["suite_id"]}),
    lambda a, b: ("/runs", {"app_version_id": b["app_version_id"], "suite_id": a["suite_id"]}),
    lambda a, b: ("/comparisons", {"baseline_run_id": a["run_id"], "candidate_run_id": b["run_id"]}),
    lambda a, b: ("/comparisons", {"baseline_run_id": b["run_id"], "candidate_run_id": a["run_id"]}),
    lambda a, b: ("/gate", {"baseline_run_id": b["run_id"], "candidate_run_id": b["run_id"]}),
])
def test_another_users_ids_in_a_body_are_not_found(world, repo, body_of):
    path, body = body_of(world["anna"], world["ben"])
    counts = len(repo.runs), len(repo.reports), len(repo.gates)

    response = as_user(ANNA).post(path, json=body)

    assert response.status_code == 404, response.text
    assert counts == (len(repo.runs), len(repo.reports), len(repo.gates))


@pytest.mark.parametrize("content_type", ["application/json", "text/plain", None])
def test_the_body_is_checked_whatever_it_is_called(world, content_type):
    ben = world["ben"]
    body = json.dumps({"app_version_id": ben["app_version_id"], "suite_id": ben["suite_id"]})
    response = as_user(ANNA).post("/runs", content=body,
                                  headers={"Content-Type": content_type} if content_type else {})

    assert response.status_code == 404


@pytest.mark.parametrize("value", [1, ["x"], "not-an-id", ""])
def test_an_id_that_is_not_one_is_refused(world, value):
    body = {"app_version_id": world["anna"]["app_version_id"], "suite_id": value}

    assert as_user(ANNA).post("/runs", json=body).status_code == 404


def test_a_required_id_sent_as_null_is_an_invalid_request(world, repo):
    body = {"app_version_id": world["anna"]["app_version_id"], "suite_id": None}
    runs = len(repo.runs)

    assert as_user(ANNA).post("/runs", json=body).status_code == 422
    assert len(repo.runs) == runs


def test_an_optional_id_sent_as_null_names_nothing(world):
    """As without sign-in, where null and left out are the same."""
    anna, own = as_user(ANNA), world["anna"]
    check = {"app_version_id": own["app_version_id"], "baseline_check_id": None}
    recording = {"filename": "log.csv", "version_label": "r1", "suite_name": "recorded", "suite_id": None,
                 "content_base64": base64.b64encode(b"question,reply\nWhen do you open?,At 9.\n").decode()}

    assert anna.post(f"/suites/{own['suite_id']}/final-check", json=check).status_code in (200, 202)
    made = anna.post(f"/apps/{own['app_id']}/imports", json=recording)
    assert made.status_code == 201, made.text


@pytest.mark.parametrize("form", ["{%s}", "urn:uuid:%s"])
def test_an_id_written_another_way_is_still_checked(world, form):
    body = {"app_version_id": world["ben"]["app_version_id"], "suite_id": form % world["ben"]["suite_id"]}

    assert as_user(ANNA).post("/runs", json=body).status_code == 404


def test_the_estimate_checks_every_id_it_is_given(world):
    anna, own, ben = as_user(ANNA), world["anna"], world["ben"]
    assert anna.get(f"/estimate?app_id={own['app_id']}").status_code == 200
    assert anna.get(f"/estimate?app_id={ben['app_id']}").status_code == 404
    assert anna.get(f"/estimate?suite_id={ben['suite_id']}").status_code == 404
    assert anna.get(f"/estimate?app_id={ben['app_id']}&app_id={own['app_id']}").status_code == 404
    assert anna.get(f"/estimate?app_id={own['app_id']}&app_id={ben['app_id']}").status_code == 404


@pytest.mark.parametrize("path, key", [("/apps", "app_id"), ("/runs", "run_id"),
                                       ("/comparisons", "comparison_id"), ("/gate", "gate_id")])
def test_a_list_shows_your_own_only(world, path, key):
    shown = lambda client: {row["id"] for row in client.get(path).json()}

    assert shown(as_user(ANNA)) == {world["anna"][key]}
    assert shown(as_user(BEN)) == {world["ben"][key]}
    assert shown(as_admin()) == {world["nobody"][key]}
    assert shown(as_user(OWNER)) == {world["nobody"][key]}


def test_what_has_no_owner_is_the_operators_and_nothing_else_is(world):
    for client in (as_admin(), as_user(OWNER)):
        assert client.get(f"/runs/{world['nobody']['run_id']}").status_code == 200
        assert client.get(f"/runs/{world['anna']['run_id']}").status_code == 404
    assert as_user(ANNA).get(f"/runs/{world['nobody']['run_id']}").status_code == 404


def test_a_new_app_belongs_to_its_maker(world, repo, monkeypatch):
    monkeypatch.setattr(routes, "check_public_url", lambda url: None)  # tests/test_outbound.py
    body = {"name": "new", "endpoint_url": "https://app.test/chat"}
    made = as_user(BEN).post("/apps", json=body).json()["id"]

    assert repo.apps[made]["owner_id"] == BEN
    assert as_user(ANNA).get(f"/apps/{made}/versions").status_code == 404
    mine = as_admin().post("/apps", json={**body, "auth_env_var": "MOCK_APP_TEST_KEY"}).json()["id"]
    assert repo.apps[mine]["owner_id"] == OWNER


def test_without_sign_in_nothing_has_an_owner_and_nothing_is_checked(repo):
    client = TestClient(app)
    body = {"name": "new", "endpoint_url": "http://app.test/chat", "auth_env_var": "MOCK_APP_TEST_KEY"}
    made = client.post("/apps", json=body).json()["id"]
    theirs = things(repo, BEN, "ben-app")

    assert repo.apps[made]["owner_id"] is None
    assert client.get(f"/runs/{theirs['run_id']}").status_code == 200
    assert len(client.get("/apps").json()) == 2
    assert client.get("/me").json() == {"user_id": None, "operator": True, "sign_in": False}


def test_me(world):
    assert as_user(ANNA).get("/me").json() == {"user_id": ANNA, "operator": False, "sign_in": True}
    assert as_admin().get("/me").json() == {"user_id": OWNER, "operator": True, "sign_in": True}


AI_REQUESTS = [
    ("/runs/{run_id}/evaluate?judge=true&allow_external_llm=true", None),
    ("/runs/{run_id}/evaluate?judge=1", None),
    ("/runs/{run_id}/evaluate?allow_external_llm=yes", None),
    ("/runs/{run_id}/evaluate?allow_claude=true", None),
    ("/runs/{run_id}/evaluate?judge=false&judge=true", None),
    ("/apps/{app_id}/generate-suite", {"allow_external_llm": True}),
    ("/apps/{app_id}/generate-suite", {"allow_external_llm": "on"}),
    ("/apps/{app_id}/profile/draft", {"allow_external_llm": True}),
    ("/apps/{app_id}/profile/draft", {}),  # asking the app: its replies go to the AI
    ("/apps/{app_id}/profile/draft", {"documents": [{"name": "a.txt", "text": "We open at 9."}]}),
]


@pytest.mark.parametrize("path, body", AI_REQUESTS)
def test_other_users_get_no_ai(world, repo, path, body):
    response = as_user(ANNA).post(path.format(**world["anna"]), json=body)

    assert (response.status_code, response.json()["detail"]) == (403, access.AI_FOR_OPERATOR)
    assert not repo.drafts and repo.runs[world["anna"]["run_id"]]["evaluation_status"] is None


@pytest.mark.parametrize("given", [{}, {"seed_text": "x"}, {"use_llm": True, "seed_text": "x"}])
def test_a_suite_of_another_user_is_made_without_ai(world, monkeypatch, given):
    made = []

    async def remember(repo, suite_id, options, **rest):
        made.append(options)

    monkeypatch.setattr(routes, "fill_in_background", remember)
    world_app = world["anna"]["app_id"]
    fact = world["anna"]["fact_id"]
    as_user(ANNA).post(f"/apps/{world_app}/profile/facts/{fact}", json={"confirmed": True})

    assert as_user(ANNA).post(f"/apps/{world_app}/generate-suite", json=given).status_code == 202
    assert [(o.use_llm, o.allow_external_llm) for o in made] == [(False, False)]


def test_the_operator_keeps_the_ai(world):
    response = as_admin().post(f"/runs/{world['nobody']['run_id']}/evaluate?judge=true")

    assert response.status_code == 422  # the consent is still needed, as before


# Tokens.

def status(headers):
    return TestClient(app, client=("203.0.113.5", 5000)).get("/me", headers=headers).status_code


@pytest.mark.parametrize("headers", [
    {},
    bearer("not-a-token"),
    bearer(token(ANNA, secret="another-secret-0123456789-abcdefghij")),
    bearer(token(ANNA, exp=int(time.time()) - 120)),
    bearer(token(ANNA, exp=None)),
    bearer(token(ANNA, aud="anon")),
    bearer(token(ANNA, iss="https://other.supabase.example/auth/v1")),
    bearer(token(ANNA, role="anon")),
    bearer(token(ANNA, role="service_role")),
    bearer(token(ANNA, is_anonymous=True)),
    bearer(token("not-a-user-id")),
    bearer(token(None)),
    bearer(jwt.encode({"sub": ANNA}, None, algorithm="none")),
    {"Authorization": token(ANNA)},
])
def test_only_a_good_token_is_accepted(sign_in, headers):
    assert status(headers) == 401


def test_a_good_token_and_the_admin_key(sign_in):
    assert status(bearer(token(ANNA))) == 200
    assert status(bearer(ADMIN)) == 200
    assert status(bearer("wrong")) == 401


def test_with_sign_in_this_computer_needs_a_token_too(sign_in, monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", "")
    assert TestClient(app, client=("127.0.0.1", 5000)).get("/me").status_code == 401


def test_the_admin_key_needs_an_account(sign_in, monkeypatch, caplog):
    monkeypatch.setenv("QE_OPERATOR_ID", "")
    assert status(bearer(ADMIN)) == 401
    assert status(bearer(token(ANNA))) == 200
    auth.warn_if_open()
    assert "QE_OPERATOR_ID is empty" in caplog.text


def test_no_secret_without_a_configured_one(sign_in, monkeypatch):
    monkeypatch.setenv("QE_SUPABASE_JWT_SECRET", "")
    assert status(bearer(token(ANNA))) == 401


def test_the_token_is_not_logged(sign_in, caplog):
    good, bad = token(ANNA), token(ANNA, aud="anon")
    with caplog.at_level("DEBUG"):
        status(bearer(good)), status(bearer(bad))
    assert good not in caplog.text and bad not in caplog.text and ADMIN not in caplog.text


@pytest.fixture
def signing_key(sign_in, monkeypatch):
    """A project that signs with a key pair, as Supabase now does."""
    private = ec.generate_private_key(ec.SECP256R1())
    public = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    served = {"keys": [{**public, "kid": "k1", "alg": "ES256", "use": "sig"}]}
    fetched = []
    monkeypatch.setattr(auth, "_keys", {})
    monkeypatch.setattr(auth, "_fetched", ("", 0.0))
    monkeypatch.setattr(auth, "fetch_keys", lambda url: (fetched.append(url), served)[1])
    monkeypatch.setenv("QE_SUPABASE_JWT_SECRET", "")
    return private, fetched


def test_a_token_signed_with_supabases_key(signing_key):
    private, fetched = signing_key
    good = token(ANNA, secret=private, algorithm="ES256", headers={"kid": "k1"})
    forged = token(ANNA, secret=ec.generate_private_key(ec.SECP256R1()), algorithm="ES256", headers={"kid": "k1"})

    assert status(bearer(good)) == 200
    assert status(bearer(forged)) == 401
    assert fetched == [URL]  # kept


def test_made_up_key_ids_do_not_cause_a_fetch_each(signing_key):
    private, fetched = signing_key
    for number in range(5):
        unknown = token(ANNA, secret=private, algorithm="ES256", headers={"kid": f"made-up-{number}"})
        assert status(bearer(unknown)) == 401
    assert len(fetched) == 1


def test_keys_that_cannot_be_read_refuse_the_token(signing_key, monkeypatch):
    private, _ = signing_key

    def down(url):
        raise auth.httpx.ConnectError("down")

    monkeypatch.setattr(auth, "fetch_keys", down)
    assert status(bearer(token(ANNA, secret=private, algorithm="ES256", headers={"kid": "k1"}))) == 401
    assert status(bearer(ADMIN)) == 200


def test_a_deleted_or_blocked_user_is_told_so(sign_in, repo):
    """The dashboard asks /me first: it must not look signed in (T90)."""
    repo.gone = {ANNA}
    response = TestClient(app).get("/me", headers=bearer(token(ANNA)))
    assert (response.status_code, response.json()["detail"]) == (401, "this account was deleted or blocked")
    assert TestClient(app).get("/me", headers=bearer(ADMIN)).status_code == 200


def test_keys_stay_when_they_cannot_be_read_again(signing_key, monkeypatch):
    """One failed refresh must not sign everyone out, but not for ever (T90)."""
    private, _ = signing_key
    good = bearer(token(ANNA, secret=private, algorithm="ES256", headers={"kid": "k1"}))
    assert status(good) == 200

    def down(url):
        raise auth.httpx.ConnectError("down")

    monkeypatch.setattr(auth, "fetch_keys", down)
    now = auth.time.monotonic()
    monkeypatch.setattr(auth.time, "monotonic", lambda: now + 700)
    assert status(good) == 200
    monkeypatch.setattr(auth.time, "monotonic", lambda: now + auth.KEEP_KEYS_S + 60)
    assert status(good) == 401


def test_made_up_key_ids_cannot_force_fetches_while_the_keys_cannot_be_read(signing_key, monkeypatch):
    private, _ = signing_key

    def signed(kid):
        return bearer(token(ANNA, secret=private, algorithm="ES256", headers={"kid": kid}))

    good = signed("k1")
    assert status(good) == 200
    attempts = []

    def down(url):
        attempts.append(url)
        raise auth.httpx.ConnectError("down")

    monkeypatch.setattr(auth, "fetch_keys", down)
    now = auth.time.monotonic()
    monkeypatch.setattr(auth.time, "monotonic", lambda: now + 700)
    assert [status(signed(f"made-up-{n}")) for n in range(5)] == [401] * 5
    assert status(good) == 200 and len(attempts) == 1
    monkeypatch.setattr(auth.time, "monotonic", lambda: now + 761)  # a minute later: one more try
    assert status(good) == 200 and status(signed("made-up")) == 401 and len(attempts) == 2
