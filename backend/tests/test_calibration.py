"""Judge calibration with a fake provider and made-up answers: no network."""

import importlib.util
import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

import httpx
import pytest

from app.core import providers
from app.core.llm_client import Budget, LLMClient
from app.core.providers import FakeProvider, ProviderError, Reply
from app.judge import calibration as cal
from app.judge.llm_judge import PROMPT_VERSION, SYSTEM

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "calibrate_judge.py"
spec = importlib.util.spec_from_file_location("calibrate_judge", SCRIPT)
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def source(n, task):
    info = {
        "QA": {"question": f"question {n}?", "passages": f"passage 1:first {n}\n\npassage 2:second {n}\n\n"},
        "Summary": f"article {n}",
        "Data2txt": {"name": f"shop {n}", "wifi": None},
    }[task]
    prompt = {"QA": "Briefly answer", "Summary": f"Summarize the news:\narticle {n}",
              "Data2txt": f"Instruction:\nDescribe the business. Structured data:\n{{'name': {n}}}"}[task]
    return {"source_id": f"{task}-{n}", "task_type": task, "source_info": info, "prompt": prompt}


def corpus(documents=80):
    """Six answers per document, as in RAGTruth. "BAD" replies are labelled."""
    sources = [source(n, task) for task in cal.TASKS for n in range(documents)]
    answers = [
        {"id": f"{s['source_id']}-{k}", "source_id": s["source_id"], "quality": "good",
         "labels": [{"start": 0}] if k % 2 else [], "response": f"{'BAD' if k % 2 else 'fine'} {k}"}
        for s in sources for k in range(6)
    ]
    return answers, sources


@pytest.fixture
def sample():
    return cal.sample(*corpus())


class Judge(FakeProvider):
    """Fails replies marked BAD, or gives one verdict always."""

    def __init__(self, stop_after=None, always=None):
        super().__init__()
        self.stop_after, self.always = stop_after, always

    def generate(self, request):
        if self.stop_after is not None and len(self.calls) >= self.stop_after:
            raise ProviderError("fake: HTTP 429", retry_after=3600)
        self.calls.append(request)
        items = json.loads(request.prompt)["items"]
        verdict = lambda i: self.always or ("fail" if "BAD" in i["reply"] else "pass")
        return Reply(json.dumps({"judgements": [
            {"item": i["item"], "metric": m, "verdict": verdict(i), "score": 1, "reason": "r"}
            for i in items for m in i["metrics"]]}), request.model, 1, 1)


def make_client(tmp_path, fake):
    return LLMClient([fake], Budget(tmp_path / "b.sqlite", 1000, 1000), tmp_path / "cache",
                     sleep=lambda s: None)


# --- sampling

def test_splits_share_no_document_and_are_balanced(sample):
    documents = {s: {x.document for x in sample if x.split == s} for s in ("dev", "test")}
    assert not documents["dev"] & documents["test"]
    assert {s: len(d) for s, d in documents.items()} == {"dev": 60, "test": 90}
    assert len(sample) == 150
    for split in documents:
        first = [x for x in sample if x.split == split][:12]
        assert sorted((x.task, x.hallucinated) for x in first) == sorted(
            (task, label) for task in cal.TASKS for label in (True, False) for _ in range(2))
    repeated = [x for x in sample if x.split == "test"][:cal.REPEATED]
    assert Counter((x.task, x.hallucinated) for x in repeated) == {
        (task, label): 5 for task in cal.TASKS for label in (True, False)}


def test_the_same_text_under_two_ids_is_one_document():
    answers, sources = corpus()
    twins = [{**s, "source_id": s["source_id"] + "-twin"} for s in sources]
    more = [{**a, "id": a["id"] + "-twin", "source_id": a["source_id"] + "-twin"} for a in answers]
    sample = cal.sample(answers + more, sources + twins)
    texts = [str(x.item.chunks) for x in sample]
    assert len(set(texts)) == len(texts)


def test_the_sample_is_fixed_and_skips_bad_quality():
    answers, sources = corpus()
    assert cal.sample(answers, sources) == cal.sample(answers[::-1], sources[::-1])
    with pytest.raises(ValueError, match="not enough"):
        cal.sample([{**a, "quality": "truncated"} for a in answers], sources)


def test_answers_are_mapped_to_the_judges_input():
    reply = {"id": "1", "response": "r"}
    qa = cal.to_item(reply, source(7, "QA"))
    assert (qa.question, qa.chunks) == ("question 7?", ["first 7", "second 7"])
    news = cal.to_item(reply, source(7, "Summary"))
    assert (news.question, news.chunks) == ("Summarize the news:", ["article 7"])
    shop = cal.to_item(reply, source(7, "Data2txt"))
    assert shop.question == "Describe the business." and json.loads(shop.chunks[0])["name"] == "shop 7"
    assert all("faithfulness" in i.metrics for i in (qa, news, shop))


# --- metrics

def test_metrics_against_hand_computed_values():
    # 20 tp, 5 fp, 10 fn, 15 tn: agreement 0.7, by chance 0.5, so kappa 0.4.
    truth = [True] * 20 + [False] * 5 + [True] * 10 + [False] * 15
    judged = [True] * 25 + [False] * 25
    m = cal.agreement(truth, judged)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (20, 5, 10, 15)
    assert m["kappa"] == pytest.approx(0.4) and m["accuracy"] == pytest.approx(0.7)
    assert m["precision"] == pytest.approx(0.8) and m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(8 / 11)
    assert m["kappa_ci"][0] < 0.4 < m["kappa_ci"][1]
    assert cal.agreement(truth, judged) == m


def test_extreme_agreement():
    assert cal.agreement([True, False] * 5, [True, False] * 5)["kappa"] == 1
    assert cal.agreement([True, False] * 5, [False, True] * 5)["kappa"] == -1
    lazy = cal.agreement([True, False] * 5, [False] * 10)  # passes everything
    assert lazy["kappa"] == 0 and lazy["precision"] is None and lazy["recall"] == 0
    assert cal.agreement([False] * 3, [False] * 3)["kappa"] == 0
    assert cal.agreement([], []) == {"n": 0}


# --- running and resuming

def advance(tmp_path, fake, sample, **kwargs):
    kwargs.setdefault("allowance", 100)  # in one go, not over several days
    progress = cal.Progress(tmp_path / "progress.jsonl")
    outcome = script.advance(make_client(tmp_path, fake), sample, progress,
                             kwargs.pop("prompt", PROMPT_VERSION), SYSTEM, **kwargs)
    return outcome, progress


def test_a_full_calibration(tmp_path, sample):
    fake = Judge()
    outcome, progress = advance(tmp_path, fake, sample)
    assert outcome == "done" and len(fake.calls) == progress.requests == 36  # 12 dev + 18 test + 6 again
    test = [s for s in sample if s.split == "test"]
    assert cal.compare_to_humans(test, progress, PROMPT_VERSION)["overall"]["kappa"] == 1
    assert {k[2] for k in progress.verdicts if k[1] == "repeat"} == {s.id for s in test[:30]}
    assert cal.compare_passes(test, progress, PROMPT_VERSION)["n"] == 30
    text = script.report(sample, progress)
    assert "test set (0 of 90 not judged)" in text and "Judge against itself: 100%" in text


def test_a_stopped_run_continues_without_repeating_requests(tmp_path, sample):
    first = Judge(stop_after=4)
    outcome, progress = advance(tmp_path, first, sample)
    assert outcome == "failed" and len(progress.verdicts) == 20
    with (tmp_path / "progress.jsonl").open("a") as file:
        file.write('{"prompt": "judge-1", "pa')  # stopped while writing
    second = Judge()
    outcome, progress = advance(tmp_path, second, sample)
    assert outcome == "done" and len(first.calls) + len(second.calls) == 36
    assert len(cal.Progress(tmp_path / "progress.jsonl").verdicts) == 60 + 90 + 30


def test_the_daily_allowance_and_the_total_cap(tmp_path, sample, monkeypatch):
    fake = Judge()
    assert advance(tmp_path, fake, sample, allowance=5)[0] == "limit" and len(fake.calls) == 5
    monkeypatch.setattr(script, "MAX_REQUESTS", 7)
    outcome, progress = advance(tmp_path, fake, sample, allowance=5)
    assert outcome == "limit" and progress.requests == len(fake.calls) == 7


def test_a_poor_dev_score_never_reaches_the_test_set(tmp_path, sample):
    lazy = Judge(always="pass")
    outcome, progress = advance(tmp_path, lazy, sample)
    assert outcome == "prompt" and len(lazy.calls) == 12 and not progress.test_prompts(sample)
    assert advance(tmp_path, lazy, sample, final=True)[0] == "done"


def test_the_test_set_is_used_with_one_prompt_only(tmp_path, sample):
    advance(tmp_path, Judge(), sample)
    with pytest.raises(ValueError, match="already used with judge-1"):
        advance(tmp_path, Judge(), sample, prompt="judge-2")


def test_a_skipped_answer_is_reported_not_counted(tmp_path, sample):
    dev = [s for s in sample if s.split == "dev"]
    progress = cal.Progress(tmp_path / "p.jsonl")
    progress.append([{"prompt": "p", "pass": "main", "id": s.id,
                      "hallucinated": None if s is dev[0] else s.hallucinated} for s in dev])
    result = cal.compare_to_humans(dev, progress, "p")
    assert result["unjudged"] == 1 and result["overall"]["n"] == 59


# --- the reason for a 429

def test_a_429_names_the_quota_and_nothing_else(monkeypatch):
    body = {"error": {"message": "secret-text", "details": [
        {"violations": [{"quotaId": "RequestsPerDay-FreeTier", "quotaValue": "20"}]},
        {"retryDelay": "41.5s"}]}}
    monkeypatch.setattr(providers.httpx, "stream", lambda *a, **k: nullcontext(httpx.Response(429, json=body)))
    with pytest.raises(ProviderError) as caught:
        providers._post("gemini", "https://x.test", {}, {})
    assert str(caught.value) == "gemini: HTTP 429 (RequestsPerDay-FreeTier=20)"
    assert caught.value.retry_after == 41.5


@pytest.mark.parametrize("body", [[], {"error": "x"}, {"error": {"details": [{"violations": [
    {"quotaId": "has spaces and secret-text"}]}]}}])
def test_other_429_bodies_are_ignored(monkeypatch, body):
    monkeypatch.setattr(providers.httpx, "stream", lambda *a, **k: nullcontext(httpx.Response(429, json=body)))
    with pytest.raises(ProviderError, match=r"^gemini: HTTP 429$"):
        providers._post("gemini", "https://x.test", {}, {})
