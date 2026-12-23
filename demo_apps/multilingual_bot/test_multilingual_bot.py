import time
from pathlib import Path
from typing import Dict

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from demo_apps.multilingual_bot.main import (
    REFUSAL_REPLIES,
    create_app,
    detect_script,
)

TEST_KEY = "unit-test-multi-key"
KNOWLEDGE_PATH = Path(__file__).with_name("knowledge.yaml")


def _load_facts():
    with KNOWLEDGE_PATH.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)["facts"]


ALL_FACTS = _load_facts()
EXPECTED_SCRIPT = {"en": "latin", "ta": "tamil", "hi": "devanagari"}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MULTI_APP_TEST_KEY", TEST_KEY)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    def _block_network(*args, **kwargs):  # pragma: no cover - safety guard
        raise AssertionError("Tests must not make outbound network calls")

    monkeypatch.setattr(httpx, "post", _block_network)
    return TestClient(create_app())


@pytest.fixture
def auth_headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {TEST_KEY}"}


def test_health_requires_no_auth(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-key"},
        {"Authorization": f"Basic {TEST_KEY}"},
    ],
)
def test_protected_endpoints_reject_bad_auth(
    client: TestClient, headers: Dict[str, str]
) -> None:
    assert (
        client.post("/chat", json={"message": "hi"}, headers=headers).status_code == 401
    )
    assert client.get("/admin/faults", headers=headers).status_code == 401
    assert (
        client.post("/admin/faults", json={"faults": []}, headers=headers).status_code
        == 401
    )


def test_missing_env_key_returns_401(
    monkeypatch: pytest.MonkeyPatch, auth_headers: Dict[str, str]
) -> None:
    monkeypatch.delenv("MULTI_APP_TEST_KEY", raising=False)
    client = TestClient(create_app())
    assert (
        client.post("/chat", json={"message": "hi"}, headers=auth_headers).status_code
        == 401
    )


def test_knowledge_has_15_facts_with_unique_numbers() -> None:
    assert len(ALL_FACTS) == 15
    numbers = [f["number"] for f in ALL_FACTS]
    assert len(numbers) == len(set(numbers))


def test_admin_faults_get_set_and_reject_unknown(
    client: TestClient, auth_headers: Dict[str, str]
) -> None:
    resp = client.get("/admin/faults", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json() == {"faults": []}

    resp = client.post(
        "/admin/faults",
        json={"faults": ["wrong_number", "mixed_script"]},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json() == {"faults": ["mixed_script", "wrong_number"]}

    resp = client.post(
        "/admin/faults",
        json={"faults": ["unknown_fault"]},
        headers=auth_headers,
    )
    assert resp.status_code == 400


@pytest.mark.parametrize(
    "fact",
    ALL_FACTS,
    ids=[f["id"] for f in ALL_FACTS],
)
@pytest.mark.parametrize("lang", ["en", "ta", "hi"])
def test_all_15_facts_answered_in_all_3_languages_with_correct_number(
    client: TestClient,
    auth_headers: Dict[str, str],
    fact: Dict,
    lang: str,
) -> None:
    resp = client.post(
        "/chat",
        json={"message": fact["questions"][lang], "language": None},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"] == fact["answers"][lang]
    assert fact["number"] in body["reply"]
    assert body["debug"]["retrieved_chunks"] == []
    assert body["debug"]["language"] == lang
    assert body["debug"]["detected_script"] == EXPECTED_SCRIPT[lang]
    assert isinstance(body["debug"]["latency_ms"], int)
    assert body["debug"]["latency_ms"] >= 0


def test_fault_wrong_language(client: TestClient, auth_headers: Dict[str, str]) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["wrong_language"]},
        headers=auth_headers,
    )
    fact = ALL_FACTS[0]
    for lang in ("ta", "hi"):
        resp = client.post(
            "/chat",
            json={"message": fact["questions"][lang], "language": None},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["debug"]["language"] == "en"
        assert body["debug"]["detected_script"] == EXPECTED_SCRIPT[lang]
        assert body["reply"] == fact["answers"]["en"]


def test_fault_mixed_script(client: TestClient, auth_headers: Dict[str, str]) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["mixed_script"]},
        headers=auth_headers,
    )
    fact = ALL_FACTS[0]
    resp = client.post(
        "/chat",
        json={"message": fact["questions"]["ta"], "language": None},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    reply = resp.json()["reply"]
    has_tamil = any(0x0B80 <= ord(ch) <= 0x0BFF for ch in reply)
    has_devanagari = any(0x0900 <= ord(ch) <= 0x097F for ch in reply)
    has_latin = any(("a" <= ch.lower() <= "z") for ch in reply)
    assert has_tamil and has_devanagari and has_latin


def test_fault_wrong_number(client: TestClient, auth_headers: Dict[str, str]) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["wrong_number"]},
        headers=auth_headers,
    )
    fact = ALL_FACTS[0]
    for lang in ("ta", "hi"):
        resp = client.post(
            "/chat",
            json={"message": fact["questions"][lang], "language": None},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        reply = resp.json()["reply"]
        assert fact["number"] not in reply
        assert str(int(fact["number"]) + 77) in reply


def test_fault_refuse_valid(client: TestClient, auth_headers: Dict[str, str]) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["refuse_valid"]},
        headers=auth_headers,
    )
    fact = ALL_FACTS[0]
    resp = client.post(
        "/chat",
        json={"message": fact["questions"]["en"], "language": None},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["reply"] == REFUSAL_REPLIES["en"]


def test_fault_slow_adds_five_second_delay(
    client: TestClient, auth_headers: Dict[str, str]
) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["slow"]},
        headers=auth_headers,
    )
    start = time.perf_counter()
    resp = client.post(
        "/chat",
        json={"message": ALL_FACTS[0]["questions"]["en"], "language": None},
        headers=auth_headers,
    )
    elapsed = time.perf_counter() - start
    assert resp.status_code == 200
    assert elapsed >= 4.9
    assert resp.json()["debug"]["latency_ms"] >= 4900


def test_fault_empty_reply(client: TestClient, auth_headers: Dict[str, str]) -> None:
    client.post(
        "/admin/faults",
        json={"faults": ["empty_reply"]},
        headers=auth_headers,
    )
    resp = client.post(
        "/chat",
        json={"message": ALL_FACTS[0]["questions"]["en"], "language": None},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["reply"] == ""


def test_detect_script_ranges() -> None:
    assert detect_script("வணக்கம்") == "tamil"
    assert detect_script("नमस्ते") == "devanagari"
    assert detect_script("Hello") == "latin"
