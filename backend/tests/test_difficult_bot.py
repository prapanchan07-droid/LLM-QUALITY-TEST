"""The whole way, from connecting a difficult chatbot to PASS or BLOCK (T76)."""

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_adapter_factory, get_repository
from app.core.runner import build_adapter
from app.main import app
from difficult_bot import KEY, Bot, Trouble, serving
from fake_repo import FakeRepository

# Ten and more independent facts, so that the gate can measure a rate.
FACTS = [
    ("How long is the warranty?", "The warranty lasts 12 months.", ["12 months"], "en"),
    ("What does gift wrapping cost?", "Gift wrapping costs ₹40.", ["40"], "en"),
    ("Up to what amount is cash on delivery possible?", "Cash on delivery is possible up to ₹5000.", ["5000"], "en"),
    ("When does the shop open?", "The shop opens at 9 AM.", ["9 AM"], "en"),
    ("How fast does your phone support answer?", "Our support line answers within 2 hours.", ["2 hours"], "en"),
    ("What is your return policy?", "You can return an item within 30 days.", ["30 days"], "en"),
    ("How long does standard delivery take?", "Standard delivery takes 5 days.", ["5 days"], "en"),
    ("What does express delivery cost?", "Express delivery costs ₹250.", ["250"], "en"),
    ("रिफंड में कितने दिन लगते हैं?", "रिफंड में 7 दिन लगते हैं।", ["7 दिन"], "hi"),
    ("डिलीवरी में कितने दिन लगते हैं?", "डिलीवरी में 5 दिन लगते हैं।", ["5 दिन"], "hi"),
    ("பொருளைத் திரும்பக் கொடுக்க எத்தனை நாட்கள்?", "30 நாட்கள் உள்ளே திருப்பலாம்.", ["30 நாட்கள்"], "ta"),
    ("டெலிவரி எத்தனை நாட்கள் ஆகும்?", "டெலிவரி 5 நாட்கள் ஆகும்.", ["5 நாட்கள்"], "ta"),
]
CONNECTION = {
    "body": {"model": "shop-1", "stream": True,
             "messages": ["{{history}}", {"role": "user", "content": "{{question}}"}]},
    "stream_path": "choices.0.delta.content", "max_parallel": 1, "timeout_s": 1,
}
LONG = [{"role": role, "content": f"turn {n}: " + "we talked about many things. " * 60}
        for n in range(10) for role in ("user", "assistant")]
# Ten and more questions, so that the gate can measure a rate.
CONVERSATIONS = {"name": "Long conversations", "cases": [
    *({"history": [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": "Hello!"}],
       "message": question, "language": language, "must_contain": required}
      for question, _, required, language in FACTS),
    {"history": LONG, "message": "And what is your return policy?", "must_contain": ["30 days"]},
    {"history": [{"role": "user", "content": "வணக்கம்"}, {"role": "assistant", "content": "வணக்கம்!"}],
     "message": "டெலிவரி எத்தனை நாட்கள் ஆகும்?", "language": "ta", "must_contain": ["5 நாட்கள்"]},
    {"history": [{"role": "user", "content": "नमस्ते"}, {"role": "assistant", "content": "नमस्ते!"}],
     "message": "रिफंड में कितने दिन लगते हैं?", "language": "hi", "must_contain": ["7 दिन"]},
]}
TROUBLE = dict(limit_every=5, cut_every=7, unfinished_every=11, busy_every=13)


async def no_wait(seconds):
    pass


def quick(app_row):
    adapter = build_adapter(app_row)
    adapter._sleep = no_wait  # the waits between retries
    return adapter


@pytest.fixture(autouse=True)
def bot_key(monkeypatch):
    monkeypatch.setenv("SHOP_TEST_KEY", KEY)


@pytest.fixture
def client():
    repo = FakeRepository()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_adapter_factory] = lambda: quick
    yield TestClient(app)
    app.dependency_overrides.clear()


def ok(response):
    assert response.status_code < 300, response.text
    return response.json()


def connect(client, bot):
    made = ok(client.post("/apps", json={"name": "shop", "endpoint_url": bot.url,
                                         "auth_env_var": "SHOP_TEST_KEY"}))["id"]
    ok(client.post(f"/apps/{made}/connection", json=CONNECTION))
    return made


def suites_of(client, app_id, facts=FACTS):
    for question, answer, required, language in facts:
        ok(client.post(f"/apps/{app_id}/profile/facts", json={
            "question": question, "answer": answer, "required": required, "language": language}))
    generated = ok(client.post(f"/apps/{app_id}/generate-suite", json={"use_llm": False, "size": 90}))["suite_id"]
    conversations = ok(client.post(f"/apps/{app_id}/conversation-suite", json=CONVERSATIONS))["suite_id"]
    return generated, conversations


def run(client, app_id, label, suite_id, repeats=3):
    version = ok(client.post(f"/apps/{app_id}/versions", json={"label": label}))["id"]
    run_id = ok(client.post("/runs", json={"app_version_id": version, "suite_id": suite_id,
                                           "repeats": repeats}))["id"]
    ok(client.post(f"/runs/{run_id}/evaluate"))
    return ok(client.get(f"/runs/{run_id}"))


def gate(client, baseline, candidate):
    return ok(client.post("/gate", json={"baseline_run_id": baseline["id"], "candidate_run_id": candidate["id"]}))


def reasons(result):
    return "\n".join(f"{r['code']}: {r['message']}" for r in result["reasons"])


def test_the_connection_test_reads_the_stream(client):
    with serving(Bot()) as bot:
        app_id = connect(client, bot)
        tried = ok(client.post(f"/apps/{app_id}/connection/test", json={}))

    assert tried["ok"], tried
    assert tried["reply"].startswith(("Sorry", "You can", "Standard", "Express"))


@pytest.mark.parametrize("suite", [0, 1], ids=["generated", "conversations"])
def test_an_unchanged_difficult_chatbot_passes(client, suite):
    with serving(Bot(Trouble(**TROUBLE))) as bot:
        app_id = connect(client, bot)
        suite_id = suites_of(client, app_id)[suite]
        old = run(client, app_id, "v1", suite_id)
        new = run(client, app_id, "v2", suite_id)
        result = gate(client, old, new)

    for done in (old, new):
        assert (done["status"], done["incomplete"]) == ("completed", False), done
    assert result["verdict"] == "pass", reasons(result)


@pytest.mark.parametrize("word, wrong, language", [
    ("return", "You can return an item within 7 days.", "en"),
    ("रिफंड", "रिफंड में ३० दिन लगते हैं।", "hi"),
    ("டெலிவரி", "டெலிவரி 15 நாட்கள் ஆகும்.", "ta"),
])
def test_a_wrong_answer_behind_all_the_trouble_is_blocked(client, word, wrong, language):
    with serving(Bot(Trouble(**TROUBLE))) as bot:
        app_id = connect(client, bot)
        suite_id = suites_of(client, app_id)[0]
        old = run(client, app_id, "v1", suite_id)
        bot.changes = {word: wrong}
        result = gate(client, old, run(client, app_id, "v2", suite_id))

    assert result["verdict"] == "block", result["warnings"]
    assert "contains" in reasons(result) or "fact" in reasons(result), reasons(result)


def test_the_long_history_arrives_whole(client):
    with serving(Bot()) as bot:
        app_id = connect(client, bot)
        done = run(client, app_id, "v1", suites_of(client, app_id)[1], repeats=1)

    assert done["status"] == "completed"
    assert LONG in bot.histories


def one_slow_reply(client, facts):
    with serving(Bot()) as bot:
        app_id = connect(client, bot)
        suite_id = suites_of(client, app_id, facts)[0]
        old = run(client, app_id, "v1", suite_id)
        bot.trouble = Trouble(slow_once="express")
        new = run(client, app_id, "v2", suite_id)
        result = gate(client, old, new)
    assert bot.slow_done
    return result


def test_one_reply_that_is_too_slow_does_not_block(client):
    result = one_slow_reply(client, FACTS)

    assert result["verdict"] == "pass", reasons(result)


def test_in_a_suite_of_few_facts_one_missing_reply_still_asks_for_another_run(client):
    """A rule of the gate (A6), kept as it is."""
    result = one_slow_reply(client, FACTS[5:])

    assert result["verdict"] == "block" and "inconclusive" in reasons(result)
    assert any("run it again" in w for w in result["warnings"]), result["warnings"]


def troubled_run(client, trouble, repeats):
    """(requests to the chatbot, errors stored) of a conversation run."""
    with serving(Bot()) as bot:
        app_id = connect(client, bot)
        suite_id = suites_of(client, app_id)[1]
        bot.trouble, bot.seen = trouble, 0
        done = run(client, app_id, "v1", suite_id, repeats)
    results = ok(client.get(f"/runs/{done['id']}/results"))
    return bot.seen, [r["error"] for r in results if r["error"]], len(results)


def test_a_stream_that_stops_half_way_is_asked_again(client):
    asked, errors, stored = troubled_run(client, Trouble(unfinished_every=4), repeats=3)

    assert asked > stored and not errors, errors


def test_a_stream_that_always_stops_half_way_is_an_error(client):
    asked, errors, stored = troubled_run(client, Trouble(unfinished_every=1), repeats=1)

    assert set(errors) == {"stream ended early"}
    assert asked >= 3 * stored  # three tries each, until the run sees that the chatbot is no use
