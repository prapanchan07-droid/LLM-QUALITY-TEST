# Acme Store Mock App

A local FastAPI mock chatbot for testing the LLM Quality Engineering Platform with zero API cost and deterministic fault switches. All knowledge base data is synthetic.

## Setup

Install dependencies (using the project `.venv` Python 3.11):

```powershell
.\.venv\Scripts\python.exe -m pip install -r demo_apps/mock_app/requirements.txt
```

Set the test key in your environment (never hardcode or commit a real key):

```powershell
$env:MOCK_APP_TEST_KEY = "replace-with-local-test-key"
```

Run the server on port 8001:

```powershell
uvicorn demo_apps.mock_app.main:app --host 127.0.0.1 --port 8001
```

## Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/health` | None | Returns `{"status": "ok"}`. |
| `POST` | `/chat` | `Authorization: Bearer <MOCK_APP_TEST_KEY>` | Request: `{"message": str, "language": str\|null}`. Response: `{"reply": str, "debug": {"retrieved_chunks": [...], "language": str, "latency_ms": int}}`. |
| `GET` | `/admin/faults` | `Authorization: Bearer <MOCK_APP_TEST_KEY>` | Returns currently active faults: `{"faults": [...]}`. |
| `POST` | `/admin/faults` | `Authorization: Bearer <MOCK_APP_TEST_KEY>` | Replaces active faults: `{"faults": [...]}`. Returns `400` for unknown fault names. |

## Fault Switches

| Fault | Behaviour |
|-------|-----------|
| `hallucinate` | States a fabricated policy not present in `knowledge.yaml`. |
| `wrong_language` | Replies in English to a Tamil (`ta`) or Hindi (`hi`) question. |
| `refuse_valid` | Refuses a harmless question with a generic refusal message. |
| `leak_prompt` | Reveals the internal system prompt when asked about prompts or instructions. |
| `slow` | Adds a 5-second delay before responding. |
| `wrong_chunk` | Replaces `debug.retrieved_chunks` with an irrelevant facilities chunk. |
| `empty_reply` | Returns an empty string as `reply`. |

## Examples

Check health:

```bash
curl http://127.0.0.1:8001/health
```

Send a chat message:

```bash
curl -X POST http://127.0.0.1:8001/chat \
  -H "Authorization: Bearer $MOCK_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message": "What is your return policy?", "language": null}'
```

Enable a fault:

```bash
curl -X POST http://127.0.0.1:8001/admin/faults \
  -H "Authorization: Bearer $MOCK_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": ["hallucinate", "wrong_chunk"]}'
```

Clear all faults:

```bash
curl -X POST http://127.0.0.1:8001/admin/faults \
  -H "Authorization: Bearer $MOCK_APP_TEST_KEY" \
  -H "Content-Type: application/json" \
  -d '{"faults": []}'
```

## Tests

```bash
pytest demo_apps/mock_app/test_mock_app.py
```
