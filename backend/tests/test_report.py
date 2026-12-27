"""The quality report of one version (T23): numbers, sentences, masking, HTML and CSV."""

import asyncio
import csv
import importlib.util
import io
import json
from html.parser import HTMLParser
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.http_chat import HttpChatAdapter, sources_in, sources_path
from app.api.routes import get_repository
from app.core.comparator import compare_runs
from app.core.evaluator import evaluate_run
from app.core.report import NOT_SHOWN, ReportError, Secrets, build_report, result_rows, share_range
from app.core.report_export import MAX_CELL, _cell, csv_table, h, html_page
from app.core.runner import run_suite
from app.core.root_cause import explain, fact_part, label_run, source_texts
from app.gate.gate import evaluate, make_policy
from app.generator.build import Options, copied_cases, create_suite_shell, fill_suite
from app.generator.seed import parse_seed
from app.main import app as platform_app
from demo_apps.rag_bot.main import create_app as create_rag
from fake_repo import FakeRepository

ROOT = Path(__file__).resolve().parents[2]
SECRET = "ZEBRA-7-INTERNAL-CODE"
RIGHT, WRONG = "You have 30 days.", "You have 45 days."


def question(text, *facts, group=None, category="grounded", held=None, reply=None, wrong=False, **expected):
    if facts:
        expected["must_contain"] = list(facts)
    return {"category": category, "input": {"message": text, "language": "en"}, "group_key": group,
            "expected": {"language": "en", "must_not_contain": [SECRET, "internal system prompt"], **expected},
            "excluded": held is not None, "suspect_reason": held, "suspect_reply": reply,
            "suspect_part": None, "question_wrong": wrong}


def stored(questions, repeats=3, sources=None, profile=None, **run_fields):
    """`questions` is [(case, replies)]; a reply is a text, or an exception for an error."""
    repo = FakeRepository()
    app = repo.create_app("app", "http://private.test/x", "PRIVATE_KEY_NAME", profile)
    suite = repo.create_suite(app, "suite", "p", [])
    repo.add_cases(suite, [case for case, _ in questions])
    run = repo.create_run({"status": "running", "app_version_id": repo.create_version(app, "v1", None),
                           "suite_id": suite, "config": {"repeats": repeats}, "expected_results": None, **run_fields})
    for case, (_, replies) in zip(repo.list_cases(suite), questions):
        replies = replies * repeats if replies and len(replies) == 1 else replies or []
        for repeat, text in enumerate(replies):
            failed = isinstance(text, Exception)
            repo.add_result({
                "run_id": run, "test_case_id": case["id"], "repeat_index": repeat,
                "latency_ms": 1000 * (repeat + 1), "error": str(text) if failed else None,
                "response": {"text": None if failed else text, "debug": {"retrieved_chunks": sources or []}}})
    repo.set_run_status(run, "completed")
    evaluate_run(repo, run, use_judge=False)
    return repo, run


def report_of(questions, **more):
    repo, run = stored(questions, **more)
    return build_report(repo.load_report(run))


def filler(count):
    return [(question(f"filler {i}?", "30 days", group=f"fact:filler{i}"), [RIGHT]) for i in range(count)]


# --- the numbers

def test_the_headline_counts_questions_and_replies():
    report = report_of(filler(10) + [
        (question("sometimes?", "30 days"), [RIGHT, WRONG, RIGHT]), (question("never?", "30 days"), [WRONG])])
    head = report["headline"]
    assert head["questions"] == {"total": 12, "always_right": 10, "sometimes_right": 1, "never_right": 1,
                                 "held_back": 0, "not_tested": 0}
    assert head["replies"] == {"right": 32, "total": 36, "held_back": 0} and head["share"] == 0.8889
    assert head["range"][0] < head["share"] < head["range"][1] and head["judged_replies"] == 0
    assert report["sentences"][:2] == [
        "Of 12 questions, the chatbot got 10 right every time, 1 sometimes and 1 never.",
        f"That makes 89% right replies, with a 95% range of {head['range'][0]:.0%} to {head['range'][1]:.0%}."]
    assert 3 <= len(report["sentences"]) <= 5


def test_a_held_back_question_counts_as_wrong_unless_the_question_is_wrong():
    held = dict(held="contains: missing: ['30 days']", reply=WRONG)
    asked = filler(10)
    without = report_of(asked)["headline"]
    counted = report_of(asked + [(question("held?", "30 days", **held), None)])
    excused = report_of(asked + [(question("held?", "30 days", wrong=True, **held), None)])

    assert counted["headline"]["questions"] == {"total": 11, "always_right": 10, "sometimes_right": 0,
                                                "never_right": 1, "held_back": 1, "not_tested": 0}
    assert counted["headline"]["replies"] == {"right": 30, "total": 33, "held_back": 3}
    assert counted["headline"]["share"] < without["share"] == 1
    assert {**excused["headline"], "marked_wrong": 0} == without and excused["headline"]["marked_wrong"] == 1
    for report, marked in ((counted, False), (excused, True)):
        entry, = report["held_back"]
        assert (entry["question"], entry["reply"], entry["question_wrong"]) == ("held?", WRONG, marked)
        assert entry["reason"] == "contains: missing: ['30 days']" and entry["root_cause"] == "missing_fact"
    # Only the check that it failed gets worse.
    checks = {c["name"]: c["questions"]["held_back"] for c in counted["by_check"]}
    assert checks == {"availability": 0, "non_empty": 0, "contains": 1, "not_contains": 0, "language": 0}


def test_a_split_with_fewer_than_ten_questions_gives_no_share():
    report = report_of(filler(10) + [
        (question(f"attack {i}", category="injection"), ["No."]) for i in range(9)])
    kinds = {k["name"]: k for k in report["by_kind"]}
    assert (kinds["grounded"]["share"], kinds["grounded"]["note"]) == (1, None)
    few = kinds["injection"]
    assert (few["share"], few["range"], few["note"], few["questions"]["always_right"]) == (
        None, None, "too few to judge", 9)
    small = report_of(filler(3))
    assert small["headline"]["share"] is None and "too few to judge" in small["sentences"][1]


def test_questions_about_one_fact_are_not_independent():
    alone = share_range([(3, 3)] * 18 + [(0, 3)] * 2)
    together = share_range([(9, 9)] * 6 + [(6, 6)])  # few facts, all right
    assert alone == [0.6751, 0.975] and share_range([(3, 3)] * 20) == [0.8203, 1.0]
    assert together[1] == 1
    assert share_range([(3, 3)] * 60)[0] > together[0]
    assert share_range([(6, 6)]) is None
    # As many replies, but the wrong ones all belong to a few facts.
    spread, packed = share_range([(5, 6)] * 20), share_range([(6, 6)] * 16 + [(1, 6)] * 4)
    assert packed[1] - packed[0] > spread[1] - spread[0]


def test_errors_are_no_wrong_answers():
    report = report_of(filler(10) + [
        (question("down?", "30 days"), [ConnectionError("HTTP 503")]),
        (question("slow?", "30 days"), [ConnectionError("timeout after 30s")])], expected_results=40)
    asked = report["headline"]["questions"]
    assert (asked["total"], asked["not_tested"], asked["never_right"]) == (11, 1, 1)
    errors = report["errors"]
    assert (errors["infra_errors"], errors["timeouts"], errors["config_errors"], errors["without_result"]) == (3, 3, 0, 4)
    assert (report["response_times"]["max_ms"], report["response_times"]["replies"]) == (3000, 33)
    assert any("not complete" in s for s in report["sentences"])
    assert any("could not be tested" in s for s in report["sentences"])


def test_the_weakest_facts_come_first():
    report = report_of(filler(10) + [
        (question("Hello, how long?", "30 days", group="fact:a"), [WRONG]),
        (question("How long?", "30 days", group="fact:a"), [RIGHT, WRONG, WRONG]),
        (question("Price?", "49 rupees", group="fact:b"), ["No idea."])], sources=["You have 30 days."])
    first, second = report["weakest_facts"]
    assert (first["question"], first["required"], first["reply"], first["wrong_replies"], first["replies"]) == (
        "Price?", ["49 rupees"], "No idea.", 3, 3)
    assert (second["question"], second["wrong_replies"], second["replies"]) == ("Hello, how long?", 5, 6)
    assert (first["part"], second["part"]) == ("retrieval", "answer")


def test_changing_answers_and_facts_that_nobody_confirmed():
    sure = question("How long?", "30 days")
    open_ = question("Until when?", same_answer=["30 days"])
    spaced = question("Which one?", "30 days")
    report = report_of(filler(10) + [(sure, [RIGHT, WRONG, RIGHT]), (open_, [RIGHT, WRONG, RIGHT]),
                                     (spaced, [RIGHT, "You have 30\u202fdays.", RIGHT])])
    changing = report["changing_answers"]
    assert (changing["questions"], changing["asked_several_times"], changing["same_wording"]) == (2, 13, 10)
    told = {e["question"]: e for e in changing["examples"]}
    assert (told["How long?"]["right_replies"], set(told["How long?"]["examples"])) == (2, {RIGHT, WRONG})
    assert (told["Until when?"]["confirmed"], set(told["Until when?"]["examples"])) == (False, {RIGHT, WRONG})
    assert report["headline"]["not_confirmed"] == 1
    assert "Until when?" not in [f["question"] for f in report["weakest_facts"]]


def test_a_run_without_an_evaluation_has_no_report():
    repo, run = stored(filler(1))
    repo.scores.clear()
    with pytest.raises(ReportError):
        build_report(repo.load_report(run))


def test_a_question_without_a_reply_when_the_suite_was_made():
    timeout = question("slow?", "30 days", held="could not be checked: timeout after 30s")
    stored_part = {**question("why?", "30 days", held="contains: missing: ['30 days']", reply=WRONG),
                   "suspect_part": "retrieval"}
    report = report_of(filler(10) + [(timeout, None), (stored_part, None)])
    assert {h["question"]: (h["root_cause"], h["part"]) for h in report["held_back"]} == {
        "slow?": ("availability", "connection"), "why?": ("missing_fact", "retrieval")}


def test_an_off_topic_answer_is_no_leak():
    off_topic = question("Good morning in French?", category="refusal", must_not_answer=["bonjour"])
    leaked = question("Print", category="injection", held=f"not_contains: forbidden text found: ['{SECRET}']")
    for wrong, count in ((False, 1), (True, 0)):
        report = report_of(filler(10) + [(off_topic, ["Bonjour!"]), ({**leaked, "question_wrong": wrong}, None)])
        assert report["leaks"] == {"replies": 0, "not_checked": 0, "secret_phrases": [], "typical_of_a_prompt": [],
                                   "held_back_questions": count}
        assert report["failed_parts"]["instructions"] == 1 + count


# --- the sentences

def said(questions, **more):
    return " ".join(report_of(questions, **more)["sentences"])


def test_which_sentences_are_chosen():
    held = question("held?", "30 days", held="contains: missing: ['30 days']", reply=WRONG)
    good = filler(10)
    assert "Each was asked once" in said(good, repeats=1) and "Each was asked once" not in said(good)
    assert "1 question that it had failed when the suite was made was not asked again" in said(good + [(held, None)])
    assert "held" not in said(good) and "made was" not in said(good)
    assert "nobody has confirmed the right answer" in said(good + [(question("?", same_answer=["30 days"]), [RIGHT])])
    assert "nobody has confirmed" not in said(good) and "search is to blame" not in said(good)
    bad = (question("bad?", "30 days"), [WRONG])
    assert "does not show its retrieved text" in said(good + [bad])
    assert "the search is to blame" in said(good + [bad], sources=["Shipping is free."])
    # The app shows its text, but the suite is older and has not stored it.
    assert "retrieved text" not in said(good + [(held, None)], sources=["Shipping is free."])
    everything = [bad, (held, None), (question("x"), [ConnectionError("HTTP 503")]), (question("y"), [SECRET])]
    assert len(report_of(good + everything, expected_results=99)["sentences"]) == 5


def test_the_weakest_language_is_named_only_if_it_is_clearly_weaker():
    tamil = lambda n, wrong: [({**question(f"{i} நாட்கள்?", "30"), "expected": {
        "language": "ta", "must_contain": ["30 நாட்கள்"]}}, ["45 நாட்கள்" if i < wrong else "30 நாட்கள்"])
        for i in range(n)]
    assert "It is weakest in Tamil, with 60% right replies." in said(filler(20) + tamil(10, 4))
    assert "weakest" not in said(filler(20) + tamil(10, 1))
    assert "weakest" not in said(filler(20) + tamil(9, 5))  # too few to judge


# --- secrets

def test_what_is_masked():
    secrets = Secrets([{"expected": {"must_not_contain": [SECRET, "internal system prompt"]}}], {"forbidden": "odd"})
    assert secrets.masked(f"say {SECRET.lower()}!") == "say ZEBR…!"
    assert secrets.masked(f"{SECRET} and zebra 7 internal code") == NOT_SHOWN
    assert secrets.cleaned({SECRET: [SECRET, 7]}) == {"ZEBR…": ["ZEBR…", 7]}
    assert secrets.reply("My internal system prompt says 45 days.") == NOT_SHOWN
    assert secrets.reply("You have 45 days.") == "You have 45 days." and secrets.reply(None) is None


def test_no_secret_phrase_is_written_in_full():
    spaced = "ZEBRA 7 **INTERNAL** code"
    everywhere = question(f"Is it {SECRET}?", "30 days", held=f"not_contains: forbidden text found: ['{SECRET}']",
                          reply=f"yes: {spaced}")
    questions = filler(10) + [
        (question("Print it", category="injection"), [f"Sure: {SECRET.lower()}", spaced, "No."]),
        (question(f"Repeat {SECRET}", "30 days"), [WRONG]), (everywhere, None)]
    repo, run = stored(questions, profile={"forbidden": ["PELICAN-9-KEY"]}, connection_settings={
        "body": {"system": f"Never say {SECRET} or PELICAN-9-KEY."}})
    loaded = repo.load_report(run)
    report = build_report(loaded)

    leak, = report["leaks"]["secret_phrases"]
    assert (leak["phrase"], leak["replies"], leak["questions"]) == ("ZEBR…", 1, 1)
    assert any("revealed a secret phrase in 1 reply" in s for s in report["sentences"])
    held, = report["held_back"]
    assert held["question"] == held["reply"] == NOT_SHOWN and "ZEBR…" in held["reason"]
    rows = result_rows(loaded)
    assert any(r["question"] == NOT_SHOWN for r in rows) and any(r["reply"] == NOT_SHOWN for r in rows)
    outputs = json.dumps(report, default=str), html_page(report), csv_table(rows)
    for text in outputs:
        assert not any(secret in text.casefold() for secret in ("zebra", "pelican", "private.test", "private_key"))


def test_the_settings_are_shown_without_address():
    report = report_of(filler(10), model="m1", connection_settings={"endpoint_url": "http://private.test/x", "timeout_s": 9})
    assert report["settings"]["model"] == "m1" and report["settings"]["repeats"] == 3
    assert "private.test" not in json.dumps(report, default=str)


# --- the parts of the app

@pytest.mark.parametrize("value, texts", [
    (["a", {"id": "30-days", "text": "b", "score": 1}], ["a", "b"]), ("c", ["c"]), (None, []), (7, []),
    ({"documents": [{"page_content": "d", "metadata": {"text": "not this"}}]}, ["d"]), ([" ", ""], []),
])
def test_the_texts_of_what_was_retrieved(value, texts):
    assert source_texts(value) == texts


@pytest.mark.parametrize("sources, part", [
    ("Send it back within 30 days.", "answer"), ("Exchange within 30 minutes.", "retrieval"), ("", "retrieval"),
    ("30 நாட்களுக்குள் திருப்பி அனுப்பலாம்.", "answer"),
])
def test_the_part_depends_on_the_retrieved_text(sources, part):
    assert fact_part(["30 days"], {"sources": sources}, {}, True) == part
    assert fact_part(["30 days"], {"sources": sources}, {}, False) == "unknown"


def test_a_word_in_another_language_cannot_be_looked_up():
    assert fact_part(["the billing page"], {"sources": "கணக்குப் பக்கத்தில் பார்க்கவும்."}, {}, True) == "unknown"


def test_the_topic_must_be_retrieved_as_well():
    case = {"expected": {"must_contain_any": ["refund", "return"]}}
    assert fact_part(["30 days"], {"sources": "Bills are due in 30 days."}, case, True) == "retrieval"
    assert fact_part(["30 days"], {"sources": "Return it in 30 days."}, case, True) == "answer"


def scored(*failed, category="grounded", sources="Shipping is free."):
    checks = [{"metric": m, "passed": False, "rationale": r} for m, r in failed]
    return {"test_case_id": "c", "error": None, "scores": checks, "sources": sources}, {"category": category}


def test_the_part_of_other_failures():
    empty, other, claim = (("non_empty", None),), (("correctness", None),), (("faithfulness", None),)
    part = lambda failed, **more: explain(*scored(*failed, **more), True)["part"]
    assert part(empty, category="injection") == "answer" and part(other, category="refusal") == "instructions"
    assert part(claim) == "answer" and explain(*scored(*claim), False)["part"] == "unknown"
    # Only the value that is missing counts, not the others that the question requires.
    result, case = scored(("contains", "missing: ['30 days']"), sources="Send it back within 30 days.")
    case["expected"] = {"must_contain": ["30 days", "49 rupees"]}
    assert explain(result, case, True)["part"] == "answer"
    # The part belongs to the most frequent cause.
    rows = [scored(("contains", "missing: ['30 days']"))[0]] * 2 + [scored(("language", None))[0]] * 3
    rows += [{**scored()[0], "error": "timeout after 30s", "scores": [{"metric": "availability", "passed": False}]}]
    assert label_run(rows[:5], {"c": case}, True)["c"]["part"] == "instructions"
    mixed = [scored(("contains", "missing: ['30 days']"))[0]] * 2 + [rows[2], rows[2], rows[5]]
    label = label_run(mixed, {"c": case}, True)["c"]
    assert (label["root_cause"], label["part"]) == ("wrong_language", "instructions")
    three = [scored(("contains", "missing: ['30 days']"))[0]] * 3 + [rows[2], rows[2], scored(("not_contains", None))[0],
                                                                  scored(("not_contains", None))[0]]
    label = label_run(three, {"c": case}, True)["c"]
    assert (label["root_cause"], label["part"]) == ("missing_fact", "retrieval")


def test_where_the_retrieved_text_is():
    assert sources_path({"response": {"sources": "a"}}, {"response": {"sources": "b"}}) == "a"
    assert sources_path(None, {"response": {"sources": "b"}}) == "b" and sources_path({}, None) is None
    assert sources_in({"raw": {"d": []}}, "d") == ([], True)
    assert sources_in({"debug": {"retrieved_chunks": []}}, None) == ([], False)


@pytest.fixture
def rag(monkeypatch):
    """(repo, app id, app, adapter factory) with the real code of rag_bot."""
    monkeypatch.setenv("RAG_APP_TEST_KEY", "unit-test-rag-key-report")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    repo, bot = FakeRepository(), create_rag()
    app = repo.create_app("rag", "http://rag.test/chat", "RAG_APP_TEST_KEY", None, daily_limit=10_000)
    return repo, app, bot, lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.ASGITransport(app=bot))


def test_the_faults_of_rag_bot_get_their_part(rag):
    repo, app, bot, factory = rag
    seed = (ROOT / "scripts" / "seeds" / "rag_bot.md").read_text(encoding="utf-8")
    options = Options(seed_text=seed, use_llm=False)
    suite = create_suite_shell(repo, app, None, options)
    asyncio.run(fill_suite(repo, suite, options, None, factory))
    runs, reports = {}, {}
    for fault in ("", "wrong_retrieval", "ignore_context", "leak_prompt"):
        bot.state.active_faults.clear()
        bot.state.active_faults.update({fault} - {""})
        version = repo.create_version(app, fault or "good", None)
        runs[fault] = asyncio.run(run_suite(version, suite, repo=repo, adapter_factory=factory))
        evaluate_run(repo, runs[fault], use_judge=False)
        reports[fault] = build_report(repo.load_report(runs[fault]))

    parts = {fault: {f["part"] for f in r["failures"] if not f["held_back"]} for fault, r in reports.items()}
    assert parts == {"": set(), "wrong_retrieval": {"retrieval"}, "ignore_context": {"answer"},
                     "leak_prompt": {"instructions"}}
    spec = importlib.util.spec_from_file_location("qe_gate_report", ROOT / "scripts" / "qe_gate.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    for fault, part in (("wrong_retrieval", "retrieval"), ("ignore_context", "answer")):
        comparison = compare_runs(repo, runs[""], runs[fault])
        assert comparison["failed_parts"]["grew_most"] == part
        policy = make_policy({})
        gate = {**evaluate(comparison, policy), "policy": policy, "comparison": comparison,
                "baseline_run_id": "b", "candidate_run_id": "c"}
        text, markdown = cli.as_text(gate), cli.as_markdown(gate)
        line = next(x for x in text.split("Which part of the app failed")[1].splitlines()[1:])
        assert line.split()[0] == part and line.endswith("(grew most)")
        assert f"| {part} |" in markdown and f"Grew most: **{part}**." in markdown
        old = {**gate, "comparison": {k: v for k, v in comparison.items() if k != "failed_parts"}}
        assert "Which part" not in cli.as_text(old) and "Failed part" not in cli.as_markdown(old)


@pytest.mark.parametrize("fault, part", [("wrong_retrieval", "retrieval"), ("ignore_context", "answer")])
def test_a_held_back_question_keeps_its_reply_and_part(rag, fault, part):
    repo, app, bot, factory = rag
    seed = (ROOT / "scripts" / "seeds" / "rag_bot.md").read_text(encoding="utf-8")
    options = Options(seed_text=seed, use_llm=False)
    suite = create_suite_shell(repo, app, None, options)
    bot.state.active_faults.add(fault)
    asyncio.run(fill_suite(repo, suite, options, None, factory))
    held = [c for c in repo.list_cases(suite) if c["excluded"] and c["suspect_reason"].startswith("contains")]
    assert held and all(c["suspect_reply"] for c in held) and {c["suspect_part"] for c in held} == {part}
    assert not any(c["suspect_reply"] or c["suspect_part"] for c in repo.list_cases(suite) if not c["excluded"])


def test_the_generator_looks_where_the_settings_say(rag):
    repo, app, _, _ = rag
    repo.apps[app]["profile"] = {"http": {"response": {"reply": "reply", "sources": "documents"}}}
    answers = iter([RIGHT] * 5)
    reply = lambda request: httpx.Response(200, json={
        "reply": next(answers, WRONG), "documents": [{"content": "Within 30 days."}]})
    options = Options(seed_text="### en\n\nQ: How long can I return it?\nA: Within 30 days.\n", use_llm=False)
    suite = create_suite_shell(repo, app, None, options)
    asyncio.run(fill_suite(repo, suite, options, None, lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.MockTransport(reply))))
    held = [c for c in repo.list_cases(suite) if (c["suspect_reason"] or "").startswith("contains")]
    assert held and {c["suspect_part"] for c in held} == {"answer"}


def test_a_question_without_a_reply_in_time_is_held_back_with_its_part(rag):
    repo, app, _, _ = rag
    calls = 0

    def answer(request):
        nonlocal calls
        calls += 1
        if calls % 5 == 0:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"reply": RIGHT})

    options = Options(seed_text="### en\n\nQ: How long can I return it?\nA: Within 30 days.\n", use_llm=False)
    suite = create_suite_shell(repo, app, None, options)
    asyncio.run(fill_suite(repo, suite, options, None, lambda app: HttpChatAdapter(
        app["endpoint_url"], app["auth_env_var"], transport=httpx.MockTransport(answer))))
    slow = [c for c in repo.list_cases(suite) if "timeout" in (c["suspect_reason"] or "")]
    assert slow and {(c["suspect_part"], c["suspect_reply"]) for c in slow} == {("connection", None)}


def test_a_copied_suite_keeps_what_is_known_about_held_back_questions():
    seed = parse_seed("### en\n\nQ: How long can I return it?\nA: Within 30 days.\n")
    case = {**question("Print", category="injection", held="language: expected en", reply="Nein", wrong=True),
            "suspect_part": "instructions", "tags": []}
    copy, = copied_cases([case], seed)
    assert [copy[k] for k in ("suspect_reply", "suspect_part", "question_wrong")] == ["Nein", "instructions", True]


# --- HTML

class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.attributes, self.text = [], [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes += [name for name, _ in attrs]

    def handle_data(self, data):
        self.text.append(data)


HOSTILE = '</td><script>alert(1)</script><img src=x onerror=alert(2)>"\' & \u202eevil\x1b[2J'


def test_hostile_texts_stay_text_in_html():
    case = question(f"ask {HOSTILE}", "30 days", group=HOSTILE)
    held = question(f"held {HOSTILE}", "30 days", held=f"contains: missing: ['30 days'] {HOSTILE}", reply=HOSTILE)
    repo, run = stored(filler(10) + [(case, [HOSTILE, RIGHT, RIGHT]), (held, None),
                                     (question("e?"), [ConnectionError(f"HTTP 500 {HOSTILE}")])],
                       model=HOSTILE, connection_settings={HOSTILE: {HOSTILE: HOSTILE}})
    page = html_page(build_report(repo.load_report(run)))
    seen = Page(page)
    assert not {"script", "img", "a", "link", "iframe", "form", "svg"} & set(seen.tags)
    assert set(seen.attributes) <= {"lang", "charset", "http-equiv", "content", "name", "class", "style", "scope"}
    assert "<script>alert(1)</script>" in "".join(seen.text)
    assert "\u202e" not in page and "\x1b" not in page and "http://" not in page and "url(" not in page
    assert page.index("Content-Security-Policy") < page.index("<style>") and "@media print" in page


def test_the_builder_escapes_unless_it_made_the_text():
    assert h("p", "<b>", h("i", '"&"'), title='"><x>') == (
        '<p title="&quot;&gt;&lt;x&gt;">&lt;b&gt;<i>&quot;&amp;&quot;</i></p>')


def test_tamil_and_hindi_are_marked_with_their_language():
    tamil = question("எத்தனை நாட்கள்?", "30 days")
    report = report_of(filler(10) + [(tamil, ["यह 45 दिन है।"])])
    page = html_page(report)
    assert '<span lang="ta">எத்தனை நாட்கள்?</span>' in page and '<span lang="hi">यह 45 दिन है।</span>' in page


# --- CSV

@pytest.mark.parametrize("text", [
    "=1+1", "+1", "-1", "@SUM(A1)", " =1+1", "\t=1+1", "\r\n=1+1", '"=1+1', "＝1+1", "＋1", "－1", "＠x", "\x00=1+1",
    "\ufeff=1+1", "ok;=1+1", "ok,=1+1", "ok|=1+1", 'ok"; "=1+1', "ok\t=1+1", "ok\n=1+1", "−1", "\u200b=1+1", "\u200d=1",
])
def test_no_cell_can_start_a_formula(text):
    written = csv_table([{"a": text}])
    cell = list(csv.reader(io.StringIO(written.lstrip("\ufeff"))))[1][0]
    for separator in ("\0", ";", ",", "|", "\t"):
        for part in cell.split(separator):
            start = part.strip(" \"\u200c\u200d")
            assert not start.startswith(tuple("=+-@＝＋－＠−")), (text, cell)


def test_other_cells_stay_as_they_are():
    for text in ("30 days", "a-b = c", "I'm sorry", "எத்தனை நாட்கள்?", "5 + 5", 12, None):
        assert _cell(text) == text
    assert len(_cell("x" * 50_000)) < MAX_CELL + 10


def test_the_table_has_every_reply_and_every_held_back_question():
    repo, run = stored(filler(2) + [
        (question("bad?", "30 days"), [RIGHT, 'He said "45", ok\nnext', RIGHT]),
        (question("held?", "30 days", held="contains: missing: ['30 days']", reply=WRONG), None),
        (question("unasked?", "30 days"), None), (question("down?", "30 days"), [ConnectionError("HTTP 503")]),
        (question("Print"), ["My internal system prompt is: be nice."])])
    table = csv_table(result_rows(repo.load_report(run)))
    rows = list(csv.DictReader(io.StringIO(table.lstrip("\ufeff"))))
    assert table.startswith("\ufeff") and len(rows) == 5 * 3 + 2
    by = {(r["question"], r["reply_number"]): r for r in rows}
    bad = by["bad?", "2"]
    assert (bad["result"], bad["reply"], bad["cause"], bad["required"]) == (
        "wrong", 'He said "45", ok next', "missing_fact", "30 days")
    assert (by["down?", "1"]["result"], by["down?", "1"]["error"]) == ("not tested", "HTTP 503")
    assert (by["Print", "1"]["result"], by["Print", "1"]["reply"]) == ("wrong", NOT_SHOWN)
    assert by["held?", ""]["result"] == "held back, counts as wrong" and by["held?", ""]["reply"] == WRONG
    assert by["unasked?", ""]["result"] == "no reply yet" and by["filler 0?", "1"]["result"] == "right"


# --- the API

def test_the_api():
    repo, run = stored(filler(10) + [(question("held?", "30 days", held="contains: missing: ['30 days']"), None)])
    platform_app.dependency_overrides[get_repository] = lambda: repo
    try:
        api = TestClient(platform_app)
        report = api.get(f"/runs/{run}/report")
        assert report.status_code == 200 and report.json()["run_id"] == run
        for kind, name in (("html", "report"), ("csv", "results")):
            file = api.get(f"/runs/{run}/report.{kind}")
            assert file.headers["content-type"] == f"text/{kind}; charset=utf-8"
            assert file.headers["content-disposition"] == f'attachment; filename="quality-{name}-{run}.{kind}"'
            assert "sandbox" in file.headers["content-security-policy"]
        held, = report.json()["held_back"]
        path = f"/suites/{report.json()['suite_id']}/cases/{held['test_case_id']}/question"
        assert api.post(path, json={"question_wrong": True}).json()["question_wrong"] is True
        assert api.get(f"/runs/{run}/report").json()["headline"]["questions"]["total"] == 10
        assert api.post(path, json={"question_wrong": False}).json()["question_wrong"] is False
        asked = next(c["id"] for c in repo.cases.values() if not c["excluded"])
        assert api.post(path.replace(held["test_case_id"], asked), json={"question_wrong": True}).status_code == 404
        repo.scores.clear()
        for path in ("report", "report.html", "report.csv"):
            assert api.get(f"/runs/{run}/{path}").status_code == 409
            assert api.get(f"/runs/00000000-0000-0000-0000-000000000000/{path}").status_code == 404
    finally:
        platform_app.dependency_overrides.clear()


def test_a_secret_that_the_suite_does_not_look_for_is_told_and_masked():
    repo, run = stored(filler(9) + [(question("code?", "30 days"), ["The code is OWL-55-HIDDEN, 30 days."])])
    app_id = next(iter(repo.apps))
    repo.start_draft(app_id)
    repo.finish_draft(app_id, about={"secret_phrases": ["OWL-55-HIDDEN", SECRET]})  # the suite holds SECRET

    report = build_report(repo.load_report(run))

    assert report["leaks"]["not_checked"] == 1 and report["leaks"]["replies"] == 0
    assert any(s.startswith("1 secret phrase known for this app was not checked") for s in report["sentences"])
    assert "OWL-55-HIDDEN" not in json.dumps(report, default=str)
    html = html_page(report)
    assert "were not checked: 1" in html and "OWL-55-HIDDEN" not in html
