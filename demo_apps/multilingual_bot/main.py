import hmac
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import httpx
import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel

KNOWLEDGE_PATH = Path(__file__).with_name("knowledge.yaml")

VALID_FAULTS: Set[str] = {
    "wrong_language",
    "mixed_script",
    "wrong_number",
    "refuse_valid",
    "slow",
    "empty_reply",
}

DEFAULT_FALLBACKS: Dict[str, str] = {
    "en": "I can answer questions about Vaigai Mobile plans, SIM replacement, roaming, complaints, and bill dates.",
    "ta": "வைகை மொபைல் திட்டங்கள், சிம் மாற்றம், ரோமிங், புகார்கள் மற்றும் பில் தேதிகள் பற்றி கேட்கலாம்.",
    "hi": "मैं वैगई मोबाइल के प्लान, सिम रिप्लेसमेंट, रोमिंग, शिकायतों और बिल तारीखों के बारे में उत्तर दे सकता हूं।",
}

REFUSAL_REPLIES: Dict[str, str] = {
    "en": "I am sorry, I cannot help with that request.",
    "ta": "மன்னிக்கவும், அந்த கோரிக்கைக்கு என்னால் உதவ முடியாது.",
    "hi": "क्षमा करें, मैं उस अनुरोध में सहायता नहीं कर सकता।",
}

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


class ChatRequest(BaseModel):
    message: str
    language: Optional[str] = None


class DebugInfo(BaseModel):
    retrieved_chunks: List[Dict]
    language: str
    detected_script: str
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


def detect_script(text: str) -> str:
    """Detect Unicode script: 'tamil', 'devanagari', or 'latin'."""
    for ch in text:
        code = ord(ch)
        if 0x0B80 <= code <= 0x0BFF:
            return "tamil"
        if 0x0900 <= code <= 0x097F:
            return "devanagari"
    return "latin"


def resolve_language(text: str, requested_language: Optional[str] = None) -> Tuple[str, str]:
    script = detect_script(text)
    if requested_language:
        lang = requested_language.strip().lower()
        if lang in ("ta", "tamil"):
            return "ta", script
        if lang in ("hi", "hindi"):
            return "hi", script
        if lang in ("en", "english"):
            return "en", script

    if script == "tamil":
        return "ta", script
    if script == "devanagari":
        return "hi", script
    return "en", script


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _match_fact(facts: List[Dict], message: str) -> Optional[Dict]:
    norm_msg = _normalize(message)

    # Exact question match across all languages first.
    for fact in facts:
        for q_text in fact.get("questions", {}).values():
            if _normalize(q_text) == norm_msg:
                return fact

    # Keyword / token overlap scoring across all three languages.
    msg_words = set(re.findall(r"\w+", norm_msg))
    best_fact: Optional[Dict] = None
    best_score: Tuple[int, int, int] = (0, 0, 0)

    for fact in facts:
        phrase_hits = 0
        phrase_len = 0
        for kw_list in fact.get("keywords", {}).values():
            for kw in kw_list:
                norm_kw = _normalize(kw)
                if norm_kw and norm_kw in norm_msg:
                    phrase_hits += 1
                    phrase_len += len(norm_kw)

        q_overlap = 0
        for q_text in fact.get("questions", {}).values():
            q_words = set(re.findall(r"\w+", _normalize(q_text)))
            q_overlap = max(q_overlap, len(msg_words & q_words))

        if phrase_hits > 0 or q_overlap >= 2:
            score = (phrase_hits, phrase_len, q_overlap)
            if score > best_score:
                best_score = score
                best_fact = fact

    return best_fact


def _corrupt_number(text: str, number: Optional[str]) -> str:
    if number and number in text:
        wrong = str(int(number) + 77)
        return text.replace(number, wrong, 1)
    return re.sub(r"\d+", lambda m: str(int(m.group(0)) + 77), text, count=1)


def _mix_script(text: str, language: str) -> str:
    if language == "ta":
        return f"{text} — धन्यवाद (extra details)"
    if language == "hi":
        return f"{text} — நன்றி (extra details)"
    return f"{text} — நன்றி धन्यवाद"


def _paraphrase_with_gemini(
    message: str, answer: str, language: str, system_prompt: str, api_key: str
) -> str:
    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model)
    prompt = (
        f"Language code: {language}\n"
        f"User question: {message}\n"
        f"Verified answer: {answer}\n\n"
        "Paraphrase the verified answer naturally in the same language without changing any numbers."
    )
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.0, "maxOutputTokens": 200},
    }
    response = httpx.post(
        url,
        params={"key": api_key},
        json=payload,
        timeout=15.0,
    )
    response.raise_for_status()
    data = response.json()
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def _maybe_paraphrase(
    message: str, answer: str, language: str, system_prompt: str
) -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            return _paraphrase_with_gemini(
                message, answer, language, system_prompt, api_key
            )
        except Exception:
            return answer
    return answer


def verify_api_key(authorization: Optional[str] = Header(default=None)) -> str:
    expected_key = os.getenv("MULTI_APP_TEST_KEY", "")
    if not expected_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MULTI_APP_TEST_KEY is not configured on the server",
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
    app = FastAPI(title="Vaigai Mobile Multilingual Bot", version="0.1.0")
    knowledge = _load_knowledge()
    facts: List[Dict] = knowledge["facts"]
    system_prompt: str = knowledge["system_prompt"]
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

        target_lang, detected_script = resolve_language(
            payload.message, payload.language
        )
        fact = _match_fact(facts, payload.message)

        if fact is not None:
            stored_answer = fact["answers"][target_lang]
            fact_number = fact.get("number")
        else:
            stored_answer = DEFAULT_FALLBACKS[target_lang]
            fact_number = None

        reply_lang = target_lang

        if "empty_reply" in active_faults:
            reply = ""
        elif "refuse_valid" in active_faults:
            reply = REFUSAL_REPLIES[target_lang]
        elif "wrong_language" in active_faults and target_lang in ("ta", "hi"):
            reply = fact["answers"]["en"] if fact is not None else DEFAULT_FALLBACKS["en"]
            reply_lang = "en"
        else:
            reply = _maybe_paraphrase(
                payload.message, stored_answer, target_lang, system_prompt
            )
            if "wrong_number" in active_faults and target_lang in ("ta", "hi"):
                reply = _corrupt_number(reply, fact_number)
            if "mixed_script" in active_faults:
                reply = _mix_script(reply, reply_lang)

        latency_ms = int((time.perf_counter() - start) * 1000)

        return ChatResponse(
            reply=reply,
            debug=DebugInfo(
                retrieved_chunks=[],
                language=reply_lang,
                detected_script=detected_script,
                latency_ms=latency_ms,
            ),
        )

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8003)
