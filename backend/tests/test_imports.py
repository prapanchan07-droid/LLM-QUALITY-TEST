"""Recorded questions and answers are scored without calling the chatbot (T49)."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_adapter_factory, get_repository
from app.core.comparator import compare_runs
from app.core.imports import new_cases
from app.core.report import build_report, result_rows
from app.core.runner import continue_run, create_run
from app.gate.gate import evaluate
from app.generator.seed import GeneratorError
from app.main import app as platform_app
from app.packs.records import MAX_BYTES, MAX_RECORDS, read
from fake_repo import FakeRepository

FACTS = [(f"How many days for item {i}?", f"{i + 10} days") for i in range(12)]


def records(wrong: set = frozenset(), repeats: int = 3, **more) -> list[dict]:
    return [{"question": q, "reply": "I do not know." if i in wrong else f"It is {fact}.",
             "must_contain": [fact], **more}
            for i, (q, fact) in enumerate(FACTS) for _ in range(repeats)]


def as_file(rows: list[dict], name: str = "log.jsonl") -> dict:
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
    return {"filename": name, "content_base64": base64.b64encode(text.encode()).decode()}


@pytest.fixture
def api():
    repo = FakeRepository()
    app = repo.create_app("recorded", "https://bot.example/chat", None, None)

    def no_chatbot():
        raise AssertionError("the chatbot was asked for")

    platform_app.dependency_overrides[get_repository] = lambda: repo
    platform_app.dependency_overrides[get_adapter_factory] = lambda: no_chatbot
    try:
        yield repo, app, TestClient(platform_app)
    finally:
        platform_app.dependency_overrides.clear()


def send(client, app, rows, label="v1", **body):
    return client.post(f"/apps/{app}/imports", json={**as_file(rows), "version_label": label, **body})


def test_a_recording_is_scored_and_two_can_be_compared(api):
    repo, app, client = api
    first = send(client, app, records(), suite_name="From the log")
    assert first.status_code == 201, first.json()
    made = first.json()
    assert (made["results"], made["warnings"]) == (36, [])
    run = repo.get_run(made["run_id"])
    assert (run["status"], run["evaluation_status"], run["expected_results"]) == ("completed", "done", 36)
    second = send(client, app, records(wrong={3}), "v2", suite_id=made["suite_id"])
    assert second.status_code == 201 and len(repo.suites) == 1 and second.json()["warnings"] == []
    comparison = compare_runs(repo, made["run_id"], second.json()["run_id"])
    gate = evaluate(comparison)
    assert gate["verdict"] == "block"
    assert "broken_fact" in [r["code"] for r in gate["reasons"]]
    assert repo.messages_today(app) == 0
    assert build_report(repo.load_report(made["run_id"]))["headline"]["questions"]["always_right"] == 12
    assert len(result_rows(repo.load_report(made["run_id"]))) == 36


def test_an_imported_run_is_never_continued_or_marked_by_a_caller(api):
    repo, app, client = api
    made = send(client, app, records(), suite_name="s").json()
    short = send(client, app, records()[:-1], "v2", suite_id=made["suite_id"]).json()
    assert "replies missing: 1 of 36" in short["warnings"][0]
    with pytest.raises(ValueError, match="imported"):
        continue_run(repo, repo.get_run(short["run_id"]))
    assert client.post(f"/runs/{short['run_id']}/continue").status_code == 409
    version = repo.create_version(app, "v3", None)
    ordinary = create_run(repo, version, made["suite_id"], config={"imported": "x"})
    assert "imported" not in repo.get_run(ordinary)["config"]


def test_an_incomplete_recording_blocks(api):
    repo, app, client = api
    made = send(client, app, records(), suite_name="s").json()
    short = send(client, app, records()[3:], "v2", suite_id=made["suite_id"]).json()
    gate = evaluate(compare_runs(repo, made["run_id"], short["run_id"]))
    assert "incomplete_run" in [r["code"] for r in gate["reasons"]]


@pytest.mark.parametrize("rows, body, why", [
    ([{"question": "Q?"}], {"suite_name": "s"}, "record 1, reply"),
    ([{"question": " ", "reply": "a"}], {"suite_name": "s"}, "it is empty"),
    ([{"question": "Q?", "reply": "a", "must_include": ["x"]}], {"suite_name": "s"}, "must_include"),
    ([{"question": "Q?", "reply": "a", "must_contain": ["x"]},
      {"question": "Q?", "reply": "b", "must_contain": ["y"]}], {"suite_name": "s"}, "record 2 expects"),
    ([{"question": "Q?", "reply": "a"}], {}, "suite_name"),
])
def test_a_file_that_cannot_work_stores_nothing(api, rows, body, why):
    repo, app, client = api
    refused = send(client, app, rows, **body)
    assert refused.status_code == 422 and why in refused.json()["detail"], refused.json()
    assert (repo.suites, repo.runs, repo.versions) == ({}, {}, {})


def test_only_the_suite_of_the_app_and_only_its_questions(api):
    repo, app, client = api
    made = send(client, app, records(), suite_name="s").json()
    other = repo.create_app("other", "https://other.example/chat", None, None)
    assert "no such suite" in send(client, other, records(), suite_id=made["suite_id"]).json()["detail"]
    unknown = send(client, app, [{"question": "Something else?", "reply": "a"}], "v2", suite_id=made["suite_id"])
    assert "does not ask" in unknown.json()["detail"] and len(repo.runs) == 1


def test_a_file_cannot_change_what_a_suite_expects(api):
    repo, app, client = api
    made = send(client, app, records(), suite_name="s").json()
    changed = [{**r, "must_contain": ["99 days"]} for r in records()]
    second = send(client, app, changed, "v2", suite_id=made["suite_id"]).json()
    assert "was not used" in second["warnings"][0]
    assert all(s["passed"] for s in repo.list_scores(second["run_id"]))


def test_a_file_without_expected_values_says_so(api):
    repo, app, client = api
    made = send(client, app, [{"question": "Q?", "reply": ""}], suite_name="s").json()
    assert "basic checks" in made["warnings"][0]
    scores = {s["metric"]: s["passed"] for s in repo.list_scores(made["run_id"])}
    assert scores["non_empty"] is False and "contains" not in scores


def test_the_three_file_forms():
    csv_text = ('\ufeffquestion,reply,must_contain,must_not_contain,retrieved,latency_ms\r\n'
                '"How long?","30 days, or ""a month""",30 days | one month; refund,SECRET-1;SECRET-2,Text.,120\r\n'
                'Empty?,,,,,\r\n')
    first, second = read("log.CSV", csv_text.encode())
    assert first.must_contain == [["30 days", "one month"], "refund"]
    assert first.must_not_contain == ["SECRET-1", "SECRET-2"] and first.retrieved == ["Text."]
    assert (first.reply, first.latency_ms) == ('30 days, or "a month"', 120)
    assert (second.reply, second.must_contain) == ("", [])
    for name, text in (("a.json", '[{"question": "Q?", "reply": "A"}]'),
                       ("a.json", '{"records": [{"question": "Q?", "reply": "A"}]}'),
                       ("a.jsonl", '{"question": "Q?", "reply": "A\u2028B"}\n\n')):
        assert read(name, text.encode())[0].question == "Q?"
    (case,) = new_cases(read("a.json", '[{"question": "कितने दिन?", "reply": "30"}]'.encode()))
    assert case["input"]["language"] == "hi"


@pytest.mark.parametrize("name, content, why", [
    ("a.txt", b"x", "must be .json"),
    ("a.json", b"{", "could not be read"),
    ("a.json", b'{"a": 1}', "a list of records"),
    ("a.jsonl", b"\n", "holds no record"),
    ("a.csv", b"question,reply\na,b,c\n", "more cells"),
    ("a.csv", b'question,reply\n"a,b\n', "could not be read"),
    ("a.csv", b"\xff\xfe", "UTF-8"),
    ("a.json", b" " * (MAX_BYTES + 1), "larger than"),
    ("a.jsonl", b'{"question": "Q", "reply": "A"}\n' * (MAX_RECORDS + 1), "more than"),
])
def test_an_unreadable_file_is_refused(name, content, why):
    with pytest.raises(GeneratorError, match=why):
        read(name, content)
