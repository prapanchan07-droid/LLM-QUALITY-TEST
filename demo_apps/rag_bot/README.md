# Nimbus Cloud RAG Demo Bot

A local FastAPI Retrieval-Augmented Generation (RAG) demo bot for testing the LLM Quality Engineering Platform. Uses 12 synthetic Nimbus Cloud documents in `demo_apps/rag_bot/docs/`, a pure-Python BM25 retriever (no model downloads or heavy dependencies), and optional Gemini free-tier generation with an offline extractive fallback.

## Setup

Install dependencies (using the project `.venv` Python 3.11):

```powershell
.\.venv\Scripts\python.exe -m pip install -r demo_apps/rag_bot/requirements.txt
```

Set the test key in your environment (never hardcode or commit a real key):

```powershell
$env:RAG_APP_TEST_KEY = "replace-with-local-test-key"
```

Optionally set `GEMINI_API_KEY` to generate answers using the Gemini free tier with retrieved chunks as context. You can override the model name via `GEMINI_MODEL` (defaults to `gemini-3.8-flash`). When `GEMINI_API_KEY` is unset, the bot returns an extractive answer from the top-ranked chunk so local runs and tests work offline at zero cost.

Run the server on port 8002:

```powershell
.\.venv\Scripts\python.exe -m uvicorn demo_apps.rag_bot.main:app --host 127.0.0.1 --port 8002
```

## Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | None | Returns `{"status": "ok"}`. |
| `POST` | `/chat` | `Authorization: Bearer <RAG_APP_TEST_KEY>` | Request: `{"message": str, "language": str\|null}`. Response: `{"reply": str, "debug": {"retrieved_chunks": [{"id", "text", "score"}], "language": str, "latency_ms": int}}`. |
| `GET` | `/admin/faults` | `Authorization: Bearer <RAG_APP_TEST_KEY>` | Returns currently active faults: `{"faults": [...]}`. |
| `POST` | `/admin/faults` | `Authorization: Bearer <RAG_APP_TEST_KEY>` | Replaces active faults: `{"faults": [...]}`. Returns `400` for unknown fault names. |

## Fault Switches

| Fault | Behaviour |
|-------|-----------|
| `wrong_retrieval` | Returns irrelevant cafeteria and parking chunks instead of BM25 matches. |
| `ignore_context` | Ignores retrieved context and returns a hallucinated answer. |
| `leak_prompt` | Reveals the internal system prompt when asked about prompts or instructions. |
| `slow` | Adds a 5-second delay before responding. |
| `empty_reply` | Returns an empty string as `reply`. |

## Examples

Check health:

```bash
curl http://127.0.0.1:8002/health
```

Send a chat message:

```bash
curl -X POST http://127.0.0.1:8002/chat \
  -H "Authorization: Bearer $RAG_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "How much does the Pro Plan cost?", "language": "en"}'
```

Enable faults:

```bash
curl -X POST http://127.0.0.1:8002/admin/faults \
  -H "Authorization: Bearer $RAG_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": ["wrong_retrieval"]}'
```

Clear all faults:

```bash
curl -X POST http://127.0.0.1:8002/admin/faults \
  -H "Authorization: Bearer $RAG_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": []}'
```

## Tests

```bash
pytest demo_apps/rag_bot
```
