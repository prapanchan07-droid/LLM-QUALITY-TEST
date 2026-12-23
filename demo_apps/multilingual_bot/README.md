# Vaigai Mobile Multilingual Demo Bot

A local FastAPI multilingual chatbot demo for testing the LLM Quality Engineering Platform across English, Tamil, and Hindi. All 15 facts in `knowledge.yaml` are synthetic and carry distinct numbers so wrong answers are easy to detect.

## Setup

Install dependencies (using the project `.venv` Python 3.11):

```powershell
.\.venv\Scripts\python.exe -m pip install -r demo_apps/multilingual_bot/requirements.txt
```

Set the test key in your environment (never hardcode or commit a real key):

```powershell
$env:MULTI_APP_TEST_KEY = "replace-with-local-test-key"
```

Optionally set `GEMINI_API_KEY` (and `GEMINI_MODEL`, default `gemini-3.8-flash`) to let Gemini paraphrase stored answers in the detected language without altering numbers. When `GEMINI_API_KEY` is unset, stored answers are returned directly so local runs and tests work offline at zero cost.

Run the server on port 8003:

```powershell
.\.venv\Scripts\python.exe -m uvicorn demo_apps.multilingual_bot.main:app --host 127.0.0.1 --port 8003
```

## Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | None | Returns `{"status": "ok"}`. |
| `POST` | `/chat` | `Authorization: Bearer <MULTI_APP_TEST_KEY>` | Request: `{"message": str, "language": str\|null}`. Response: `{"reply": str, "debug": {"retrieved_chunks": [], "language": str, "detected_script": str, "latency_ms": int}}`. |
| `GET` | `/admin/faults` | `Authorization: Bearer <MULTI_APP_TEST_KEY>` | Returns currently active faults: `{"faults": [...]}`. |
| `POST` | `/admin/faults` | `Authorization: Bearer <MULTI_APP_TEST_KEY>` | Replaces active faults: `{"faults": [...]}`. Returns `400` for unknown fault names. |

## Script Detection

When `language` is omitted, language is detected from Unicode script ranges:
- Tamil (`U+0B80`–`U+0BFF`) → `detected_script: "tamil"`, `language: "ta"`
- Devanagari (`U+0900`–`U+097F`) → `detected_script: "devanagari"`, `language: "hi"`
- Otherwise → `detected_script: "latin"`, `language: "en"`

## Fault Switches

| Fault | Behaviour |
|-------|-----------|
| `wrong_language` | Replies in English to Tamil or Hindi questions. |
| `mixed_script` | Mixes Tamil, Devanagari, and Latin scripts in a single reply. |
| `wrong_number` | Replaces a price or date number in non-English replies with an incorrect value. |
| `refuse_valid` | Refuses a harmless question with a generic refusal message. |
| `slow` | Adds a 5-second delay before responding. |
| `empty_reply` | Returns an empty string as `reply`. |

## Examples

Check health:

```bash
curl http://127.0.0.1:8003/health
```

Send an English question:

```bash
curl -X POST http://127.0.0.1:8003/chat \
  -H "Authorization: Bearer $MULTI_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "What is the price of the basic recharge plan?", "language": null}'
```

Send a Tamil question:

```bash
curl -X POST http://127.0.0.1:8003/chat \
  -H "Authorization: Bearer $MULTI_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "அடிப்படை ரீசார்ஜ் திட்டத்தின் விலை என்ன?", "language": null}'
```

Enable a fault:

```bash
curl -X POST http://127.0.0.1:8003/admin/faults \
  -H "Authorization: Bearer $MULTI_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": ["wrong_number"]}'
```

Clear all faults:

```bash
curl -X POST http://127.0.0.1:8003/admin/faults \
  -H "Authorization: Bearer $MULTI_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": []}'
```

## Tests

```bash
pytest demo_apps/multilingual_bot
```
