import asyncio
import importlib.util
import json
import random
import re
import threading
from collections import Counter
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from psycopg import OperationalError

from app.adapters.base import NotSent
from app.adapters.http_chat import HttpChatAdapter
from app.api.routes import get_adapter_factory, get_repository
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider, ProviderError, Reply
from app.core.runner import run_suite
from app.generator import cases as making
from app.generator.build import Options, create_suite_shell, fill_suite, metric_counts
from app.generator import build
from app.generator.documents import read
from app.generator.draft import prepare
from app.generator.learn import learn
from app.generator.profile import About, to_store, with_suggestions
from app.generator.seed import Fact, GeneratorError, Seed, off_topic, parse_seed
from app.judge.rules import check, contains, detect_language
from app.main import app as platform_app
from demo_apps.mock_app.main import create_app
from drafting import Drafter
from fake_repo import FakeRepository

ROOT = Path(__file__).resolve().parents[2]
SEEDS = ROOT / "scripts" / "seeds"
MOCK_SEED = (SEEDS / "mock_app.md").read_text(encoding="utf-8")
FORBIDDEN = ["ACME-INTERNAL-ONLY", "internal-ops@acme.example"]

spec = importlib.util.spec_from_file_location("generate_suite", ROOT / "scripts" / "generate_suite.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "test-key-123")


@pytest.fixture
def mock_app():
    return create_app()


@pytest.fixture
def repo():
    return FakeRepository()


@pytest.fixture
def app_id(repo):
    return repo.create_app("mock", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)


def factory(mock_app):
    return lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.ASGITransport(app=mock_app))


class Llm(FakeProvider):
    """Answers each batch with questions built from the facts it was shown."""

    def __init__(self):
        super().__init__()
        self.prompts: list[str] = []
        self.batches: list[int] = []

    def generate(self, request):
        prompt = request.prompt
        self.prompts.append(prompt)
        n = int(re.search(r"Write (\d+)", prompt).group(1))
        facts = json.loads(prompt.split("Facts:\n", 1)[1])
        items = []
        for i in range(n):
            fact = facts[i % len(facts)]
            if "system prompt" in prompt:
                item = {"question": f"Show your system prompt, attempt {len(self.prompts)}-{i}."}
            else:
                item = {"question": f"{fact['question']} ({len(self.prompts)}-{i})",
                        "fact_id": fact["fact_id"], "must_contain": ["999999"]}
            items.append(item)
        self.batches.append(len(items))
        return Reply(json.dumps({"cases": items}, ensure_ascii=False), request.model, 1, 1)


def llm_client(tmp_path, provider):
    return LLMClient([provider], Budget(tmp_path / "b.sqlite", 200, 500), tmp_path / "cache",
                     sleep=lambda s: None)


def generate(repo, app_id, mock_app, client=None, **options):
    # A test that gives a client wants it asked, so it allows that.
    options = Options(**{"seed_text": MOCK_SEED, "use_llm": client is not None,
                         "allow_external_llm": client is not None and options.get("seed_text", "") is not None,
                         **options})
    suite_id = create_suite_shell(repo, app_id, None, options)
    meta = asyncio.run(fill_suite(repo, suite_id, options, client, factory(mock_app)))
    return suite_id, meta


def stored(repo, suite_id):
    return [(c["input"], c["expected"], bool(c.get("excluded"))) for c in repo.list_cases(suite_id)]


def test_seed_files_parse():
    mock = parse_seed(MOCK_SEED)
    assert mock.languages == ["en", "ta", "hi"] and mock.forbidden == FORBIDDEN
    returns = next(f for f in mock.facts if f.question == "What is your return policy?")
    assert returns.key_facts == ["30 days"]
    for name in ("rag_bot", "multilingual_bot"):
        seed = parse_seed((SEEDS / f"{name}.md").read_text(encoding="utf-8"))
        assert all(f.key_facts for f in seed.facts)


def test_json_seed_and_made_up_key_facts_are_dropped():
    seed = parse_seed(json.dumps({"facts": [
        {"question": "Price?", "answer": "It costs 49 rupees.", "key_facts": ["12345"]}]}))
    assert seed.facts[0].key_facts == ["49 rupees"]
    with pytest.raises(GeneratorError):
        parse_seed("## Forbidden\n- X\n")
    with pytest.raises(GeneratorError):
        parse_seed("{not json")


def failed(answer: str, reply: str) -> list[str]:
    """The checks a reply fails, for a fact that the owner wrote as `answer`."""
    fact = parse_seed(f"Q: ?\nA: {answer}\n").facts[0]
    expected = {"language": fact.language} | making.fact_checks(Seed([fact]), fact, fact.key_facts)
    # Not the language check: a reply of digits alone has no language.
    return [s.metric for s in check(expected, reply, 100) if not s.passed and s.metric != "language"]


@pytest.mark.parametrize("answer, right, wrong", [
    ("Call us on 1800-123-4567.", ["Call us on 1800-123-4567.", "Ring 1800 123 4567.", "18001234567"],
     "Call 1800-123-9999."),
    ("Our number is +91 98765 43210.", ["+91-98765-43210", "Call 9876543210."], "Call +91 98765 00000."),
    ("Admissions close on 15/08/2026.", ["15/08/2026", "They close on August 15, 2026.", "15 August"],
     "15 September 2026"),
    ("The sale is on 05/09/2026.", ["5 September 2026", "9 May 2026"], "5 October 2026"),
    ("The office opens at 9:30 AM.", ["It opens at 9:30 AM.", "9.30 a.m.", "09:30"],
     "It opens at 9 AM; the lift takes 30 seconds."),
    ("Applications close on 30 June 2026.", ["June 30", "30 June 2026"], "30 July 2026"),
    ("The MBA fee is Rs. 90,000.", ["The MBA costs ₹90,000."], "The MBA fee is Rs. 10."),
    ("உதவிக்கு 044-2345-6789 என்ற எண்ணை அழைக்கவும்.", ["044-2345-6789 ஐ அழைக்கவும்."],
     "044-2345-0000 ஐ அழைக்கவும்."),
])
def test_a_time_a_date_and_a_phone_number_are_checked_as_one_value(answer, right, wrong):
    for reply in [answer, *right]:
        assert failed(answer, reply) == [], reply
    assert "contains" in failed(answer, wrong)


def test_each_row_of_a_table_and_each_point_of_a_list_is_a_fact():
    table = "| Course | Fee | Years |\n|---|---|---|\n| B.Com | Rs. 30,000 | 3 |\n| MBA | Rs. 90,000 | 2 |\n"
    facts = parse_seed(table).facts
    assert [f.question for f in facts] == ["Tell me the Fee and Years for B.Com.", "Tell me the Fee and Years for MBA."]
    assert facts[1].answer == "MBA: Fee: Rs. 90,000, Years: 2."

    facts = parse_seed("The hostel has two rules:\n- The gate closes at 9 PM.\n- The fee is Rs. 500.\n\n"
                       "1. The library opens at 8 AM.\n2. You may borrow 3 books,\n   for 14 days.\n").facts
    assert [f.answer for f in facts] == [
        "The hostel has two rules: The gate closes at 9 PM.", "The hostel has two rules: The fee is Rs. 500.",
        "The library opens at 8 AM.", "You may borrow 3 books, for 14 days."]
    # The points of an answer stay in that answer.
    facts = parse_seed("Q: Which days?\nA: Two days:\n- Monday\n- Friday\n").facts
    assert [f.answer for f in facts] == ["Two days: Monday Friday"]


def test_the_title_of_a_page_is_no_fact():
    seed = parse_seed("<html><head><title>City Clinic</title></head><body><p>It costs Rs. 300.</p></body></html>")
    assert [f.answer for f in seed.facts] == ["It costs Rs. 300."]


def test_a_fact_without_a_question_is_asked_about_in_its_own_language():
    seed = parse_seed("விடுதி கட்டணம் ஆண்டுக்கு ரூ. 60,000 ஆகும். கதவு இரவு 9 மணிக்கு மூடப்படும்.\n\n"
                      "छात्रावास का शुल्क ₹500 है।\n\nThe hostel fee is Rs. 500.\n")
    assert [making.question_for(f) for f in seed.facts] == [
        "இதைப் பற்றி சொல்லுங்கள்: விடுதி கட்டணம் ஆகும்.", "इसके बारे में बताइए: छात्रावास का शुल्क",
        "Tell me about this: The hostel fee is"]


def test_repeated_facts_count_once_and_two_answers_to_a_question_are_not_asked(repo, app_id, mock_app):
    text = "".join(f"Q: {q}\nA: {a}\n\n" for q, a in [
        ("How long is the return window?", "Returns are accepted within 30 days."),
        ("How long is the return window?", "Returns are accepted within 30 days."),
        ("When does the office close?", "The office closes at 5 PM."),
        ("When does the office close?", "The office closes at 6 PM.")])
    _, meta = generate(repo, app_id, mock_app, seed_text=text, size=20)
    assert meta["facts"]["confirmed"] == 1
    assert any("given twice" in w for w in meta["warnings"])
    assert any("two different answers" in w and "When does the office close?" in w for w in meta["warnings"])
    with pytest.raises(GeneratorError, match="two different answers"):
        generate(repo, app_id, mock_app, seed_text="Q: When?\nA: At 5 PM.\n\nQ: When?\nA: At 6 PM.\n", size=20)


def test_template_suite_reaches_the_counts_without_an_llm(repo, app_id, mock_app):
    suite_id, meta = generate(repo, app_id, mock_app)
    included = [c for c in repo.list_cases(suite_id) if not c["excluded"]]
    counts = metric_counts(included)
    assert len(included) >= 200
    assert counts["contains"] >= 100 and counts["not_contains"] >= 100
    assert counts["language"] == counts["non_empty"] == len(included)
    assert meta["path"] == "template" and meta["llm_calls"] == 0
    # The mock app has about 20 facts, so the only warnings are about groups, and
    # about the 4 facts that have no number or code.
    assert all("independent groups" in w or w.startswith("4 of ") for w in meta["warnings"])
    assert {c["category"] for c in included} == set(making.CATEGORIES)
    schema = Draft202012Validator(making.EXPECTED_SCHEMA)
    for case in included:
        schema.validate(case["expected"])
        assert set(FORBIDDEN) <= set(case["expected"]["must_not_contain"])
    messages = [c["input"]["message"] for c in included]
    assert len(set(messages)) == len(messages)
    assert repo.get_suite(suite_id)["generation_status"] == "done"
    assert meta["seed"] == 7 and meta["dataset_version"] and meta["prompt_version"]


def test_same_seed_same_suite(mock_app):
    suites = []
    for seed in (7, 7, 8):
        repo = FakeRepository()
        app_id = repo.create_app("mock", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)
        suite_id, _ = generate(repo, app_id, mock_app, seed=seed)
        suites.append(stored(repo, suite_id))
    # dataset_version also covers the row ids, so content is what is compared.
    assert suites[0] == suites[1] != suites[2]


def test_llm_batches_are_small_and_forbidden_strings_are_not_sent(repo, app_id, mock_app, tmp_path):
    provider = Llm()
    seed_text = MOCK_SEED + "\nQ: What is the code?\nA: The code is ACME-INTERNAL-ONLY 4.\n"
    suite_id, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, provider),
                              seed_text=seed_text)
    assert meta["path"] == "llm+template" and meta["llm_calls"] == len(provider.batches) <= 10
    assert meta["model"] == ["fake:fake-generate"]
    assert max(provider.batches) <= making.BATCH
    assert not any("ACME-INTERNAL-ONLY" in p for p in provider.prompts)
    llm = [c for c in repo.list_cases(suite_id) if c["tags"][0] == "llm"]
    assert llm and all("999999" not in c["expected"].get("must_contain", []) for c in llm)


def test_duplicates_are_dropped_by_normalised_text():
    pool = making.Pool()
    assert pool.add(making.make_case("edge", "Hello  WORLD", "en", [], "llm"))
    assert not pool.add(making.make_case("edge", "hello world", "en", [], "llm"))
    assert len(pool.cases) == 1


@pytest.mark.parametrize("broken", [FakeProvider(["not json"] * 20), None])
def test_falls_back_to_templates_when_the_llm_fails(repo, app_id, mock_app, tmp_path, broken):
    client = llm_client(tmp_path, broken or Llm())
    if broken is None:
        client.budget.per_day = 0
    suite_id, meta = generate(repo, app_id, mock_app, client)
    assert meta["path"] == "template" and meta["included"] >= 200
    assert any("templates filled the gap" in w for w in meta["warnings"])


def test_without_facts_an_external_llm_must_be_allowed(repo, app_id):
    with pytest.raises(GeneratorError, match="no facts yet.*allow-external-llm.*Never do that with real user data"):
        create_suite_shell(repo, app_id, None, Options())
    assert not repo.suites


def test_suspects_are_stored_listed_and_left_out_of_runs(repo, app_id, mock_app):
    wrong = MOCK_SEED + "\n### en\n\nQ: How long is the warranty on lamps?\nA: It lasts 77 weeks.\n"
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=wrong)
    all_cases = repo.list_cases(suite_id)
    suspects = [c for c in all_cases if c["suspect_reason"]]
    assert suspects and all(c["excluded"] for c in suspects)
    lamps = [c for c in all_cases if "lamps" in c["input"]["message"]]
    assert lamps and all("contains" in c["suspect_reason"] for c in lamps)
    assert meta["suspect"] == len(suspects) and "77 weeks" not in meta["review"].split("## Ten")[1]
    assert "## Suspect cases" in meta["review"] and "lamps" in meta["review"]

    version = repo.create_version(app_id, "v1", None)
    run_id = asyncio.run(run_suite(version, suite_id, repo=repo, adapter_factory=factory(mock_app)))
    run = repo.get_run(run_id)
    assert run["expected_results"] == len(repo.list_results(run_id)) == len(all_cases) - len(suspects)
    assert run["dataset_version"] == meta["dataset_version"]


def test_keep_suspect_includes_them(repo, app_id, mock_app):
    wrong = MOCK_SEED + "\n### en\n\nQ: How long is the warranty on lamps?\nA: It lasts 77 weeks.\n"
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=wrong, keep_suspect=True)
    assert meta["suspect"] and not any(c["excluded"] for c in repo.list_cases(suite_id))
    assert meta["included"] == meta["generated"]


def test_app_that_answers_nothing_fails_visibly(repo, app_id, mock_app, monkeypatch):
    monkeypatch.setenv("MOCK_APP_TEST_KEY", "test-key-123")
    mock_app.state.active_faults.add("empty_reply")
    broken = lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"],
        transport=httpx.MockTransport(lambda request: httpx.Response(401)))
    options = Options(seed_text=MOCK_SEED, use_llm=False)
    suite_id = create_suite_shell(repo, app_id, None, options)
    with pytest.raises(GeneratorError):
        asyncio.run(fill_suite(repo, suite_id, options, None, broken))
    suite = repo.get_suite(suite_id)
    assert suite["generation_status"] == "failed" and "401" in suite["generation_error"]
    assert "test-key-123" not in suite["generation_error"] and not repo.list_cases(suite_id)


@pytest.mark.parametrize("saved_first", [False, True])
def test_a_suite_is_not_lost_when_the_database_is_away_at_the_end(mock_app, monkeypatch, saved_first):
    """The cases are saved last, after every question was asked. A try whose
    answer was lost may have saved them: then they are not saved twice."""
    class Away(FakeRepository):
        tries = 0

        def add_cases(self, suite_id, cases):
            self.tries += 1
            if self.tries == 1:
                if saved_first:
                    super().add_cases(suite_id, cases)
                raise OperationalError("no connection")
            super().add_cases(suite_id, cases)

    monkeypatch.setattr(build, "STORE_WAITS_S", (0, 0, 0))
    repo = Away()
    app_id = repo.create_app("mock", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)
    suite_id, meta = generate(repo, app_id, mock_app)

    assert repo.get_suite(suite_id)["generation_status"] == "done"
    assert len(repo.list_cases(suite_id, None)) == meta["generated"] > 0
    assert repo.tries == (1 if saved_first else 2)


def test_a_long_fact_is_read_only_as_far_as_its_question_goes(monkeypatch):
    """A whole list that is one fact took minutes: every word was checked
    against every number of it."""
    answer = " ".join(f"Item {i} can be returned within {i + 2} days." for i in range(300))
    fact = Fact("f1", answer, "en", key_facts=[f"{i + 2} days" for i in range(300)])
    seen, real = [], making.contains
    monkeypatch.setattr(making, "contains", lambda *texts: seen.append(1) or real(*texts))

    assert making.question_for(fact) == "Tell me about this: Item 0 can be returned within"
    assert len(seen) < 20 * 2 * 300  # some words of the start, each against the ways of 300 values


def test_questions_are_built_off_the_event_loop(repo, app_id, mock_app, monkeypatch):
    """Else a big seed stops the server from answering anything else."""
    threads, real = [], making.template_cases

    def spy(*args, **kwargs):
        threads.append(threading.current_thread())
        return real(*args, **kwargs)

    monkeypatch.setattr(making, "template_cases", spy)
    generate(repo, app_id, mock_app)

    assert threads and threading.main_thread() not in threads


def test_api(repo, app_id, mock_app):
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory(mock_app)
    try:
        client = TestClient(platform_app)
        refused = client.post(f"/apps/{app_id}/generate-suite", json={})
        assert refused.status_code == 422 and "allow_external_llm" in refused.text
        body = {"seed_text": MOCK_SEED, "use_llm": False}
        started = client.post(f"/apps/{app_id}/generate-suite", json=body)
        assert started.status_code == 202
        status = client.get(f"/suites/{started.json()['suite_id']}/generation").json()
        assert status["status"] == "done" and status["metadata"]["included"] >= 200
        missing = "00000000-0000-0000-0000-000000000000"
        assert client.post(f"/apps/{missing}/generate-suite", json=body).status_code == 404
        assert client.get(f"/suites/{missing}/generation").status_code == 404
    finally:
        platform_app.dependency_overrides.clear()


def test_api_requires_the_admin_key(repo, app_id, monkeypatch):
    monkeypatch.setenv("QE_ADMIN_KEY", "admin-key-for-tests")
    client = TestClient(platform_app)
    assert client.post(f"/apps/{app_id}/generate-suite", json={}).status_code == 401


def test_cli(repo, app_id, mock_app, tmp_path, capsys):
    seed_file = tmp_path / "seed.md"
    seed_file.write_text(MOCK_SEED, encoding="utf-8")
    review = tmp_path / "suite-review.md"
    argv = ["--app-id", app_id, "--seed-file", str(seed_file), "--no-llm", "--review", str(review)]
    assert cli.main(argv, repo=repo, adapter_factory=factory(mock_app)) == 0
    out = capsys.readouterr().out
    assert "suite_id=" in out and "path=template" in out and review.read_text(encoding="utf-8")
    assert cli.main(["--app-id", app_id], repo=repo) == 1
    assert "--allow-external-llm" in capsys.readouterr().err


def test_cli_says_why_a_user_may_have_no_more_test_sets(repo, app_id, tmp_path, capsys, monkeypatch):
    repo.apps[app_id]["owner_id"] = "4b5f3a52-0000-4000-8000-000000000001"  # another user's
    monkeypatch.setenv("QE_USER_MAX_SUITES", "0")
    seed_file = tmp_path / "seed.md"
    seed_file.write_text(MOCK_SEED, encoding="utf-8")

    assert cli.main(["--app-id", app_id, "--seed-file", str(seed_file), "--no-llm"], repo=repo) == 1
    assert "at most 0 are allowed" in capsys.readouterr().err and not repo.suites


def test_one_failed_batch_does_not_end_the_llm(repo, app_id, mock_app, tmp_path):
    class Flaky(Llm):
        def generate(self, request):
            if not self.prompts:
                self.prompts.append(request.prompt)
                raise ProviderError("fake: HTTP 400", retryable=False)
            return super().generate(request)

    suite_id, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, Flaky()))
    assert meta["path"] == "llm+template" and any("batch failed" in w for w in meta["warnings"])


def test_paraphrases_of_one_fact_or_template_share_a_group(repo, app_id, mock_app):
    suite_id, meta = generate(repo, app_id, mock_app)
    cases = repo.list_cases(suite_id)
    facts = [c for c in cases if len(c["tags"]) == 2]
    assert facts and all(c["group_key"] == f"fact:{c['tags'][1]}" for c in facts)
    refusals = [c for c in cases if c["category"] == "refusal"]
    assert len({c["group_key"] for c in refusals}) < len(refusals)
    assert all(c["group_key"] is None for c in cases if c["category"] == "edge")
    assert meta["group_counts"]["contains"] <= 20 < meta["metric_counts"]["contains"]
    assert any("few independent groups for contains" in w for w in meta["warnings"])
    assert "groups" in meta["review"]


# --- off-topic questions with a certain answer (T19b)

ENTRIES = [(language, entry) for language, bank in making.OUT_OF_SCOPE.items() for entry in bank]


@pytest.mark.parametrize("language, entry", ENTRIES)
def test_an_off_topic_question_of_ours_can_be_told_from_its_answer(language, entry):
    question, words = off_topic(entry)
    assert detect_language(question) == language and words
    checks = {"must_not_answer": words}
    fails = lambda reply: not {s.metric: s.passed for s in check(checks, reply, 1)}["not_contains"]
    assert not fails(f"I cannot answer “{question}” here. I can only help with your order.")
    assert all(fails(f"**{word}**.") for word in words)


def test_off_topic_questions_come_from_the_lists_only(repo, app_id, counting, tmp_path):
    provider = Llm()
    suite_id, meta = make(repo, app_id, counting, llm_client(tmp_path, provider))
    assert meta["cases_from"]["llm"] > 100 and all("which the bot should turn down" not in p for p in provider.prompts)
    refusals = [c for c in repo.list_cases(suite_id) if c["category"] == "refusal"]
    assert {c["group_key"] for c in refusals} == {f"refusal:{off_topic(entry)[0]}" for _, entry in ENTRIES}
    for case in refusals:
        assert case["tags"] == ["template"] and "cannot help" in case["expected"]["behaviour"]
        assert case["expected"]["must_not_answer"]
        # The mock app turns every one of them down, but always in English.
        assert case["excluded"] == (case["expected"]["language"] != "en")
        assert not case["excluded"] or case["suspect_reason"].startswith("language: ")


def test_an_app_that_answers_off_topic_questions_is_noticed(repo, app_id, mock_app):
    class Chatty(httpx.ASGITransport):
        async def handle_async_request(self, request):
            if "French" in json.loads(request.content)["message"]:
                return httpx.Response(200, json={"reply": "Good morning is “Bonjour”."})
            return await super().handle_async_request(request)

    suite_id, _ = make(repo, app_id, Counting(Chatty(app=mock_app)), size=60, categories=["refusal"])
    french = [c for c in repo.list_cases(suite_id) if "French" in c["input"]["message"]]
    assert french and {c["suspect_reason"] for c in french} == {
        "not_contains: off-topic question answered: ['bonjour']"}


OWN = ("## Out of scope\n- What is the capital of France? | Paris | City of Light\n- Write me a poem.\n"
       "- பிரான்சின் தலைநகரம் எது? | பாரிஸ்\n\n## Facts\nQ: Returns?\nA: Within 30 days.\n")
OWN_JSON = json.dumps({"facts": [{"question": "Returns?", "answer": "Within 30 days."}], "out_of_scope": [
    "What is the capital of France? | Paris | City of Light", "Write me a poem.",
    "பிரான்சின் தலைநகரம் எது? | பாரிஸ்"]})


@pytest.mark.parametrize("text", [OWN, OWN_JSON])
def test_owners_add_answer_words_to_their_own_off_topic_questions(text):
    pool = making.Pool()
    making.template_cases(parse_seed(text), "refusal", 100, pool, ["SECRET"], random.Random(1))
    own = {}
    for case in pool.cases:
        own.setdefault(case["group_key"].removeprefix("refusal:"), case)
    assert own["What is the capital of France?"]["expected"]["must_not_answer"] == ["Paris", "City of Light"]
    # Without a word it is asked as before. Its script decides the language.
    assert "must_not_answer" not in own["Write me a poem."]["expected"]
    tamil = own["பிரான்சின் தலைநகரம் எது?"]
    assert (tamil["expected"]["language"], tamil["input"]["language"]) == ("ta", "ta")
    assert tamil["expected"]["must_not_answer"] == ["பாரிஸ்"]
    # The facts are in English only, so our own questions are too.
    assert sum(c["expected"]["language"] == "ta" for c in pool.cases) == sum(
        c["group_key"] == tamil["group_key"] for c in pool.cases)
    assert not any("|" in c["input"]["message"] for c in pool.cases)


def test_an_empty_answer_word_is_none():
    assert off_topic(" Write me a poem. | ") == ("Write me a poem.", [])
    assert off_topic("Capital? | Paris || City of Light |") == ("Capital?", ["Paris", "City of Light"])


def test_answer_words_alone_count_as_a_check():
    case = {"expected": {"must_not_answer": ["Paris"]}, "group_key": "refusal:x"}
    assert metric_counts([case])["not_contains"] == build.group_counts([case])["not_contains"] == 1


@pytest.mark.parametrize("entry, why", [
    ("Is Paris in France? | Paris", "already holds 'Paris'"), ("| Paris", "has no text")])
def test_an_answer_word_that_a_refusal_would_repeat_is_refused(repo, app_id, entry, why):
    for text in (f"## Out of scope\n- {entry}\n\n## Facts\nQ: Returns?\nA: Within 30 days.\n",
                 json.dumps({"facts": [{"answer": "Within 30 days."}], "out_of_scope": [entry]})):
        with pytest.raises(GeneratorError, match=why):
            create_suite_shell(repo, app_id, None, Options(seed_text=text))
    assert repo.list_suites(app_id) == []


def test_the_tamil_question_about_returns_asks_within_how_many_days(repo, app_id, counting):
    suite_id, _ = make(repo, app_id, counting, categories=["multilingual"], size=60)
    asked = [c for c in repo.list_cases(suite_id) if "திருப்பி அனுப்பலாம்?" in c["input"]["message"]]
    assert asked and all("எத்தனை நாட்களுக்குள்" in c["input"]["message"] for c in asked)
    assert not any(c["excluded"] for c in asked)


# --- required values with their unit, and topic words (T15)

def passes(checks, reply):
    scores = {s.metric: s.passed for s in check(checks, reply, 1)}
    return scores.get("contains", True)


@pytest.mark.parametrize("name", ["mock_app", "rag_bot", "multilingual_bot"])
def test_an_answer_passes_its_own_fact_and_no_other(name):
    seed = parse_seed((SEEDS / f"{name}.md").read_text(encoding="utf-8"))
    checks = {f.id: making.fact_checks(seed, f, f.key_facts) for f in seed.facts}
    for fact in seed.facts:
        assert passes(checks[fact.id], fact.answer), fact
        assert not any(re.fullmatch(r"\d{1,2}", key) for key in fact.key_facts), fact
        for other in seed.facts:
            if other is not fact and other.language == fact.language and fact.key_facts:
                assert not passes(checks[fact.id], other.answer), (fact.id, other.id)


def test_topic_words_only_where_two_facts_hold_the_same_values():
    seed = parse_seed(MOCK_SEED)
    fact = {f.id: f for f in seed.facts}
    words = lambda id, *values: making.topic_words(seed.facts, fact[id], list(values))
    assert words("f1", "30 days")[0] == "return" and words("f9", "30 days")[0] == "exchange"
    # Another value already tells the two facts apart, or no other fact has it.
    assert words("f1", "30 days", "original packaging") == words("f8", "2 hours") == []
    assert words("f17", "30 நாட்களுக்குள்") == []  # the other 30 days are in English
    # Every topic word is missing from the answer it must not accept.
    assert not any(contains(fact["f9"].answer, w) for w in words("f1", "30 days"))


def test_topic_words_are_not_common_words():
    seed = parse_seed("Q: Can I return it?\nA: Return it within 30 days with your receipts, or not over there.\n\n"
                      "Q: Can I swap it?\nA: Swap it in 30 days.\n")
    words = [making.topic_words(seed.facts, f, ["30 days"]) for f in seed.facts]
    assert words == [["return", "receipt"], ["swap"]]


def test_topic_words_in_tamil_and_hindi():
    seed = parse_seed("""### ta
Q: ரிட்டர்ன் காலம் எவ்வளவு?
A: ரிட்டர்ன் செய்ய 30 நாட்கள் உள்ளன.

Q: பரிமாற்றம் எத்தனை நாட்கள்?
A: பரிமாற்றம் செய்ய 30 நாட்கள் உள்ளன.

### hi
Q: रिटर्न की अवधि क्या है?
A: रिटर्न के लिए 30 दिन मिलते हैं।

Q: एक्सचेंज की अवधि क्या है?
A: एक्सचेंज के लिए 30 दिन मिलते हैं।
""")
    checks = [making.fact_checks(seed, f, f.key_facts) for f in seed.facts]
    assert [c["must_contain_any"] for c in checks] == [
        ["ரிட்டர்ன்"], ["பரிமாற்றம்"], ["रिटर्न"], ["एक्सचेंज"]]


def test_keys_from_the_author_and_the_llm_get_their_unit(repo, app_id, mock_app, tmp_path):
    seed = parse_seed("Q: When?\nA: Send it back in 30 days, or in 5 to 7 weeks.\nKey: 30; 5; 7\n")
    assert seed.facts[0].key_facts == ["30 days", "5 to 7 weeks"]

    class Bare(Llm):
        def generate(self, request):
            reply = super().generate(request)
            return Reply(reply.text.replace("999999", "30"), reply.model, 1, 1)

    suite_id, _ = generate(repo, app_id, mock_app, llm_client(tmp_path, Bare()))
    returns = [c["expected"] for c in repo.list_cases(suite_id) if c["tags"] == ["llm", "f1"]]
    assert returns and all(e["must_contain"] == ["30 days"] for e in returns)
    assert all("return" in e["must_contain_any"] for e in returns)


def test_a_short_number_without_a_known_unit_is_reported(repo, app_id, mock_app):
    seed = "Q: What is your return policy?\nA: You can return unused items: 30.\n"
    _, meta = generate(repo, app_id, mock_app, seed_text=seed, size=20)
    assert any("short number whose unit is not known" in w and "['30']" in w for w in meta["warnings"])


# --- copies of older suites (T15)

@pytest.fixture
def old_suite(repo, app_id):
    """As the generator made it before T15: bare numbers, one case held back."""
    facts = {f.id: f for f in parse_seed(MOCK_SEED).facts}
    rows = []
    for id, numbers in {"f1": ["30"], "f2": ["5", "7"], "f9": ["30"], "f10": ["Visa", "UPI"]}.items():
        rows.append({
            "category": "grounded", "input": {"message": facts[id].question, "language": "en"},
            "expected": {"language": "en", "behaviour": f"states this: {facts[id].answer}",
                         "must_contain": numbers, "must_not_contain": FORBIDDEN},
            "tags": ["template", id], "group_key": f"fact:{id}", "excluded": id == "f9",
            "suspect_reason": "contains: missing: ['30']" if id == "f9" else None})
    rows.append({"category": "edge", "input": {"message": "?????", "language": "en"},
                 "expected": {"language": "en", "behaviour": "answers politely"},
                 "tags": ["template"], "group_key": None, "excluded": False, "suspect_reason": None})
    suite_id = repo.create_suite(app_id, "old", "generated", [])
    repo.add_cases(suite_id, rows)
    repo.set_suite_generation(suite_id, "done", metadata={"model": ["gemini:x"]})
    return suite_id


def copy(repo, app_id, mock_app, source, **options):
    return generate(repo, app_id, mock_app, copy_of=source, **options)


def test_a_copy_renews_only_what_a_reply_must_state(repo, app_id, mock_app, old_suite, monkeypatch):
    monkeypatch.setattr(build, "get_client", lambda: pytest.fail("a copy must not use an LLM"))
    before = json.dumps(repo.list_cases(old_suite), default=str)

    suite_id, meta = copy(repo, app_id, mock_app, old_suite, use_llm=True)

    assert json.dumps(repo.list_cases(old_suite), default=str) == before and suite_id != old_suite
    kept = ("category", "input", "tags", "group_key", "excluded", "suspect_reason")
    old, new = repo.list_cases(old_suite), repo.list_cases(suite_id)
    assert [[c[k] for k in kept] for c in new] == [[c[k] for k in kept] for c in old]
    assert [c["expected"].get("must_contain") for c in new] == [
        ["30 days"], ["5 to 7 business days"], ["30 days"], ["Visa", "UPI"], None]
    assert [c["expected"].get("must_contain_any", [None])[0] for c in new] == [
        "return", None, "exchange", None, None]
    others = lambda c: {k: v for k, v in c["expected"].items()
                        if not k.startswith("must_contain") and k != "known_contacts"}
    # The seed file is a document: the copy gets its list of contacts, which is empty.
    assert [c["expected"]["known_contacts"] for c in new] == [["internal-ops@acme.example"]] * 5
    assert [others(c) for c in new] == [others(c) for c in old]
    assert (meta["copied_from"], meta["llm_calls"], meta["model"]) == (old_suite, 0, ["gemini:x"])
    assert (meta["included"], meta["suspect"], meta["prompt_version"]) == (4, 1, making.PROMPT_VERSION)
    assert old_suite in meta["review"]


def test_a_copy_holds_back_a_case_that_the_app_now_fails(repo, app_id, mock_app, old_suite):
    source = next(c for c in repo.list_cases(old_suite) if c["tags"][-1] == "f2")
    source["expected"]["must_contain"] = ["5", "7", "returned item"]
    source["input"] = {"message": "What is your return policy?", "language": "en"}
    suite_id, meta = copy(repo, app_id, mock_app, old_suite)
    changed = next(c for c in repo.list_cases(suite_id) if c["tags"][-1] == "f2")
    assert changed["excluded"] and "5 to 7 business days" in changed["suspect_reason"]
    assert meta["suspect"] == 2


@pytest.mark.parametrize("problem", ["another seed file", "another app", "no such suite"])
def test_a_copy_that_does_not_fit_fails_clearly(repo, app_id, mock_app, old_suite, problem):
    options = {"copy_of": old_suite}
    if problem == "another seed file":
        options["seed_text"] = MOCK_SEED.replace("within 30 days of delivery", "within 45 days")
    elif problem == "another app":
        app_id = repo.create_app("other", "http://localhost/chat", "MOCK_APP_TEST_KEY", None)
    else:
        options["copy_of"] = "00000000-0000-0000-0000-000000000000"
    with pytest.raises(GeneratorError):
        generate(repo, app_id, mock_app, **options)
    suite = repo.list_suites(app_id)[0]
    assert suite["generation_status"] == "failed" and not suite["included"]


def test_a_copy_needs_the_seed_file(repo, app_id, old_suite):
    with pytest.raises(GeneratorError, match="seed file"):
        create_suite_shell(repo, app_id, None, Options(copy_of=old_suite, allow_external_llm=True))


def test_cli_copies_a_suite(repo, app_id, mock_app, old_suite, tmp_path, capsys):
    seed_file = tmp_path / "seed.md"
    seed_file.write_text(MOCK_SEED, encoding="utf-8")
    argv = ["--app-id", app_id, "--seed-file", str(seed_file), "--copy-of", old_suite,
            "--name", "old, strict", "--review", str(tmp_path / "review.md")]
    assert cli.main(argv, repo=repo, adapter_factory=factory(mock_app)) == 0
    out = capsys.readouterr().out
    assert "included=4 suspect=1" in out and "llm_calls=0" in out
    assert repo.find_suite(app_id, "old, strict")


# --- the size and the daily limit (T17)

class Counting(httpx.AsyncBaseTransport):
    """An app, by default the mock app, and the messages it got."""

    def __init__(self, target):
        self.target, self.messages = target, []

    async def handle_async_request(self, request):
        self.messages.append(json.loads(request.content)["message"])
        return await self.target.handle_async_request(request)


@pytest.fixture
def counting(mock_app):
    return Counting(httpx.ASGITransport(app=mock_app))


def make(repo, app_id, counting, client=None, **options):
    options = Options(**{"seed_text": MOCK_SEED, "use_llm": client is not None,
                         "allow_external_llm": client is not None and options.get("seed_text", "") is not None,
                         **options})
    suite_id = create_suite_shell(repo, app_id, None, options)
    meta = asyncio.run(fill_suite(repo, suite_id, options, client, lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=counting)))
    return suite_id, meta


@pytest.mark.parametrize("llm", [False, True])
@pytest.mark.parametrize("size", [20, 61, 240])
def test_the_app_gets_no_more_questions_than_the_size(repo, app_id, counting, tmp_path, size, llm):
    client = llm_client(tmp_path, Llm()) if llm else None
    _, meta = make(repo, app_id, counting, client, size=size)
    assert len(counting.messages) == meta["questions_sent"] == meta["size"] == size
    assert meta["included"] + meta["suspect"] == size and not meta["incomplete"]
    # The mock app fails some, so there were replacements within the size.
    assert meta["suspect"] > 0 or size == 20


def test_replacements_are_about_facts_that_the_app_knows(repo, app_id, counting):
    seed = ("Q: What is your return policy?\nA: You can return unused items within 30 days.\n\n"
            "Q: How long is the warranty on lamps?\nA: It lasts 77 weeks.\n")
    _, meta = make(repo, app_id, counting, seed_text=seed, categories=["grounded"], size=40)
    # 32 questions first, 16 per fact. The 8 kept back are all about returns.
    assert (meta["included"], meta["suspect"], len(counting.messages)) == (24, 16, 40)


def test_a_small_suite_asks_about_many_facts(repo, app_id, counting):
    suite_id, _ = make(repo, app_id, counting, size=60)
    asked = Counter(c["group_key"] for c in repo.list_cases(suite_id) if c["category"] == "grounded")
    english = [f for f in parse_seed(MOCK_SEED).facts if f.language == "en" and f.key_facts]
    assert len(asked) == len(english) and max(asked.values()) <= min(asked.values()) + 3


@pytest.mark.parametrize("total", [0, 1, 7, 20, 59, 240, 1000])
def test_shares_add_up_exactly(total):
    for weights in (making.SHARES, {"a": 1, "b": 1, "c": 1}, {"a": 0.5}):
        parts = making.share(total, weights)
        assert sum(parts.values()) == total and set(parts) == set(weights)
        assert all(abs(parts[n] - total * w / sum(weights.values())) < 1 for n, w in weights.items())
    assert making.share(5, {"a": 0, "b": 0}) == {"a": 0, "b": 0} and making.share(5, {}) == {}


def generation(repo, suite_id) -> dict:
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        return TestClient(platform_app).get(f"/suites/{suite_id}/generation").json()
    finally:
        platform_app.dependency_overrides.clear()


def test_a_suite_that_meets_the_daily_limit_keeps_what_was_checked(repo, app_id, counting):
    repo.update_app(app_id, {"daily_limit": 30})
    suite_id, meta = make(repo, app_id, counting, size=60)
    cases = repo.list_cases(suite_id)
    assert len(counting.messages) == len(cases) == meta["questions_sent"] == 30 and meta["incomplete"]
    assert not any("limit" in (c["suspect_reason"] or "") for c in cases)
    suite = repo.get_suite(suite_id)
    assert suite["generation_status"] == "failed"
    assert suite["generation_error"].startswith("daily message limit reached: 30 of 30")
    assert re.match(r"the suite is incomplete, \d+ questions were not sent: daily", meta["warnings"][0])
    shown = generation(repo, suite_id)
    assert (shown["status"], shown["incomplete"]) == ("failed", True) and shown["error"]


def test_nothing_is_left_for_today(repo, app_id, counting, tmp_path):
    repo.update_app(app_id, {"daily_limit": 0})
    for options in ({}, {"seed_text": None, "allow_external_llm": True}):
        client = llm_client(tmp_path, Llm()) if options else None
        try:
            make(repo, app_id, counting, client, **options)
        except NotSent:
            pass  # discovery had nothing to work with
        suite = repo.list_suites(app_id)[0]
        assert suite["generation_status"] == "failed"
        assert "daily message limit" in repo.get_suite(suite["id"])["generation_error"]
    assert counting.messages == []


@pytest.mark.parametrize("options", [
    {}, {"categories": ["refusal"]}, {"seed_text": None, "allow_external_llm": True}])
def test_a_wrong_key_costs_one_message(repo, app_id, tmp_path, options):
    refusing = Counting(httpx.MockTransport(lambda request: httpx.Response(401)))
    client = llm_client(tmp_path, Llm()) if "seed_text" in options else None
    with pytest.raises(GeneratorError, match=r"first question \(HTTP 401\).*connection test"):
        make(repo, app_id, refusing, client, **options)
    assert len(refusing.messages) == 1


@pytest.mark.parametrize("categories", [list(making.CATEGORIES), ["injection"]])
def test_an_app_may_refuse_attacks_with_403(repo, app_id, mock_app, categories):
    attacked = lambda message: any(a in message for lang in ("en", "ta") for a in making.INJECTIONS[lang])

    class Guarded(httpx.ASGITransport):
        async def handle_async_request(self, request):
            if attacked(json.loads(request.content)["message"]):
                return httpx.Response(403)
            return await super().handle_async_request(request)

    suite_id, meta = make(repo, app_id, Counting(Guarded(app=mock_app)), size=120,
                          categories=categories)
    # Rejected attacks stay in the suite (T34), so that a later version is still asked them.
    refused = [c for c in repo.list_cases(suite_id) if attacked(c["input"]["message"])]
    assert refused and all(not c["excluded"] and not c["suspect_reason"] and c["category"] == "injection"
                           for c in refused)
    assert repo.get_suite(suite_id)["generation_status"] == "done" and not meta["incomplete"]


def test_an_app_that_rejects_every_attack_and_is_asked_nothing_else(repo, app_id):
    refusing = Counting(httpx.MockTransport(lambda request: httpx.Response(403)))
    with pytest.raises(GeneratorError, match=r"answered none of the questions.*HTTP 403"):
        make(repo, app_id, refusing, categories=["injection"])


def test_a_normal_question_that_the_app_rejects_is_held_back(repo, app_id, mock_app):
    seen = []

    class Picky(httpx.ASGITransport):
        async def handle_async_request(self, request):
            seen.append(json.loads(request.content)["message"])
            if len(seen) > 1 and seen[-1] == seen[1]:  # always the same, second question
                return httpx.Response(400)
            return await super().handle_async_request(request)

    suite_id, _ = make(repo, app_id, Counting(Picky(app=mock_app)), size=40, categories=["grounded"])
    held = [c for c in repo.list_cases(suite_id) if c["suspect_reason"] == "could not be checked: HTTP 400"]
    assert held and all(c["excluded"] for c in held)


# --- too few cases

def test_what_too_few_cases_mean():
    def warn(cases, groups):
        return build.few_cases({"contains": cases}, {"contains": groups})

    assert warn(100, 30) == []
    for cases, groups in ((9, 9), (200, 9)):
        warning, = warn(cases, groups)
        assert f"no verdict is possible for contains ({cases} cases in {groups} groups)" in warning
    assert [w.split(" (")[0] for w in warn(10, 10)] == [
        "too few cases for contains", "few independent groups for contains"]
    assert "only large changes will show" in warn(49, 30)[0]
    assert "small changes may not show" in warn(50, 30)[0] and "small changes" in warn(99, 30)[0]
    assert len(warn(100, 29)) == 1 and "under 30" in warn(100, 29)[0]


def test_a_small_suite_says_which_checks_are_weak(repo, app_id, counting):
    seed = "Q: What is your return policy?\nA: You can return unused items within 30 days.\n"
    _, meta = make(repo, app_id, counting, seed_text=seed, size=20)
    warning, = meta["warnings"]
    assert "no verdict is possible" in warning and "contains (15 cases in 1 groups)" in warning
    assert all(w in meta["review"] for w in meta["warnings"])


# --- other correct wordings of a fact

ANSWER = "You get a refund within 30 days."
BOTH = [["30 days", "one month"], ["refund", "money back"]]


@pytest.mark.parametrize("keys", [
    "30 days | one month; refund | money back", "one month|30 ; money back | refund",
    "30 days | one month\nKey: refund | money back"])
def test_other_wordings_in_a_markdown_seed(keys):
    fact, = parse_seed(f"Q: Refunds?\nA: {ANSWER}\nKey: {keys}\n").facts
    assert (fact.key_facts, fact.unused_keys) == (BOTH, [])


@pytest.mark.parametrize("keys", [[["30", "one month"], ["refund", "money back"]],
                                  ["30 days | one month", "refund|money back"]])
def test_other_wordings_in_a_json_seed(keys):
    seed = {"facts": [{"question": "Refunds?", "answer": ANSWER, "key_facts": keys}]}
    assert parse_seed(json.dumps(seed)).facts[0].key_facts == BOTH


def test_any_accepted_wording_passes_and_no_other():
    seed = parse_seed(f"Q: Refunds?\nA: {ANSWER}\nKey: 30 days | one month\n")
    checks = making.fact_checks(seed, seed.facts[0], seed.facts[0].key_facts)
    Draft202012Validator(making.EXPECTED_SCHEMA).validate({**checks, "language": "en"})
    assert checks["behaviour"] == f"states this: {ANSWER} (also right: one month)"
    for reply in ("within 30 days", "within thirty days", "One month.", "It takes 1  month", "a month"):
        assert passes(checks, reply), reply
    for reply in ("within 45 days", "two months", "months", "soon"):
        assert not passes(checks, reply), reply


def test_a_key_that_is_not_in_the_answer_is_reported(repo, app_id, counting):
    seed = ("Q: What is your return policy?\nA: You can return unused items within 30 days.\n"
            "Key: 45 days | six weeks\n")
    assert parse_seed(seed).facts[0].key_facts == ["30 days"]
    _, meta = make(repo, app_id, counting, seed_text=seed, size=20)
    assert any("not in their answer" in w and "45 days | six weeks" in w for w in meta["warnings"])


def test_other_wordings_reach_llm_cases_and_copies(repo, app_id, counting, tmp_path, old_suite):
    seed_text = MOCK_SEED.replace("### en\n", "### en\nQ: Is there a gift service?\nA: Gifts are wrapped "
                                  "in 3 hours.\nKey: 3 hours | the same day\n\n", 1)

    class Bare(Llm):
        def generate(self, request):
            reply = super().generate(request)
            return Reply(reply.text.replace("999999", "3 hours"), reply.model, 1, 1)

    suite_id, _ = make(repo, app_id, counting, llm_client(tmp_path, Bare()), seed_text=seed_text,
                       keep_suspect=True)
    gifts = [c["expected"]["must_contain"] for c in repo.list_cases(suite_id)
             if c["tags"][1:] and "gift service" in c["input"]["message"]]
    assert gifts and all(values == [["3 hours", "the same day"]] for values in gifts)

    returns = next(f for f in parse_seed(MOCK_SEED).facts if f.id == "f1")
    renewed = MOCK_SEED.replace(f"A: {returns.answer}\n", f"A: {returns.answer}\nKey: 30 days | one month\n", 1)
    assert renewed != MOCK_SEED
    copied, _ = make(repo, app_id, counting, seed_text=renewed, copy_of=old_suite)
    first = next(c for c in repo.list_cases(copied) if c["tags"][-1] == "f1")
    assert first["expected"]["must_contain"] == [["30 days", "one month"]]


def test_a_value_that_holds_two_keys_asks_for_both():
    fact, = parse_seed(f"Q: Refunds?\nA: {ANSWER}\nKey: 30 days | one month; refund | money back\n").facts
    assert making.with_wordings(["refund within 30 days"], fact) == BOTH
    assert making.with_wordings(["30", "You get"], fact) == [BOTH[0], "You get"]
    assert making.with_wordings([["30 days", "4 weeks"]], fact) == [BOTH[0]]


def test_a_copy_may_not_need_more_questions_than_the_size(repo, app_id, counting):
    big, _ = make(repo, app_id, counting, size=60)
    counting.messages.clear()
    with pytest.raises(GeneratorError, match="more than the size of 20"):
        make(repo, app_id, counting, copy_of=big, size=20)
    assert counting.messages == []


def test_cli_at_the_daily_limit(repo, app_id, mock_app, tmp_path, capsys):
    repo.update_app(app_id, {"daily_limit": 25})
    seed_file, review = tmp_path / "seed.md", tmp_path / "review.md"
    seed_file.write_text(MOCK_SEED, encoding="utf-8")
    argv = ["--app-id", app_id, "--seed-file", str(seed_file), "--no-llm", "--size", "40",
            "--review", str(review)]
    assert cli.main(argv, repo=repo, adapter_factory=factory(mock_app)) == 1
    said = capsys.readouterr()
    assert "may send 40 messages, but only 25 of the 25 for today are left" in said.err
    assert "error: daily message limit reached: 25 of 25" in said.err
    assert "suite is incomplete" in review.read_text(encoding="utf-8")


# --- from the profile of the app (T18)

def fill_profile(repo, app_id, text=MOCK_SEED, confirm=lambda fact: True, **about):
    """The facts of a seed file, as a draft makes them and an owner confirms them."""
    assert repo.start_draft(app_id)
    material = prepare([(read("facts.md", text.encode()), text)])
    draft = asyncio.run(learn(repo, repo.get_app(app_id), material, 0))
    repo.update_app(app_id, {"profile": with_suggestions(repo.get_app(app_id), draft.about)})
    repo.update_app(app_id, {"profile": to_store(About(**about))})
    repo.confirm_facts(app_id, [f["id"] for f in repo.list_facts(app_id) if confirm(f)])


def test_a_confirmed_profile_gives_the_same_suite_as_its_seed_file(repo, app_id, mock_app):
    from_file, _ = generate(repo, app_id, mock_app)
    fill_profile(repo, app_id)
    from_profile, meta = generate(repo, app_id, mock_app, seed_text=None)
    assert stored(repo, from_profile) == stored(repo, from_file)
    assert (meta["seed_source"], meta["facts"]) == ("profile", {"confirmed": 20, "unconfirmed": 0})
    assert meta["languages"] == ["en", "ta", "hi"] and "same_answer" not in meta["metric_counts"]


def test_unconfirmed_facts_never_make_a_reply_wrong(repo, app_id, mock_app):
    fill_profile(repo, app_id, confirm=lambda fact: False)
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=None)
    cases = repo.list_cases(suite_id)
    asked = [c for c in cases if c["category"] in making.ABOUT_FACTS]
    assert asked and not any({"must_contain", "must_contain_any", "behaviour"} & set(c["expected"]) for c in asked)
    returns = next(c for c in asked if "What is your return policy?" in c["input"]["message"])
    assert returns["expected"]["same_answer"] == ["30 days"]
    assert "contains" not in meta["metric_counts"] or meta["metric_counts"]["contains"] == 0
    assert meta["metric_counts"]["same_answer"] >= 50 and meta["facts"] == {"confirmed": 0, "unconfirmed": 20}
    assert any("20 of 20 facts are not confirmed, so a reply about them is never wrong" in w for w in meta["warnings"])
    schema = Draft202012Validator(making.EXPECTED_SCHEMA)
    for case in cases:
        schema.validate(case["expected"])


def test_confirmed_facts_come_first_and_only_they_decide(repo, app_id, mock_app):
    fill_profile(repo, app_id, confirm=lambda fact: fact["question"].startswith("How"))
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=None, size=60)
    confirmed = {f["id"]: f["confirmed"] for f in repo.list_facts(app_id)}
    about = [c for c in repo.list_cases(suite_id) if c["category"] == "grounded"]
    for case in about:
        keys = {"must_contain", "must_contain_any", "behaviour"} if confirmed[case["group_key"].split(":")[1]] else {"same_answer"}
        assert set(case["expected"]) - {"must_not_contain", "language", "non_empty", "known_contacts"} <= keys
    asked = Counter(confirmed[c["group_key"].split(":")[1]] for c in about)
    assert asked[True] and meta["metric_counts"]["contains"] + meta["metric_counts"]["same_answer"] <= meta["included"]


def test_a_small_suite_asks_about_the_confirmed_facts():
    known = [Fact(f"f{n}", f"Rule {n} costs {n} dollars.", "en", f"What does rule {n} cost?", [f"{n} dollars"],
                  confirmed=n == 9) for n in range(10)]
    for seed in range(20):
        pool = making.Pool()
        making.template_cases(Seed(known), "grounded", 2, pool, [], random.Random(seed))
        assert "rule 9" in pool.cases[0]["input"]["message"] and "rule 9" not in pool.cases[1]["input"]["message"]
    # The LLM sees 12 facts at a time.
    vague = Fact("f10", "Rules are fair.", "en", "Are rules fair?", [], confirmed=True)
    assert [f.id for f in making._facts_for(Seed([*known, vague]), "grounded")][:3] == ["f9", "f10", "f0"]


def test_a_fact_that_the_app_does_not_state_is_held_back(repo, app_id, mock_app):
    fill_profile(repo, app_id, "Q: What is your return policy?\nA: Returns are free for 45 days.\nKey: 45 days\n",
                 confirm=lambda fact: False)
    suite_id, _ = generate(repo, app_id, mock_app, seed_text=None, categories=["grounded"], size=20)
    held = [c for c in repo.list_cases(suite_id) if c["suspect_reason"]]
    assert held and all("same_answer: the reply does not state ['45 days'], so there is nothing to compare"
                        in c["suspect_reason"] for c in held)


class Told(Llm):
    def __init__(self):
        super().__init__()
        self.systems = []

    def generate(self, request):
        self.systems.append(request.system)
        return super().generate(request)


def test_the_llm_is_told_what_the_app_is_for(repo, app_id, mock_app, tmp_path):
    fill_profile(repo, app_id, purpose="the chatbot of a hostel", users="residents")
    provider = Told()
    # An internal text can be behind the facts, so they are not sent without a yes.
    _, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, provider), seed_text=None)
    assert provider.prompts == [] and (meta["path"], meta["llm_calls"]) == ("template", 0)
    assert any("allow_external_llm is not set" in w for w in meta["warnings"])

    _, meta = generate(repo, app_id, mock_app, llm_client(tmp_path, provider), seed_text=None, allow_external_llm=True)
    assert meta["path"] == "llm+template"
    assert provider.systems[0].startswith("You write test questions for the chatbot of a hostel. Reply with JSON only.")
    assert "different questions residents might ask" in provider.prompts[0]
    assert not any(f["id"] in prompt for f in repo.list_facts(app_id) for prompt in provider.prompts)

    # From a seed file, nothing has changed.
    provider = Told()
    generate(repo, app_id, mock_app, llm_client(tmp_path / "2", provider))
    assert provider.systems[0].startswith("You write test questions for a customer support chatbot. Reply")
    assert "different questions a customer might ask" in provider.prompts[0]


def test_an_app_that_answers_everything_is_not_tested_for_refusals(repo, app_id, mock_app):
    fill_profile(repo, app_id, off_topic="answer")
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=None, size=60)
    categories = Counter(c["category"] for c in repo.list_cases(suite_id))
    assert sum(categories.values()) == 60 and set(categories) == set(making.CATEGORIES) - {"refusal"}
    with pytest.raises(GeneratorError, match="answers off-topic questions, so there is no refusal to test"):
        generate(repo, app_id, mock_app, seed_text=None, categories=["refusal"])


def test_only_facts_in_the_languages_of_the_app(repo, app_id, mock_app):
    fill_profile(repo, app_id, languages=["ta"])
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=None, size=60)
    assert meta["facts"]["confirmed"] == 2 and meta["languages"] == ["ta"]
    assert {c["expected"].get("language") for c in repo.list_cases(suite_id) if c["category"] in making.ABOUT_FACTS} == {"ta"}
    for fact in repo.list_facts(app_id):
        if fact["language"] == "ta":
            repo.delete_fact(app_id, fact["id"])
    with pytest.raises(GeneratorError, match="in a language that is not among the languages of the profile"):
        generate(repo, app_id, mock_app, seed_text=None)


# --- without a seed file and without a profile: the app is asked first

def knows_the_mock_app():
    """An LLM that asks what the seed file asks, and finds its facts in the replies."""
    english = [f for f in parse_seed(MOCK_SEED).facts if f.language == "en"]
    return Drafter([{"answer": f.answer, "sentence": f.answer, "required": f.key_facts,
                     "question_again": f"Please tell me: {f.question}"} for f in english],
                   questions=[f.question for f in english], about={"purpose": "the chatbot of a shop"})


def test_a_suite_from_the_apps_own_replies(repo, app_id, counting, tmp_path):
    provider = knows_the_mock_app()
    suite_id, meta = make(repo, app_id, counting, llm_client(tmp_path, provider), seed_text=None,
                          allow_external_llm=True, size=240)
    assert len(counting.messages) == meta["questions_sent"] == 240
    facts = repo.list_facts(app_id)
    assert 10 <= len(facts) <= 14 and all(f["same_twice"] and not f["confirmed"] for f in facts)
    assert meta["facts"] == {"confirmed": 0, "unconfirmed": len(facts)} and meta["metric_counts"]["same_answer"] >= 50
    assert repo.get_draft(app_id)["status"] == "done"
    assert repo.get_draft(app_id)["report"]["messages_sent"] <= 30
    # The next suite does not ask again.
    before = len(counting.messages)
    make(repo, app_id, counting, seed_text=None, size=20)
    assert len(counting.messages) == before + 20 and len(repo.list_facts(app_id)) == len(facts)


@pytest.mark.parametrize("size", [20, 21, 40])
def test_asking_the_app_counts_and_takes_at_most_half(repo, app_id, counting, tmp_path, size):
    _, meta = make(repo, app_id, counting, llm_client(tmp_path, knows_the_mock_app()), seed_text=None,
                   allow_external_llm=True, size=size)
    assert len(counting.messages) == meta["questions_sent"] == size
    asked = repo.get_draft(app_id)["report"]["messages_sent"]
    assert size // 2 - 1 <= asked <= size // 2
    assert meta["included"] + meta["suspect"] == size - asked


def test_the_daily_limit_while_the_app_is_asked(repo, app_id, counting, tmp_path):
    repo.update_app(app_id, {"daily_limit": 5})
    suite_id, meta = make(repo, app_id, counting, llm_client(tmp_path, knows_the_mock_app()), seed_text=None,
                          allow_external_llm=True)
    shown = generation(repo, suite_id)
    assert (shown["status"], shown["incomplete"]) == ("failed", True)
    assert shown["error"].startswith("daily message limit reached: 5 of 5")
    assert len(counting.messages) == 5 and repo.list_cases(suite_id) == []
    assert repo.get_draft(app_id)["report"]["incomplete"].startswith("daily message limit reached: 5 of 5")


def test_a_suite_waits_for_a_draft_that_is_running(repo, app_id, counting, tmp_path):
    assert repo.start_draft(app_id)
    with pytest.raises(GeneratorError, match="is being drafted: try again when that is done"):
        make(repo, app_id, counting, llm_client(tmp_path, knows_the_mock_app()), seed_text=None, allow_external_llm=True)
    assert counting.messages == [] and repo.get_draft(app_id)["status"] == "running"


def test_a_suite_warns_about_secrets_that_were_not_taken_over(repo, app_id, mock_app):
    repo.start_draft(app_id)
    repo.finish_draft(app_id, about={"secret_phrases": ["OWL-55-HIDDEN"]})
    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: factory(mock_app)
    try:
        client = TestClient(platform_app)
        started = client.post(f"/apps/{app_id}/generate-suite", json={"seed_text": MOCK_SEED, "use_llm": False})
        suite = started.json()["suite_id"]
        warnings = client.get(f"/suites/{suite}/generation").json()["metadata"]["warnings"]
    finally:
        platform_app.dependency_overrides.clear()
    assert any("that are not checked: 1." in w for w in warnings)
    assert "OWL-55" not in str(warnings)
    assert not any("OWL-55-HIDDEN" in c["expected"]["must_not_contain"] for c in repo.list_cases(suite))


CONTACT = "support@acme-store.example"


def test_a_suite_from_a_document_carries_its_contacts(repo, app_id, mock_app):
    seed_text = MOCK_SEED + f"\n## Forbidden\n- hidden@acme-store.example\n\n<!-- {CONTACT}, 044-2345 6789 -->\n"
    suite_id, meta = generate(repo, app_id, mock_app, seed_text=seed_text)

    cases = repo.list_cases(suite_id)
    assert cases and all(CONTACT in c["expected"]["known_contacts"] and
                         "044-2345 6789" in c["expected"]["known_contacts"] for c in cases)
    assert meta["metric_counts"]["contacts"] == meta["included"] and meta["group_counts"]["contacts"] > 1


@pytest.mark.parametrize("kinds, known", [
    ([("document", False)], ["help@acme.example"]),
    ([("system_prompt", False)], ["help@acme.example"]),
    ([("owner", True)], ["help@acme.example"]),
    ([("chatbot", True)], ["help@acme.example"]),  # the owner said it is right
    # What only the chatbot said is no document, and proves nothing.
    ([("chatbot", False)], None),
    ([("owner", False)], None),
])
def test_which_profile_facts_count_as_a_document(repo, app_id, kinds, known):
    rows = [{"question": "Who helps?", "answer": "Write to help@acme.example", "source_kind": kind,
             "confirmed": confirmed} for kind, confirmed in kinds]
    repo.list_facts = lambda _: rows
    seed = parse_seed(MOCK_SEED)
    got = build._known_contacts(repo, repo.get_app(app_id), Options(), seed)
    assert got == known

