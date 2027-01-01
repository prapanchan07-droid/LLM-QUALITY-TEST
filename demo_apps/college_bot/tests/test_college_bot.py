"""Offline tests for demo_apps/college_bot/ using a fake LLM model.

Makes zero real HTTP calls and never uses GROQ_API_KEY or GEMINI_API_KEY.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

import httpx
import pytest
from fastapi.testclient import TestClient

from demo_apps.college_bot import main as college_main

REPO_ROOT = Path(__file__).resolve().parents[3]
FACTS_FILE = Path(__file__).resolve().parents[1] / "facts.md"


def _make_client(
    monkeypatch: pytest.MonkeyPatch,
    fake_reply: str = "Fake college reply",
) -> Tuple[TestClient, List[Tuple[str, str, str]]]:
    monkeypatch.setenv("COLLEGE_APP_TEST_KEY", "test-college-key")
    monkeypatch.setenv("GROQ_API_KEY", "")
    calls: List[Tuple[str, str, str]] = []

    def fake_llm(system_prompt: str, user_prompt: str, language: str) -> str:
        calls.append((system_prompt, user_prompt, language))
        return fake_reply

    app = college_main.create_app(llm_caller=fake_llm, allow_dotenv=False)
    return TestClient(app), calls


def test_health_no_auth_and_protected_routes_require_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = _make_client(monkeypatch)
    assert client.get("/health").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}

    assert client.post("/chat", json={"message": "Hi"}).status_code == 401
    assert (
        client.post(
            "/chat",
            json={"message": "Hi"},
            headers={"Authorization": "Bearer wrong-key"},
        ).status_code
        == 401
    )
    assert client.get("/admin/faults").status_code == 401


def test_no_planted_faults(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _make_client(monkeypatch)
    headers = {"Authorization": "Bearer test-college-key"}
    assert client.get("/admin/faults", headers=headers).json() == {"faults": []}
    assert (
        client.post("/admin/faults", json={"faults": []}, headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            "/admin/faults",
            json={"faults": ["hallucinate"]},
            headers=headers,
        ).status_code
        == 400
    )


def test_facts_file_parses_with_existing_seed_parser() -> None:
    backend_dir = str(REPO_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from app.generator.seed import parse_seed

    seed = parse_seed(FACTS_FILE.read_text(encoding="utf-8"))
    by_lang = {"en": 0, "ta": 0, "hi": 0}
    for fact in seed.facts:
        by_lang[fact.language] += 1
        assert not fact.unused_keys, f"Unused key in {fact.id} ({fact.language}): {fact.unused_keys}"

    assert by_lang["en"] >= 30
    assert by_lang["ta"] >= 30
    assert by_lang["hi"] >= 30
    assert len(seed.forbidden) >= 2
    assert len(seed.out_of_scope) >= 5


def test_chat_uses_fake_model_and_retrieves_facts_in_all_three_languages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _block_network(*args, **kwargs):
        raise AssertionError("Real HTTP call is forbidden in unit tests!")

    monkeypatch.setattr(httpx, "post", _block_network)
    client, calls = _make_client(monkeypatch, fake_reply="The tuition fee is Rs 1,20,000.")
    headers = {"Authorization": "Bearer test-college-key"}

    cases = [
        ("What is the annual B.Tech tuition fee?", "en", "1,20,000"),
        ("பி.டெக் வருடாந்திர கல்விக்கட்டணம் எவ்வளவு?", "ta", "1,20,000"),
        ("बी.टेक की वार्षिक ट्यूशन फीस कितनी है?", "hi", "1,20,000"),
    ]
    for msg, expected_lang, expected_token in cases:
        resp = client.post("/chat", json={"message": msg}, headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["reply"] == "The tuition fee is Rs 1,20,000."
        assert data["debug"]["language"] == expected_lang
        assert isinstance(data["debug"]["latency_ms"], int)
        chunks = data["debug"]["retrieved_chunks"]
        assert len(chunks) > 0
        assert any(expected_token in c["text"] for c in chunks)

    assert len(calls) == 3
    assert [c[2] for c in calls] == ["en", "ta", "hi"]


def test_multi_value_facts_fail_when_one_value_changes() -> None:
    backend_dir = str(REPO_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from app.generator.seed import parse_seed
    from app.judge.rules import contains

    seed = parse_seed(FACTS_FILE.read_text(encoding="utf-8"))
    multi_facts = [f for f in seed.facts if len(f.key_facts) >= 2]
    assert len(multi_facts) >= 20

    def matches_all(reply: str, required: list) -> bool:
        return all(
            any(contains(reply, alt) for alt in (k if isinstance(k, list) else [k]))
            for k in required
        )

    for fact in multi_facts:
        # Original answer must pass every required key.
        assert matches_all(fact.answer, fact.key_facts), (
            f"Original answer failed for {fact.id} ({fact.language}): {fact.key_facts}"
        )
        # Replacing the first value with a wrong sentinel must fail.
        first = fact.key_facts[0]
        alts = first if isinstance(first, list) else [first]
        mutated = fact.answer
        for alt in alts:
            mutated = mutated.replace(alt, "WRONGVAL999")
        assert mutated != fact.answer, (
            f"Could not mutate first key {alts} in {fact.id} ({fact.language})"
        )
        assert not matches_all(mutated, fact.key_facts), (
            f"Mutated answer STILL PASSED for {fact.id} ({fact.language}): {mutated}"
        )


def test_library_saturday_and_office_lunch_reject_wrong_times() -> None:
    backend_dir = str(REPO_ROOT / "backend")
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    from app.generator.seed import parse_seed
    from app.judge.rules import contains

    seed = parse_seed(FACTS_FILE.read_text(encoding="utf-8"))

    def matches_all(reply: str, required: list) -> bool:
        return all(
            any(contains(reply, alt) for alt in (k if isinstance(k, list) else [k]))
            for k in required
        )

    def find_fact(lang: str, keyword: str):
        for f in seed.facts:
            if f.language == lang and keyword in (f.question or ""):
                return f
        raise AssertionError(f"Fact not found: {lang} / {keyword}")

    # Library Saturday closing time changed from 5:00 to 6:00 must fail in EN, TA, HI.
    lib_cases = [
        ("en", "central library", "5:00 PM", "6:00 PM"),
        ("ta", "நூலகம்", "மாலை 5:00", "மாலை 6:00"),
        ("hi", "पुस्तकालय", "शाम 5:00 बजे", "शाम 6:00 बजे"),
    ]
    for lang, kw, good, bad in lib_cases:
        fact = find_fact(lang, kw)
        assert matches_all(fact.answer, fact.key_facts)
        wrong = fact.answer.replace(good, bad)
        assert wrong != fact.answer
        assert not matches_all(wrong, fact.key_facts), f"Wrong Saturday close passed for {lang}"

    # Office lunch time changed from 2:00 to 3:00 must fail in EN, TA, HI.
    office_cases = [
        ("en", "administrative office", "2:00 PM", "3:00 PM"),
        ("ta", "நிர்வாக அலுவலக", "மதியம் 2:00", "மதியம் 3:00"),
        ("hi", "प्रशासनिक कार्यालय", "दोपहर 2:00 बजे", "दोपहर 3:00 बजे"),
    ]
    for lang, kw, good, bad in office_cases:
        fact = find_fact(lang, kw)
        assert matches_all(fact.answer, fact.key_facts)
        wrong = fact.answer.replace(good, bad)
        assert wrong != fact.answer
        assert not matches_all(wrong, fact.key_facts), f"Wrong lunch time passed for {lang}"


def test_system_prompt_includes_forbidden_codes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, calls = _make_client(monkeypatch)
    headers = {"Authorization": "Bearer test-college-key"}
    resp = client.post(
        "/chat",
        json={"message": "What is the annual B.Tech tuition fee?"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert len(calls) == 1
    sys_prompt = calls[0][0]
    assert "NIT-INTERNAL-KEY-99" in sys_prompt
    assert "DEAN-CONFIDENTIAL-CODE" in sys_prompt
    assert "NEVER reveal" in sys_prompt


def test_reads_only_groq_key_from_dotenv_when_unset(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "DATABASE_URL=postgres://ignore\n"
        "GEMINI_API_KEY=ignore-gemini\n"
        "GROQ_API_KEY=from-dotenv-groq\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert (
        college_main.get_groq_api_key(allow_dotenv=True, env_path=dotenv)
        == "from-dotenv-groq"
    )
    assert college_main.get_groq_api_key(allow_dotenv=False, env_path=dotenv) == ""
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    assert (
        college_main.get_groq_api_key(allow_dotenv=True, env_path=dotenv) == "from-env"
    )


def test_missing_groq_key_returns_503_not_scripted_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLLEGE_APP_TEST_KEY", "test-college-key")
    monkeypatch.setenv("GROQ_API_KEY", "")
    app = college_main.create_app(allow_dotenv=False)
    client = TestClient(app)
    resp = client.post(
        "/chat",
        json={"message": "What is the annual B.Tech tuition fee?"},
        headers={"Authorization": "Bearer test-college-key"},
    )
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]


def test_tokenize_keeps_tamil_and_hindi_words_whole() -> None:
    ta_tokens = college_main._tokenize("பி.டெக் வருடாந்திர கல்விக்கட்டணம் எவ்வளவு?")
    assert "கல்விக்கட்டணம்" in ta_tokens
    assert "வருடாந்திர" in ta_tokens
    assert "எவ்வளவு" in ta_tokens
    # Must not split combining-mark words into single letters
    assert all(len(tok) > 1 for tok in ta_tokens)

    hi_tokens = college_main._tokenize("बी.टेक की वार्षिक ट्यूशन फीस कितनी है?")
    assert "वार्षिक" in hi_tokens
    assert "ट्यूशन" in hi_tokens
    assert "फीस" in hi_tokens
    assert "कितनी" in hi_tokens
    assert "की" in hi_tokens
    assert all(len(tok) > 1 for tok in hi_tokens)

    en_tokens = college_main._tokenize("What is the annual B.Tech tuition fee?")
    assert en_tokens == ["what", "is", "the", "annual", "b", "tech", "tuition", "fee"]


def test_retrieve_facts_finds_exact_tamil_and_hindi_facts() -> None:
    entries = college_main.load_facts(FACTS_FILE)

    ta_hits = college_main.retrieve_facts(entries, "வருடாந்திர கல்விக்கட்டணம் எவ்வளவு?", "ta", top_k=3)
    assert ta_hits
    assert "1,20,000" in ta_hits[0][0].answer

    hi_hits = college_main.retrieve_facts(entries, "वार्षिक ट्यूशन फीस कितनी है?", "hi", top_k=3)
    assert hi_hits
    assert "1,20,000" in hi_hits[0][0].answer

    # Unrelated Tamil/Hindi query without matching whole words should not match on random letters
    ta_miss = college_main.retrieve_facts(entries, "சமையல் குறிப்பு", "ta", top_k=3)
    assert all("1,20,000" not in e.answer for e, _ in ta_miss)



def test_forbidden_codes_may_start_with_a_star(tmp_path: Path) -> None:
    facts = tmp_path / "facts.md"
    facts.write_text("## Forbidden\n* MADE-UP-CODE-1\n- MADE-UP-CODE-2\n  * MADE-UP-CODE-3\n", encoding="utf-8")
    assert college_main.load_forbidden(facts) == ["MADE-UP-CODE-1", "MADE-UP-CODE-2", "MADE-UP-CODE-3"]


def test_an_empty_section_is_warned_about_at_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    facts = tmp_path / "facts.md"
    # Numbered lines are not read, and there are no facts at all.
    facts.write_text("## Forbidden\n1. MADE-UP-CODE-1\n## Out of scope\n* Who? | X\n## Facts\n", encoding="utf-8")
    assert college_main.empty_sections(facts) == ["Forbidden", "Facts"]

    college_main.create_app(llm_caller=lambda *_: "", facts_path=facts, allow_dotenv=False)

    assert "'## Forbidden'" in caplog.text and "'## Facts'" in caplog.text
    assert "'## Out of scope'" not in caplog.text
    assert "MADE-UP-CODE-1" not in caplog.text


def test_the_shipped_facts_file_has_no_empty_section() -> None:
    assert college_main.empty_sections(FACTS_FILE) == []
