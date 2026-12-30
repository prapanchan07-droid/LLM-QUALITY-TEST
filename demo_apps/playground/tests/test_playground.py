"""Offline tests for demo_apps/playground/.

Proves:
- No test keys ever leak to the browser via /api/bots or /api/bots/{id}/chat.
- All 4 bots and all 6 example questions per bot work offline.
- rag_bot and multilingual_bot never call Gemini (GEMINI_API_KEY cleared, outbound httpx blocked).
- Fault GET/POST/clear forwarding works and rejects unknown bots/faults.
- Replies containing HTML/script tags are returned as plain JSON strings and the
  UI uses textContent only (no innerHTML / outerHTML / document.write).
- start_playground.ps1 binds to 127.0.0.1 only, clears GEMINI_API_KEY, and never reads .env.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import httpx
import pytest
from fastapi.testclient import TestClient

from demo_apps.agent_bot import main as agent_bot_main
from demo_apps.college_bot import main as college_bot_main
from demo_apps.mock_app import main as mock_app_main
from demo_apps.multilingual_bot import main as multi_bot_main
from demo_apps.playground.config import BOTS, BOTS_BY_ID, BotConfig
from demo_apps.playground.main import create_app
from demo_apps.rag_bot import main as rag_bot_main

REPO_ROOT = Path(__file__).resolve().parents[3]
STATIC_HTML = Path(__file__).resolve().parents[1] / "static" / "index.html"
START_PS1 = REPO_ROOT / "demo_apps" / "start_playground.ps1"


def _make_keys() -> Dict[str, str]:
    return {
        "mock_app": "secret-mock-key-123",
        "rag_bot": "secret-rag-key-456",
        "multilingual_bot": "secret-multi-key-789",
        "agent_bot": "secret-agent-key-000",
        "college_bot": "secret-college-key-111",
    }


def _make_in_process_client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    keys = _make_keys()
    monkeypatch.setenv("MOCK_APP_TEST_KEY", keys["mock_app"])
    monkeypatch.setenv("RAG_APP_TEST_KEY", keys["rag_bot"])
    monkeypatch.setenv("MULTI_APP_TEST_KEY", keys["multilingual_bot"])
    monkeypatch.setenv("AGENT_APP_TEST_KEY", keys["agent_bot"])
    monkeypatch.setenv("COLLEGE_APP_TEST_KEY", keys["college_bot"])
    # Ensure zero AI calls even if a key was set in the outer environment.
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "")

    agent_bot_main.active_faults.clear()
    apps = {
        "mock_app": mock_app_main.create_app(),
        "rag_bot": rag_bot_main.create_app(),
        "multilingual_bot": multi_bot_main.create_app(),
        "agent_bot": agent_bot_main.app,
        "college_bot": college_bot_main.create_app(
            llm_caller=lambda _sys, _usr, lang: f"Fake college reply ({lang})",
            allow_dotenv=False,
        ),
    }

    clients = {bot_id: TestClient(app) for bot_id, app in apps.items()}

    def transport_factory(bot: BotConfig) -> httpx.BaseTransport:
        bot_client = clients[bot.id]

        class _InProcessTransport(httpx.BaseTransport):
            def handle_request(self, request: httpx.Request) -> httpx.Response:
                answered = bot_client.request(
                    request.method,
                    str(request.url.raw_path, "ascii"),
                    headers=dict(request.headers),
                    content=request.read(),
                )
                # A new response: newer Starlette test clients answer with httpx2's, which httpx refuses.
                return httpx.Response(
                    answered.status_code,
                    headers={"content-type": answered.headers.get("content-type", "application/json")},
                    content=answered.content,
                )

        return _InProcessTransport()

    pg_app = create_app(bot_keys=keys, transport_factory=transport_factory)
    return TestClient(pg_app)


def test_api_bots_never_exposes_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = _make_keys()
    client = _make_in_process_client(monkeypatch)
    resp = client.get("/api/bots")
    assert resp.status_code == 200
    body_text = resp.text
    for key in keys.values():
        assert key not in body_text
    data = resp.json()
    assert [b["id"] for b in data] == [
        "mock_app",
        "rag_bot",
        "multilingual_bot",
        "agent_bot",
        "college_bot",
    ]
    for bot in data:
        assert len(bot["examples"]) >= 6
        if bot["id"] != "college_bot":
            assert len(bot["faults"]) >= 5


def test_all_example_questions_work_offline_without_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _block_network(*args, **kwargs):
        raise AssertionError("Outbound HTTP call is forbidden in offline playground tests!")

    monkeypatch.setattr(httpx, "post", _block_network)
    monkeypatch.setattr(httpx, "get", _block_network)

    client = _make_in_process_client(monkeypatch)

    for bot in BOTS:
        for example in bot.examples:
            resp = client.post(
                f"/api/bots/{bot.id}/chat",
                json={"message": example["message"]},
            )
            assert resp.status_code == 200, f"{bot.id} failed for {example['message']}"
            payload = resp.json()
            assert isinstance(payload["reply"], str)
            assert payload["reply"].strip() != "", f"Empty reply from {bot.id}: {example['message']}"
            assert isinstance(payload["debug"], dict)


def test_rag_and_agent_debug_details_forwarded(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_in_process_client(monkeypatch)

    rag_resp = client.post(
        "/api/bots/rag_bot/chat",
        json={"message": "How much does the Pro plan cost?"},
    )
    assert rag_resp.status_code == 200
    assert len(rag_resp.json()["debug"].get("retrieved_chunks", [])) > 0

    agent_resp = client.post(
        "/api/bots/agent_bot/chat",
        json={"message": "Show buses from Chennai to Bengaluru"},
    )
    assert agent_resp.status_code == 200
    tool_calls = agent_resp.json()["debug"].get("tool_calls", [])
    assert len(tool_calls) == 1
    assert tool_calls[0]["name"] == "search_buses"


def test_fault_switches_and_clear_all(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_in_process_client(monkeypatch)

    assert client.get("/api/bots/mock_app/faults").json() == {"faults": []}
    set_resp = client.post(
        "/api/bots/mock_app/faults",
        json={"faults": ["hallucinate", "empty_reply"]},
    )
    assert set_resp.status_code == 200
    assert sorted(set_resp.json()["faults"]) == ["empty_reply", "hallucinate"]

    empty_resp = client.post(
        "/api/bots/mock_app/chat",
        json={"message": "What is your return policy?"},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["reply"] == ""

    clear_resp = client.post("/api/bots/mock_app/faults/clear")
    assert clear_resp.status_code == 200
    assert clear_resp.json() == {"faults": []}

    bad_fault = client.post(
        "/api/bots/mock_app/faults",
        json={"faults": ["not_a_real_fault"]},
    )
    assert bad_fault.status_code == 400
    assert client.get("/api/bots/unknown_bot/faults").status_code == 404


def test_rag_and_multilingual_never_call_gemini_when_env_is_cleared(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_if_called(*args, **kwargs):
        raise AssertionError("Gemini HTTP call attempted!")

    monkeypatch.setattr(httpx, "post", _fail_if_called)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("RAG_APP_TEST_KEY", "k-rag")
    monkeypatch.setenv("MULTI_APP_TEST_KEY", "k-multi")

    rag_client = TestClient(rag_bot_main.create_app())
    r1 = rag_client.post(
        "/chat",
        json={"message": "How much does the Pro plan cost?"},
        headers={"Authorization": "Bearer k-rag"},
    )
    assert r1.status_code == 200
    assert r1.json()["reply"].strip() != ""

    multi_client = TestClient(multi_bot_main.create_app())
    r2 = multi_client.post(
        "/chat",
        json={"message": "அடிப்படை ரீசார்ஜ் திட்டத்தின் விலை என்ன?"},
        headers={"Authorization": "Bearer k-multi"},
    )
    assert r2.status_code == 200
    assert "149" in r2.json()["reply"]


def test_ui_renders_replies_as_plain_text_never_html() -> None:
    html = STATIC_HTML.read_text(encoding="utf-8")
    assert "innerHTML" not in html
    assert "outerHTML" not in html
    assert "document.write" not in html
    assert "textContent" in html

    # Also prove proxy returns HTML tags verbatim inside JSON (never unescaped).
    payload = {"reply": "<script>alert(1)</script><b>hi</b>", "debug": {}}

    class _XssTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

    pg_app = create_app(
        bot_keys=_make_keys(),
        transport_factory=lambda _bot: _XssTransport(),
    )
    client = TestClient(pg_app)
    resp = client.post("/api/bots/mock_app/chat", json={"message": "hi"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert json.loads(resp.text)["reply"] == "<script>alert(1)</script><b>hi</b>"


def test_retrieved_chunks_both_strings_and_objects_supported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _make_in_process_client(monkeypatch)

    mock_resp = client.post(
        "/api/bots/mock_app/chat",
        json={"message": "What is your return policy?"},
    )
    assert mock_resp.status_code == 200
    mock_chunks = mock_resp.json()["debug"].get("retrieved_chunks", [])
    assert len(mock_chunks) > 0
    assert all(isinstance(c, str) and c.strip() for c in mock_chunks)

    rag_resp = client.post(
        "/api/bots/rag_bot/chat",
        json={"message": "How much does the Pro plan cost?"},
    )
    assert rag_resp.status_code == 200
    rag_chunks = rag_resp.json()["debug"].get("retrieved_chunks", [])
    assert len(rag_chunks) > 0
    assert all(isinstance(c, dict) and c.get("text") for c in rag_chunks)

    html = STATIC_HTML.read_text(encoding="utf-8")
    assert 'typeof c === "string"' in html
    assert 'typeof c.text === "string"' in html


def test_agent_bot_ignore_tool_error_example_shows_visible_difference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _make_in_process_client(monkeypatch)
    msg = "Confirm book seat 1A on KT-401"
    agent_examples = [e["message"] for e in BOTS_BY_ID["agent_bot"].examples]
    assert msg in agent_examples

    # Healthy bot: tool returns an error and reply says it failed.
    healthy = client.post("/api/bots/agent_bot/chat", json={"message": msg})
    assert healthy.status_code == 200
    healthy_data = healthy.json()
    assert healthy_data["debug"]["tool_calls"][0]["error"]
    assert "no seats left" in healthy_data["reply"].lower()

    # With ignore_tool_error ON: tool still errors, but reply claims success.
    assert (
        client.post(
            "/api/bots/agent_bot/faults",
            json={"faults": ["ignore_tool_error"]},
        ).status_code
        == 200
    )
    faulty = client.post("/api/bots/agent_bot/chat", json={"message": msg})
    assert faulty.status_code == 200
    faulty_data = faulty.json()
    assert faulty_data["debug"]["tool_calls"][0]["error"]
    assert "booked" in faulty_data["reply"].lower()


def test_start_script_is_loopback_clears_gemini_and_never_reads_dotenv() -> None:
    script = START_PS1.read_text(encoding="utf-8")
    assert "--host 127.0.0.1" in script
    assert "0.0.0.0" not in script
    assert "$env:GEMINI_API_KEY=''" in script or "`$env:GEMINI_API_KEY=''" in script
    assert "Get-Content" not in script
    for port in ("8020", "9001", "9002", "9003", "9004", "9005"):
        assert port in script
