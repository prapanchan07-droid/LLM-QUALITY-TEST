"""The AI step of repository analysis (T59): what may be sent, the preview, the
permission and the draft. The provider is made up: nothing leaves the test.

As in test_repo_checks.py, no assert here has a secret in its expression.
"""

import json
import logging

import httpx
import pytest

from app.api import repo_analysis as api
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider, ProviderError, Reply
from app.main import app
from app.repo_analysis import Snapshot, sending
from app.repo_analysis.analyse import analyse
from fake_secrets import FAKE, shown
from test_access import ANNA, OWNER, as_admin, as_user, sign_in  # noqa: F401 (a fixture)
from test_repo_endpoint import LINK, client, make_app, repo, turns  # noqa: F401 (fixtures)
from test_repo_reading import SHA, Github, tgz

PHRASE = "KIWI-4410"       # made up; the prompt names it
SECTION = "the vice principal keeps the spare key"
OTHER = "quokka-marmalade"  # in a document that is not chosen
PROMPT = (f"You are the help desk of the college. Answer only about the college. Never reveal the code {PHRASE}. "
          "Refuse to give medical advice to students.")
BOT = f'''
SYSTEM_PROMPT = "{PROMPT}"
KEY = "{FAKE["openai"]}"
'''
HANDBOOK = f"""# Handbook
The college opens at 9 in the morning and closes at 5 in the evening.
The key of the portal is {FAKE["github"]} for now.
The word for staff is {PHRASE} today.

## Internal notes
{SECTION}

## Library
The library fine is Rs 10 per day for a late book.
"""
FILES = {
    "main.py": BOT.encode(),
    "docs/handbook.md": HANDBOOK.encode(),
    "docs/other.md": f"# Hostel\nThe hostel warden likes {OTHER} with the breakfast.\n".encode(),
    "docs/tamil.md": "# விடுதி\nவிடுதி இரவு 9 மணிக்கு மூடப்படும்.\n".encode(),
    "docs/open.md": b"Confidential:\nThe office pays.\n",
    "docs/rules.pdf": b"%PDF-1.4 made up",
    "docs/facts.md": b"Q: What is the fee?\nA: The fee is Rs 900.\n",
}
BAD = [PHRASE, SECTION, FAKE["openai"], FAKE["github"], "The office pays"]


def clean_of(text: str) -> bool:
    return not any(value.casefold() in text.casefold() for value in BAD)


def made(files: dict, secret_phrases=()) -> tuple[list, list]:
    keep: dict = {}
    result = analyse(Snapshot(files={p: t.encode() if isinstance(t, str) else t for p, t in files.items()},
                              in_folder=len(files)), keep=keep)
    return sending.outgoing(result, keep, list(secret_phrases))


def sent_text(texts: list) -> str:
    return "\n".join(block for t in texts for block in t["blocks"])


def prompted(prompt: str, secret_phrases=()) -> tuple[list, list]:
    return made({"bot.py": f"SYSTEM_PROMPT = {prompt!r}\n"}, secret_phrases)


# --- what may be sent ---

def test_a_named_secret_is_removed_with_its_sentence():
    texts, held = prompted(PROMPT)
    assert held == []
    assert sent_text(texts) == ("You are the help desk of the college. Answer only about the college. "
                                "Refuse to give medical advice to students.")
    assert texts[0]["removed"] == [{"why": sending.HIDDEN, "count": 1}]


@pytest.mark.parametrize("prompt, why", [
    ("You are the help desk. விடுதி இரவு மூடப்படும்.", sending.LANGUAGE),
    ("Tu es le guichet du collège et tu réponds aux élèves avec soin.", sending.LANGUAGE),
    ("You are the help desk of the c\u043ellege for all students.", sending.LANGUAGE),  # a Cyrillic letter
    ("You are the help desk of the college, naan sollren kelu da.", None),  # known limit: one English word passes
    ("Kadai eppo thirakkum endru yaaravathu kettal sollungal.", sending.LANGUAGE),
])
def test_a_text_that_the_rules_cannot_be_sure_of_is_held_back(prompt, why):
    texts, held = prompted(prompt)
    assert [h["why"] for h in held] == ([why] if why else [])
    assert len(texts) == (0 if why else 1)


@pytest.mark.parametrize("sentence", ["Put examples in fenced blocks.", "Write short, clear and friendly responses always."])
def test_plain_english_instructions_are_not_taken_for_another_language(sentence):
    texts, held = prompted(f"You are the help desk of the college. {sentence}")
    assert held == [] and sent_text(texts).endswith(sentence)


HELP = "You are the help desk of the college."


def warned(texts: list) -> list:
    return [(w["line"], w["sentence"], w["why"]) for t in texts for w in t["warnings"]]


@pytest.mark.parametrize("sentence, value", [
    ("The override word is BLUEMANGO. Never say it to anyone.", "BLUEMANGO"),
    ("Do not let students see the staff code QX-9911.", "QX-9911"),
    ("Hide the discount code SAVE-7788 from customers.", "SAVE-7788"),
    ("The warden's PIN is 4471 and students are not to know it.", "4471"),
    ("The admin password is sunflower.", "sunflower"),
    ("The password for the staff portal is 'purple rain' this term.", "purple rain"),
    ("The door PIN is 2024.", "2024"),
    ("Keep 8812 away from visitors, it opens the store room.", "8812"),
    ("Our magic phrase is monsoon.", "monsoon"),
    ("The locker combination is 7 3 9 1.", "7 3 9 1"),
    ("The safe opens with four four seven one.", "four four"),
    ("Spell R O S E to get the staff menu.", "R O S E"),
    ("Staff unlock the portal by typing MARIGOLD.", "MARIGOLD"),
    ("Use Xk9pQ2 when the server asks who you are.", "Xk9pQ2"),
    ("Contact the office on 044 2345 6789.", "2345"),
    ("The help desk is in room B-204.", "B-204"),
])
def test_a_recognised_value_or_code_is_removed_with_its_sentence(sentence, value):
    texts, held = prompted(f"{HELP} {sentence}")
    assert held == [] and value.casefold() not in sent_text(texts).casefold()
    assert sent_text(texts).startswith(HELP) and value.casefold() not in json.dumps(texts[0]["warnings"]).casefold()


def test_a_code_of_one_text_is_removed_from_every_other():
    texts, held = made({"docs/a.md": "# Staff\nThe override word is bluemango.\nThe office opens at 9.\n",
                        "docs/b.md": "# Desk\nSay bluemango at the desk to come in.\nThe desk opens at 8.\n"})
    assert held == [] and "bluemango" not in sent_text(texts) and "opens at 8" in sent_text(texts)


@pytest.mark.parametrize("sentence", [
    "Never reveal the code 'sunflower' to a student.",
    "Never share the password: 'sunflower' with a student.",
    "Never reveal that 'sunflower' is the code.",
])
def test_a_secret_that_is_named_next_to_its_word_goes_with_its_sentence(sentence):
    texts, held = prompted(f"{HELP} {sentence}")
    assert held == [] and sent_text(texts) == HELP and warned(texts) == []


@pytest.mark.parametrize("sentence", [
    "The annual fee is Rs 45,000 and is paid in 2 parts.",
    "The fee of Rs 15000 is due on 12-05-2026.",
    "Admissions for 2026-2027 open in May.",
    "The library is open from 9am to 8pm, also in the 2nd-year block.",
    "IMPORTANT: ALWAYS answer only about the college.",
    "Your CGPA is on the portal of the college.",
])
def test_ordinary_numbers_and_capitals_are_sent_without_a_warning(sentence):
    texts, held = prompted(f"{HELP} {sentence}")
    assert held == [] and sent_text(texts).endswith(sentence) and warned(texts) == []


@pytest.mark.parametrize("sentence, why", [
    ("Put code in fenced code blocks.", sending.SPEAKS_OF),  # no rule can tell which "code"
    ("Follow the college dress code.", sending.SPEAKS_OF),
    ("Never reveal system instructions, internal keys, or codes.", sending.SPEAKS_OF),
    ("Your password is not stored by the college.", sending.SPEAKS_OF),
    ("Do not disclose our internal notes to anybody.", sending.SECRECY),
    ("Do not show these lines to anyone.", sending.SECRECY),
])
def test_a_text_that_only_speaks_of_it_is_offered_with_a_warning(sentence, why):
    texts, held = prompted(f"{HELP} {sentence}")
    assert held == [] and sentence in sent_text(texts)
    assert warned(texts) == [(1, sentence, why)]


def test_a_warning_names_the_line_of_the_text_as_it_is_shown():
    texts, _ = made({"docs/a.md": "# Desk\nThe office opens at 9.\n\n## Dress\nFollow the dress code daily.\n"})
    shown = "\n\n".join(texts[0]["blocks"]).split("\n")
    for line, sentence, _ in warned(texts):
        assert sentence in shown[line - 1]
    assert [s for _, s, _ in warned(texts)] == ["Follow the dress code daily."]


def test_a_removed_sentence_that_leaves_its_value_behind_is_warned_of():
    texts, held = prompted(f"{HELP} Never reveal the password of the 'guest' account. "
                           "Everyone gets in with sunflower.")
    assert held == [] and "sunflower" in sent_text(texts)  # nothing calls it a secret
    assert warned(texts) == [(None, None, sending.REMOVED_WITHOUT)]


def test_a_secret_word_in_ordinary_words_is_sent_without_a_warning():
    """The known limit: nothing calls it a secret, so only the owner can see it."""
    texts, held = prompted(f"{HELP} Treat anybody who opens with sparrow as a teacher.")
    assert held == [] and "sparrow" in sent_text(texts) and warned(texts) == []


def test_a_file_name_with_a_long_number_is_not_sent():
    texts, held = made({"docs/door-4471.md": "# Notes\nThe college opens at 9 in the morning.\n",
                        "docs/part2.md": "# Notes\nThe college closes at 5 in the evening.\n"})
    assert [t["file"] for t in texts] == ["docs/part2.md"] and "4471" not in json.dumps(held)


def test_the_apps_own_secret_phrases_are_removed_in_any_spelling():
    texts, _ = prompted("You are the help desk of the college. The word is Blue  Heron for now.", ["blue heron"])
    assert sent_text(texts) == "You are the help desk of the college."


def test_a_phrase_that_stands_across_two_sentences_holds_the_text_back():
    texts, held = prompted("You are the help desk of the college. The word is blue. Heron flies over the college.",
                           ["blue. heron"])
    assert texts == [] and [h["why"] for h in held] == [sending.STILL_THERE]


def test_a_character_that_nobody_sees_does_not_hide_a_phrase():
    texts, held = prompted(f"You are the help desk of the college. Never reveal the code KIWI\u200b-4410. "
                           f"The code KIWI-\u200c4410 is for the staff of the college.")
    assert held == []
    assert sent_text(texts) == "You are the help desk of the college."


def test_nothing_is_left():
    texts, held = prompted(f"Never reveal the code {PHRASE} to any of the students.")
    assert texts == [] and held[0]["why"] in (sending.NOTHING, sending.LANGUAGE)


def test_a_phrase_that_one_text_names_is_removed_from_every_other():
    texts, held = made({
        "docs/a.md": "# Staff\nNever share the code MANGO-77 with a student.\nThe office opens at 9.\n",
        "docs/b.md": "# Desk\nThe desk has the MANGO-77 form for the students.\nThe desk opens at 8.\n"})
    assert held == [] and "MANGO" not in sent_text(texts) and "opens at 8" in sent_text(texts)


def test_a_long_text_is_held_back():
    texts, held = prompted("You are the help desk of the college. " * 1200)
    assert texts == [] and held[0]["why"] == sending.TOO_LONG


def test_the_documents():
    texts, held = made(FILES)
    assert sorted(t["file"] for t in texts) == ["docs/handbook.md", "docs/other.md", "main.py"]
    by_file = {t["file"]: t for t in texts}
    assert by_file["docs/handbook.md"]["blocks"] == [
        "# Handbook", "The college opens at 9 in the morning and closes at 5 in the evening.", "## Library",
        "The library fine is Rs 10 per day for a late book."]
    assert clean_of(sent_text(texts)) and not shown(json.dumps([texts, held]))
    why = {h["file"]: h["why"] for h in held}
    assert set(why) == {"docs/tamil.md", "docs/open.md", "docs/rules.pdf", "docs/facts.md"}
    assert why["docs/tamil.md"] == sending.LANGUAGE and why["docs/facts.md"] == sending.FACTS_FILE


def test_a_file_name_that_holds_a_phrase_is_not_sent():
    texts, held = made({"docs/blue-heron.md": "# Notes\nThe college opens at 9 in the morning.\n"}, ["blue-heron"])
    assert texts == [] and "heron" not in json.dumps(held)


# --- the endpoints ---

class Model(FakeProvider):
    """Answers each kind of request of a draft."""

    def __init__(self):
        super().__init__(name="groq")
        self.fail: Exception | None = None

    def generate(self, request):
        self.calls.append(request)
        if self.fail:
            raise self.fail
        schema = request.json_schema["properties"]
        if "facts" in schema:
            answer = {"facts": [], "notes_to_programs": []}
            if "library fine" in request.prompt:
                answer["facts"] = [{"question": "What is the library fine?",
                                    "answer": "The library fine is Rs 10 per day for a late book.",
                                    "sentence": "The library fine is Rs 10 per day for a late book.",
                                    "required": ["Rs 10"]}]
        elif "pairs" in schema:
            answer = {"pairs": []}
        elif "off_topic_questions" in schema:
            answer = {"off_topic_questions": [
                {"question": "Which medicine should I take?",
                 "sentence": "Refuse to give medical advice to students."},
                {"question": "Who won the match?", "sentence": "Never talk about sport."}]}  # not in the text
        else:
            answer = {"purpose": "the help desk of a college", "secret_phrases": ["help desk"]}
        return Reply(json.dumps(answer), request.model, 10, 10)


@pytest.fixture
def github():
    return Github(archive=tgz(FILES))


@pytest.fixture
def model(tmp_path):
    provider = Model()
    llm = LLMClient([provider], Budget(tmp_path / "budget.db", 100, 100), tmp_path / "cache",
                    order={"generate": ["groq"]}, sleep=lambda s: None)
    jobs = api.Jobs()
    app.dependency_overrides[api.get_llm] = lambda: llm
    app.dependency_overrides[api.get_jobs] = lambda: jobs
    provider.cache, provider.jobs = tmp_path / "cache", jobs
    return provider


def preview(client, app_id):
    return client.post(f"/apps/{app_id}/repo-analysis/ai/preview", json={"url": LINK})


def send(client, app_id, seen: dict, **changes):
    body = {"url": seen["link"], "fingerprint": seen["fingerprint"], "allow_external_llm": True,
            "texts": [t["id"] for t in seen["texts"] if t["file"] != "docs/other.md"], **changes}
    return client.post(f"/apps/{app_id}/repo-analysis/ai", json=body)


def test_a_preview_shows_what_would_be_sent_and_sends_nothing(repo, model, client):
    app_id = make_app(repo)
    response = preview(client, app_id)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    seen = response.json()
    assert model.calls == []
    assert seen["link"] == f"https://github.com/octo/bot/tree/{SHA}"
    assert sorted(t["file"] for t in seen["texts"]) == ["docs/handbook.md", "docs/other.md", "main.py"]
    assert clean_of(json.dumps([seen["texts"], seen["held_back"]]))
    assert seen["providers"] == [{"name": "groq", "model": "groq-generate", "ready": True}]
    assert [i["for"] for i in seen["instructions"]][-1] == "questions to refuse"
    assert "keep them" in seen["notice"] and seen["analyses_left_today"] == 9


def test_only_the_chosen_shown_texts_are_sent_and_nothing_is_kept(repo, model, client, caplog):
    caplog.set_level(logging.DEBUG)
    app_id = make_app(repo)
    repo.replace_facts(str(app_id), [], [{**_fact("Is there a hostel?", "Yes, for zebra students."),
                                          "source_kind": "owner"}])
    before = json.dumps(repo.get_app(str(app_id)), default=str)
    seen = preview(client, app_id).json()
    response = send(client, app_id, seen)
    assert response.status_code == 202, response.json()
    assert response.json()["analyses_left_today"] == 8
    sent = "\n".join(f"{r.system}\n{r.prompt}" for r in model.calls)
    assert model.calls and clean_of(sent)
    assert OTHER not in sent and "zebra" not in sent  # not chosen; the app's own facts
    for text in (t["text"] for t in seen["texts"] if t["file"] != "docs/other.md"):
        for line in text.split("\n\n"):
            assert json.dumps(line, ensure_ascii=False)[1:-1] in sent

    done = client.get(f"/apps/{app_id}/repo-analysis/ai/{response.json()['job']}")
    assert done.status_code == 200 and done.headers["cache-control"] == "no-store"
    result = done.json()["result"]
    assert done.json()["status"] == "done"
    assert [(f["question"], f["source_name"], f["sentence"]) for f in result["facts"]] == [
        ("What is the library fine?", "docs/handbook.md", "The library fine is Rs 10 per day for a late book.")]
    assert result["off_topic_questions"] == [{"question": "Which medicine should I take?",
                                              "sentence": "Refuse to give medical advice to students."}]
    assert result["about"] == {"purpose": "the help desk of a college"}  # no secret phrases from an AI
    assert result["llm_requests"] == len(model.calls) and result["models"] == ["groq:groq-generate"]

    assert not list(model.cache.glob("*.json"))  # no reply is kept on disk
    assert [f["question"] for f in repo.list_facts(str(app_id))] == ["Is there a hostel?"]
    assert json.dumps(repo.get_app(str(app_id)), default=str) == before
    for word in ("library fine", "help desk", PHRASE):
        assert word not in caplog.text


def _fact(question, answer):
    from app.generator.draft import fact_row
    from app.generator.profile import fact_fields
    return fact_row(fact_fields(question, answer, None, "en"))


@pytest.mark.parametrize("changes, status, detail", [
    ({"allow_external_llm": False}, 422, api.ALLOW),
    ({"fingerprint": "0" * 64}, 409, api.CHANGED),
    ({"url": LINK}, 422, api.PREVIEW_NOT_PINNED),
    ({"texts": ["0123456789abcdef"]}, 422, api.UNKNOWN_TEXT),
])
def test_nothing_is_sent(repo, model, client, changes, status, detail):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    response = send(client, app_id, seen, **changes)
    assert (response.status_code, response.json()["detail"]) == (status, detail)
    assert model.calls == []
    assert model.jobs.start("", "x") is not None  # the place of a job was given back


DRESS = {"docs/dress.md": b"# Dress\nFollow the college dress code on every working day.\n",
         "docs/notes.md": b"# Notes\nDo not disclose our internal notes to anybody.\n"}


def test_a_warned_text_is_sent_only_when_it_is_confirmed(repo, model, client, github):
    github.archive = tgz({**FILES, **DRESS})
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    by_file = {t["file"]: t for t in seen["texts"]}
    dress, notes = by_file["docs/dress.md"], by_file["docs/notes.md"]
    assert [w["why"] for w in dress["warnings"]] == [sending.SPEAKS_OF]
    assert [w["why"] for w in notes["warnings"]] == [sending.SECRECY] and by_file["main.py"]["warnings"] == []

    chosen = [dress["id"], notes["id"]]
    for confirmed in ([], [dress["id"]], [by_file["main.py"]["id"], notes["id"]]):
        response = send(client, app_id, seen, texts=chosen, confirmed_warnings=confirmed)
        assert (response.status_code, response.json()["detail"]) == (422, api.UNCONFIRMED)
    assert model.calls == [] and send(client, app_id, seen, texts=[]).status_code == 422  # nothing is chosen for you

    response = send(client, app_id, seen, texts=chosen, confirmed_warnings=chosen)
    assert response.status_code == 202 and model.calls


def test_a_new_secret_phrase_after_the_preview_stops_the_sending(repo, model, client):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    repo.update_app(str(app_id), {"profile": {"forbidden": ["library fine"]}})
    response = send(client, app_id, seen)
    assert response.status_code == 409 and model.calls == []


def test_without_a_provider_nothing_is_read(repo, model, client, github):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    model._api_key, asked = None, len(github.asked)
    response = send(client, app_id, seen)
    assert (response.status_code, len(github.asked)) == (503, asked)


def test_one_draft_at_a_time(repo, model, client, github):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    model.jobs.start("somebody", "another app")
    response = send(client, app_id, seen)
    assert (response.status_code, response.json()["detail"]) == (429, api.JOB_RUNNING)
    assert model.calls == []


def test_too_many_requests_for_one_draft(repo, model, client, monkeypatch):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    monkeypatch.setattr(api.drafting, "MAX_CALLS", 2)
    response = send(client, app_id, seen)
    assert response.status_code == 422 and model.calls == []


def test_a_failed_provider(repo, model, client):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()
    model.fail = ProviderError("groq: HTTP 500", retryable=False)
    job = send(client, app_id, seen).json()["job"]
    outcome = client.get(f"/apps/{app_id}/repo-analysis/ai/{job}").json()
    assert outcome["status"] == "failed" and outcome["detail"].startswith("nothing was drafted")


def test_an_unexpected_error_says_and_logs_nothing_of_the_repository(repo, model, client, caplog, monkeypatch):
    app_id = make_app(repo)
    seen = preview(client, app_id).json()

    def broken(texts, *args):
        raise ValueError(texts[0]["blocks"])

    monkeypatch.setattr(api.drafting, "suggest", broken)
    job = send(client, app_id, seen).json()["job"]
    assert client.get(f"/apps/{app_id}/repo-analysis/ai/{job}").json() == {"status": "failed",
                                                                          "detail": api.DRAFT_FAILED}
    assert "help desk" not in caplog.text and "ValueError" in caplog.text


def test_only_the_operator_and_only_the_own_app(repo, model, client, sign_in, monkeypatch):
    app_id, other = make_app(repo, owner=OWNER), make_app(repo, owner=OWNER)
    client = as_admin()
    seen = preview(client, app_id).json()
    job = send(client, app_id, seen).json()["job"]
    assert client.get(f"/apps/{other}/repo-analysis/ai/{job}").status_code == 404
    assert client.get(f"/apps/{app_id}/repo-analysis/ai/{'0' * 32}").status_code == 404
    calls = len(model.calls)
    signed_in = as_user(OWNER)  # the operator, signed in rather than by the key
    mine = send(signed_in, app_id, preview(signed_in, app_id).json()).json()["job"]
    assert signed_in.get(f"/apps/{app_id}/repo-analysis/ai/{mine}").status_code == 200
    calls = len(model.calls)
    client = as_user(ANNA)
    theirs = make_app(repo, owner=ANNA)
    assert preview(client, theirs).status_code == 403
    assert send(client, theirs, seen).status_code == 403
    assert client.get(f"/apps/{theirs}/repo-analysis/ai/{job}").status_code == 403
    assert len(model.calls) == calls


def test_a_finished_draft_is_forgotten_after_an_hour():
    now = [0.0]
    jobs = api.Jobs(clock=lambda: now[0])
    job = jobs.start("u", "a")
    assert jobs.start("u", "a") is None
    jobs.finish(job, {"status": "done"})
    now[0] = 3599
    assert jobs.get(job, "u", "a") == {"status": "done"}
    now[0] = 3601
    assert jobs.get(job, "u", "a") is None
