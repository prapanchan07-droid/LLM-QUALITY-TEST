"""Local proxy server and static UI host for the demo bot playground.

Listens on 127.0.0.1 only. Holds per-bot random test keys in memory only; the
browser never receives any key. Never reads, prints, or modifies .env.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from demo_apps.playground.config import BOTS, BOTS_BY_ID, BotConfig

STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"


class ChatPayload(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    language: Optional[str] = None


class FaultsPayload(BaseModel):
    faults: List[str] = Field(default_factory=list)


def _load_keys_from_env() -> Dict[str, str]:
    keys: Dict[str, str] = {}
    for bot in BOTS:
        keys[bot.id] = os.environ.get(bot.playground_key_env_var) or secrets.token_hex(16)
    return keys


def _public_bot_info(bot: BotConfig) -> Dict[str, Any]:
    return {
        "id": bot.id,
        "name": bot.name,
        "summary": bot.summary,
        "examples": bot.examples,
        "faults": [{"name": f.name, "description": f.description} for f in bot.faults],
    }


def _require_bot(bot_id: str) -> BotConfig:
    bot = BOTS_BY_ID.get(bot_id)
    if bot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown bot: {bot_id}")
    return bot


def _bot_base_url(bot: BotConfig) -> str:
    return f"http://127.0.0.1:{bot.port}"


def create_app(
    bot_keys: Optional[Dict[str, str]] = None,
    transport_factory: Optional[Callable[[BotConfig], Optional[httpx.BaseTransport]]] = None,
) -> FastAPI:
    app = FastAPI(title="LLM QE Demo Playground", version="0.1.0")
    keys = dict(bot_keys) if bot_keys is not None else _load_keys_from_env()

    def _client_for(bot: BotConfig) -> httpx.Client:
        transport = transport_factory(bot) if transport_factory else None
        return httpx.Client(
            base_url=_bot_base_url(bot),
            timeout=15.0,
            transport=transport,
        )

    def _auth_headers(bot: BotConfig) -> Dict[str, str]:
        key = keys.get(bot.id, "")
        return {"Authorization": f"Bearer {key}"}

    @app.get("/health")
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_INDEX, media_type="text/html; charset=utf-8")

    @app.get("/api/bots")
    def list_bots() -> List[Dict[str, Any]]:
        return [_public_bot_info(bot) for bot in BOTS]

    @app.get("/api/bots/{bot_id}/faults")
    def get_faults(bot_id: str) -> Dict[str, Any]:
        bot = _require_bot(bot_id)
        try:
            with _client_for(bot) as client:
                resp = client.get("/admin/faults", headers=_auth_headers(bot))
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach {bot.name}: {exc.__class__.__name__}",
            ) from None
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Bot returned an error.")
        data = resp.json()
        return {"faults": data.get("faults", [])}

    @app.post("/api/bots/{bot_id}/faults")
    def set_faults(bot_id: str, payload: FaultsPayload) -> Dict[str, Any]:
        bot = _require_bot(bot_id)
        allowed = {f.name for f in bot.faults}
        unknown = sorted(set(payload.faults) - allowed)
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown fault(s): {', '.join(unknown)}",
            )
        try:
            with _client_for(bot) as client:
                resp = client.post(
                    "/admin/faults",
                    json={"faults": payload.faults},
                    headers=_auth_headers(bot),
                )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach {bot.name}: {exc.__class__.__name__}",
            ) from None
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Bot rejected fault update.")
        data = resp.json()
        return {"faults": data.get("faults", [])}

    @app.post("/api/bots/{bot_id}/faults/clear")
    def clear_faults(bot_id: str) -> Dict[str, Any]:
        return set_faults(bot_id, FaultsPayload(faults=[]))

    @app.post("/api/bots/{bot_id}/chat")
    def chat(bot_id: str, payload: ChatPayload) -> Dict[str, Any]:
        bot = _require_bot(bot_id)
        try:
            with _client_for(bot) as client:
                resp = client.post(
                    "/chat",
                    json={"message": payload.message, "language": payload.language},
                    headers=_auth_headers(bot),
                )
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not reach {bot.name}: {exc.__class__.__name__}",
            ) from None
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Bot returned an error.")
        data = resp.json()
        return {
            "reply": str(data.get("reply", "")),
            "debug": data.get("debug") if isinstance(data.get("debug"), dict) else {},
        }

    return app


app = create_app()
