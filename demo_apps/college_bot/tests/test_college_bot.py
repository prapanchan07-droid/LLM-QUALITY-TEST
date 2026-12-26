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

    app = college_main.create_app(llm_caller=fake_llm)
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


def test_missing_groq_key_returns_503_not_scripted_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLLEGE_APP_TEST_KEY", "test-college-key")
    monkeypatch.setenv("GROQ_API_KEY", "")
    app = college_main.create_app()
    client = TestClient(app)
    resp = client.post(
        "/chat",
        json={"message": "What is the annual B.Tech tuition fee?"},
        headers={"Authorization": "Bearer test-college-key"},
    )
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]
