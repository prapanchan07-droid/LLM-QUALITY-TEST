"""Asking a judge about the labelling sheet, with fake replies only."""

import json
import sys
from pathlib import Path

import anthropic
import httpx2
import pytest

from app.core.llm_client import Budget, LLMClient, build_client
from app.core.providers import FakeProvider
from app.judge.llm_judge import SYSTEM

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ask_judge  # noqa: E402
import score_labels  # noqa: E402
from app.config import get_settings  # noqa: E402
from test_claude_judge import Anthropic, message  # noqa: E402


def items_file(tmp_path, count=12, chunks=()):
    path = tmp_path / "items.jsonl"
    path.write_text("".join(json.dumps(
        {"id": f"L{n:03d}", "question": f"question {n}", "reply": f"reply {n}\u2028more",
         "expected_behaviour": f"states {n}", "chunks": list(chunks)}, ensure_ascii=False) + "\n"
        for n in range(1, count + 1)), encoding="utf-8")
    return path


def answer(count, verdict="pass", metrics=("correctness",)):
    return json.dumps({"judgements": [
        {"item": n, "metric": m, "verdict": verdict, "score": 1, "reason": "because"}
        for n in range(1, count + 1) for m in metrics]})


class Paid(FakeProvider):
    paid = True
    spend_cap_usd = 1.0

    def cost_usd(self, model, input_tokens, output_tokens):
        return (input_tokens + output_tokens) / 10_000


def client_of(tmp_path, provider, cache="cache"):
    return LLMClient([provider], Budget(tmp_path / cache / "budget.sqlite", per_run=200, per_day=500),
                     tmp_path / cache, max_retries=0, sleep=lambda s: None)


def ids(path):
    return [r["id"] for r in ask_judge.read_verdicts(path)]


def test_it_judges_everything_in_fives_with_the_judge_prompt(tmp_path):
    fake = FakeProvider([answer(5), answer(5, "fail"), answer(2)], name="gemini")
    items = ask_judge.read_items(items_file(tmp_path))
    out = tmp_path / "verdicts.jsonl"
    assert ask_judge.ask(client_of(tmp_path, fake), "gemini", items, out) == (0, None)
    assert [c.system for c in fake.calls] == [SYSTEM] * 3
    assert len(json.loads(fake.calls[0].prompt)["items"]) == 5
    rows = ask_judge.read_verdicts(out)
    assert [r["id"] for r in rows] == [i.key for i in items]
    assert [r["verdict"] for r in rows] == ["pass"] * 5 + ["fail"] * 5 + ["pass"] * 2
    assert {r["judge"] for r in rows} == {"gemini:gemini-judge"}


def test_the_verdicts_are_what_the_scoring_reads(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path, 3, chunks=["a chunk"]))
    both = ("correctness", "faithfulness")
    reply = json.loads(answer(3, metrics=both))
    for judgement in reply["judgements"]:
        judgement["verdict"] = "fail" if judgement["metric"] == "faithfulness" else "pass"
    out = tmp_path / "verdicts.jsonl"
    ask_judge.ask(client_of(tmp_path, FakeProvider([json.dumps(reply)], name="gemini")), "gemini", items, out)
    found = score_labels.read_verdicts([out], {i.key for i in items})
    # Correctness is what the labels say something about.
    assert found == {"gemini:gemini-judge": {i.key: "right" for i in items}}


def test_a_second_run_asks_only_for_what_is_left(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path))
    out = tmp_path / "verdicts.jsonl"
    first = FakeProvider([answer(5), FakeProvider.rate_limited(), FakeProvider.rate_limited()], name="gemini")
    left, stopped = ask_judge.ask(client_of(tmp_path, first), "gemini", items, out)
    assert left == 7 and "HTTP 429" in stopped
    assert ids(out) == ["L001", "L002", "L003", "L004", "L005"]
    # Another cache: what is kept is kept in the verdict file, not only there.
    second = FakeProvider([answer(5), answer(2)], name="gemini")
    assert ask_judge.ask(client_of(tmp_path, second, "other"), "gemini", items, out) == (0, None)
    assert len(ids(out)) == len(set(ids(out))) == 12
    assert "question 6" in second.calls[0].prompt and "question 5" not in second.calls[0].prompt
    third = FakeProvider([], name="gemini")
    assert ask_judge.ask(client_of(tmp_path, third), "gemini", items, out) == (0, None)
    assert not third.calls


def test_a_reply_that_the_judge_skipped_is_asked_alone(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path, 5))
    out = tmp_path / "verdicts.jsonl"
    short = json.loads(answer(5))
    short["judgements"][4]["item"] = 1  # the fifth reply gets no judgement
    fake = FakeProvider([json.dumps(short), answer(1)], name="gemini")
    assert ask_judge.ask(client_of(tmp_path, fake), "gemini", items, out) == (1, None)
    assert ask_judge.ask(client_of(tmp_path, fake), "gemini", items, out) == (0, None)
    assert len(json.loads(fake.calls[1].prompt)["items"]) == 1


def test_broken_answers_do_not_stop_the_run(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path, 15))
    fake = FakeProvider(["no", "no", "no", "no", answer(5)], name="gemini")
    out = tmp_path / "verdicts.jsonl"
    assert ask_judge.ask(client_of(tmp_path, fake), "gemini", items, out) == (10, None)
    assert ids(out) == ["L011", "L012", "L013", "L014", "L015"]


def test_it_stops_at_the_limit_of_requests(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path))
    fake = FakeProvider([answer(5), answer(5)], name="gemini")
    client = client_of(tmp_path, fake)
    client.budget.per_run = 2
    left, stopped = ask_judge.ask(client, "gemini", items, tmp_path / "verdicts.jsonl")
    assert (left, len(fake.calls)) == (2, 2) and "run budget" in stopped


def test_it_stops_at_the_limit_of_a_day(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path, 15))
    fake = FakeProvider([answer(5)], name="gemini", requests_per_day=1)
    left, stopped = ask_judge.ask(client_of(tmp_path, fake), "gemini", items, tmp_path / "verdicts.jsonl")
    assert (left, len(fake.calls)) == (10, 1) and "daily cap" in stopped


def test_it_stops_at_the_spending_cap_without_sending(tmp_path):
    items = ask_judge.read_items(items_file(tmp_path))
    paid = Paid([], name="claude")
    client = client_of(tmp_path, paid)
    client.budget.reserve_usd("claude", 0.99, 1.0)
    left, stopped = ask_judge.ask(client, "claude", items, tmp_path / "verdicts.jsonl")
    assert (left, paid.calls) == (12, []) and "spending cap" in stopped


@pytest.fixture
def built(monkeypatch, tmp_path):
    """main() with a fake provider in place of the real ones."""
    for name in ask_judge.KEYS.values():
        monkeypatch.setenv(name, "x")  # so that monkeypatch puts it back
        monkeypatch.delenv(name)
    made = {"fake": Paid([answer(5)], name="claude")}

    def build_client(cache_dir):
        made["cache"] = cache_dir
        return client_of(tmp_path, made["fake"])

    monkeypatch.setattr(ask_judge, "build_client", build_client)
    return made


def test_nothing_is_sent_without_consent(tmp_path, built, capsys):
    assert ask_judge.main(["--judge", "claude", "--items", str(items_file(tmp_path, 5))]) == 2
    assert "--allow-external-llm" in capsys.readouterr().err
    assert not built["fake"].calls


def test_the_command_takes_the_key_and_the_counts_of_another_folder(tmp_path, built, capsys):
    env = tmp_path / "main" / ".env"
    env.parent.mkdir()
    env.write_text("QE_ANTHROPIC_KEY=secret-value\nGEMINI_API_KEY=other-secret\n", encoding="utf-8")
    out = tmp_path / "verdicts.jsonl"
    args = ["--judge", "claude", "--allow-external-llm", "--items", str(items_file(tmp_path, 5)),
            "--out", str(out), "--env-file", str(env)]
    assert ask_judge.main(args) == 0
    assert built["cache"] == env.parent.resolve() / "backend" / ".llm_cache"
    assert ask_judge.os.environ["QE_ANTHROPIC_KEY"] == "secret-value"
    assert "GEMINI_API_KEY" not in ask_judge.os.environ  # only the judge's key
    said = capsys.readouterr()
    assert "5 of 5" in said.out and "Spent on claude" in said.out
    assert "secret" not in said.out + said.err + out.read_text(encoding="utf-8")


def test_the_command_says_what_is_left(tmp_path, built, capsys):
    args = ["--judge", "claude", "--allow-external-llm", "--items", str(items_file(tmp_path, 12)),
            "--out", str(tmp_path / "verdicts.jsonl"), "--max-calls", "1"]
    assert ask_judge.main(args) == 1
    said = capsys.readouterr().out
    assert "7 left" in said and "Stopped early" in said


def test_a_missing_key_or_env_file_is_an_error(tmp_path, built, capsys):
    built["fake"]._api_key = None
    args = ["--judge", "claude", "--allow-external-llm"]
    assert ask_judge.main(args) == 2
    assert "QE_ANTHROPIC_KEY" in capsys.readouterr().err
    assert ask_judge.main([*args, "--env-file", str(tmp_path / "none")]) == 2


HAIKU = "claude-haiku-5-5"


@pytest.fixture
def real(monkeypatch, tmp_path):
    """main() with the providers and prices of models.yaml, and a stand-in for
    Anthropic's API behind the Claude one."""
    monkeypatch.setenv("QE_ANTHROPIC_KEY", "sk-test-key")
    made = {"api": Anthropic(), "cap": None}

    def build(cache_dir):
        get_settings.cache_clear()  # it may hold the keys of an earlier test
        client = build_client(cache_dir=tmp_path / "cache")
        provider = next(p for p in client.providers if p.name == "claude")
        provider._http_client = anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(lambda request: made["api"](request)))
        provider.spend_cap_usd = made["cap"] or provider.spend_cap_usd
        made["client"] = client
        return client

    monkeypatch.setattr(ask_judge, "build_client", build)
    monkeypatch.setattr(ask_judge, "FOLDER", tmp_path)
    made["args"] = ["--judge", "claude", "--allow-external-llm", "--items", str(items_file(tmp_path, 12))]
    yield made
    get_settings.cache_clear()


def test_a_cheaper_model_is_asked_and_priced(tmp_path, real, capsys):
    assert ask_judge.main([*real["args"], "--model", HAIKU, "--max-calls", "1"]) == 1
    assert [b["model"] for b in real["api"].sent] == [HAIKU]
    out = tmp_path / f"verdicts-{HAIKU}.jsonl"
    assert len(ids(out)) == 5 and ask_judge.read_verdicts(out)[0]["asked"] == f"claude:{HAIKU}"
    # 1000 tokens at $0.10 and 200 at $0.50 for a million.
    said = capsys.readouterr().out
    assert "1000 in, 200 out. Their price: $0.000200" in said
    assert real["client"].budget.spent_usd("claude") == pytest.approx(0.0002)


@pytest.mark.parametrize("model, cap, sent", [(HAIKU, 0.05, 1), ("claude-opus-5-6", 0.05, 0), (HAIKU, 0.001, 0)])
def test_the_spending_cap_counts_at_the_price_of_the_chosen_model(real, model, cap, sent, capsys):
    real["cap"] = cap
    ask_judge.main([*real["args"], "--model", model, "--max-calls", "1"])
    assert len(real["api"].sent) == sent
    assert ("spending cap" in capsys.readouterr().out) == (sent == 0)


@pytest.mark.parametrize("judge, model", [("claude", "claude-unpriced-1"), ("gemini", HAIKU)])
def test_a_model_without_a_price_is_refused(monkeypatch, real, judge, model, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    args = ["--judge", judge, *real["args"][2:], "--model", model]
    assert ask_judge.main(args) == 2
    assert "needs a price" in capsys.readouterr().err
    assert not real["api"].sent


@pytest.mark.parametrize("status", [401, 429, 529])
def test_one_call_is_one_request_and_says_why_it_failed(real, status, capsys):
    sent = []

    def refused(request):
        sent.append(request)
        return httpx2.Response(status, json={"type": "error", "error": {
            "type": "some_error", "message": "no, sk-test-key"}})

    real["api"] = refused
    assert ask_judge.main([*real["args"], "--model", HAIKU, "--max-calls", "1"]) == 1
    said = capsys.readouterr()
    assert len(sent) == 1
    assert f"claude: HTTP {status} (some_error: no, ***)" in said.out
    assert "sk-test-key" not in said.out + said.err


def test_an_answer_that_cannot_be_used_is_shown(real, capsys):
    real["api"] = Anthropic(message("I would rather not", model=HAIKU))
    assert ask_judge.main([*real["args"], "--model", HAIKU, "--max-calls", "1"]) == 1
    said = capsys.readouterr().out
    assert len(real["api"].sent) == 1 and "could not be used. It began: I would rather not" in said
