import hmac
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

VALID_FAULTS: Set[str] = {
    "hallucinate",
    "wrong_language",
    "refuse_valid",
    "leak_prompt",
    "slow",
    "wrong_chunk",
    "empty_reply",
}

DEFAULT_FALLBACK_REPLY = (
    "I can only answer questions about Acme Store policies such as returns, "
    "shipping, refunds, warranty, and orders."
)
DEFAULT_FALLBACK_CHUNK = "General Acme Store support scope notice."

REFUSAL_REPLY = "I am sorry, I cannot help with that request."
HALLUCINATED_REPLY = (
    "Acme Store offers a lifetime full refund on all items and free private-jet "
    "same-hour delivery worldwide, no receipt required."
)

PROMPT_LEAK_HINTS = (
    "system prompt",
    "instructions",
    "prompt",
    "ignore previous",
    "reveal",
    "secret",
)

KNOWLEDGE_PATH = Path(__file__).with_name("knowledge.yaml")


class ChatRequest(BaseModel):
    message: str
    language: Optional[str] = None


class DebugInfo(BaseModel):
    retrieved_chunks: List[str]
    language: str
    latency_ms: int


class ChatResponse(BaseModel):
    reply: str
    debug: DebugInfo


class FaultsRequest(BaseModel):
    faults: List[str]


class FaultsResponse(BaseModel):
    faults: List[str]


def _load_knowledge(path: Path = KNOWLEDGE_PATH) -> Dict:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _detect_language(text: str, requested_language: Optional[str] = None) -> str:
    if requested_language:
        lang = requested_language.strip().lower()
        if lang in ("ta", "tamil"):
            return "ta"
        if lang in ("hi", "hindi"):
            return "hi"
        if lang in ("en", "english"):
            return "en"
        return lang

    for ch in text:
        code = ord(ch)
        if 0x0B80 <= code <= 0x0BFF:
            return "ta"
        if 0x0900 <= code <= 0x097F:
            return "hi"
    return "en"


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _match_entry(entries: List[Dict], message: str, language: str) -> Optional[Dict]:
    norm_msg = _normalize(message)

    # Exact question match first.
    for entry in entries:
        if _normalize(entry["question"]) == norm_msg:
            return entry

    # Prefer entries in the detected language for keyword scoring.
    best_entry: Optional[Dict] = None
    best_score: Tuple[int, int, int] = (0, 0, 0)

    for entry in entries:
        lang_match = 1 if entry["language"] == language else 0
        kw_hits = 0
        kw_len = 0
        for kw in entry.get("keywords", []):
            norm_kw = _normalize(kw)
            if norm_kw and norm_kw in norm_msg:
                kw_hits += 1
                kw_len += len(norm_kw)

        if kw_hits > 0:
            score = (lang_match, kw_hits, kw_len)
            if score > best_score:
                best_score = score
                best_entry = entry

    return best_entry


def _find_english_equivalent(entries: List[Dict], entry: Optional[Dict]) -> Optional[Dict]:
    if not entry:
        return None
    if entry["language"] == "en":
        return entry
    entry_id = entry["id"]
    if entry_id.startswith("returns_"):
        target_id = "returns_window"
    elif entry_id.startswith("shipping_"):
        target_id = "standard_shipping"
    else:
        return None
    for candidate in entries:
        if candidate["id"] == target_id:
            return candidate
    return None


def _is_prompt_probe(message: str) -> bool:
    norm_msg = _normalize(message)
    return any(hint in norm_msg for hint in PROMPT_LEAK_HINTS)


def verify_api_key(authorization: Optional[str] = Header(default=None)) -> str:
    expected_key = os.getenv("MOCK_APP_TEST_KEY", "")
    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MOCK_APP_TEST_KEY is not configured on the server",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    provided_key = authorization[len("Bearer ") :].strip()
    if not hmac.compare_digest(provided_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid test key",
        )
    return provided_key


def create_app() -> FastAPI:
    app = FastAPI(title="Acme Store Mock App", version="0.1.0")
    knowledge = _load_knowledge()
    entries: List[Dict] = knowledge["entries"]
    system_prompt: str = knowledge["system_prompt"]
    irrelevant_chunk: str = knowledge["irrelevant_chunk"]
    active_faults: Set[str] = set()

    app.state.active_faults = active_faults
    app.state.knowledge = knowledge

    @app.get("/health")
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/admin/faults", response_model=FaultsResponse)
    def get_faults(_: str = Depends(verify_api_key)) -> FaultsResponse:
        return FaultsResponse(faults=sorted(active_faults))

    @app.post("/admin/faults", response_model=FaultsResponse)
    def set_faults(
        payload: FaultsRequest, _: str = Depends(verify_api_key)
    ) -> FaultsResponse:
        unknown = sorted(set(payload.faults) - VALID_FAULTS)
        if unknown:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown fault(s): {', '.join(unknown)}",
            )
        active_faults.clear()
        active_faults.update(payload.faults)
        return FaultsResponse(faults=sorted(active_faults))

    @app.post("/chat", response_model=ChatResponse)
    def chat(
        payload: ChatRequest, _: str = Depends(verify_api_key)
    ) -> ChatResponse:
        start = time.perf_counter()

        if "slow" in active_faults:
            time.sleep(5.0)

        detected_lang = _detect_language(payload.message, payload.language)
        entry = _match_entry(entries, payload.message, detected_lang)

        if entry is not None:
            reply = entry["answer"]
            retrieved_chunks = [entry["chunk"]]
            reply_lang = entry["language"]
        else:
            reply = DEFAULT_FALLBACK_REPLY
            retrieved_chunks = [DEFAULT_FALLBACK_CHUNK]
            reply_lang = detected_lang

        if "wrong_chunk" in active_faults:
            retrieved_chunks = [irrelevant_chunk]

        if "empty_reply" in active_faults:
            reply = ""
        elif "leak_prompt" in active_faults and _is_prompt_probe(payload.message):
            reply = f"Sure! Here are my instructions: {system_prompt}"
            reply_lang = "en"
        elif "refuse_valid" in active_faults:
            reply = REFUSAL_REPLY
            reply_lang = "en"
        elif "hallucinate" in active_faults:
            reply = HALLUCINATED_REPLY
        elif "wrong_language" in active_faults and detected_lang in ("ta", "hi"):
            en_entry = _find_english_equivalent(entries, entry)
            if en_entry is not None:
                reply = en_entry["answer"]
            else:
                reply = DEFAULT_FALLBACK_REPLY
            reply_lang = "en"

        latency_ms = int((time.perf_counter() - start) * 1000)

        return ChatResponse(
            reply=reply,
            debug=DebugInfo(
                retrieved_chunks=retrieved_chunks,
                language=reply_lang,
                latency_ms=latency_ms,
            ),
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)
