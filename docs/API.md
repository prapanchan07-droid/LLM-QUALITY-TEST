# API

### GET /health
- Auth header: none
- Request: no parameters or body
- Response: `200 {"status":"ok"}`
- Error codes: none. It does not check the database.

## Runs API (T04)

No authentication yet: serve on 127.0.0.1 only. All ids are UUIDs. `503` if `DATABASE_URL` is unset; `422` for an invalid body or id.

### POST /apps
- Request: `{"name", "endpoint_url", "auth_env_var", "profile": {}}`
- `auth_env_var` is the NAME of the variable holding the test key: `QE_API_KEY` or ending `_TEST_KEY`.
- `profile.http` may override field mapping: `{"request": {"message": "message", "language": "language"}, "response": {"reply": "reply", "debug": "debug"}}`. Request maps case-input keys to request fields; response values are dotted paths (`choices.0.message.content`).
- Response: `201 {"id"}`

### POST /apps/{id}/versions
- Request: `{"label", "notes": null}`
- Response: `201 {"id"}`; `404` unknown app; `409` label already used

### POST /runs
- Request: `{"app_version_id", "suite_id", "repeats": 1, "seed": null, "temperature": null, "config": {}}` (`repeats` 1 to 20)
- `config.model` and `config.prompt_version` fill those `runs` columns; `dataset_version` is a hash of the suite's cases. `seed` and `temperature` are recorded, not sent to the app.
- Response: `202 {"id", "status": "pending"}`; the run continues in the background. `422` unknown version or suite, or suite of another app.

### GET /runs/{id}
- Response: the `runs` row plus `"counts": {"results", "errors"}`. `status`: `pending`, `running`, `completed`, `failed`. A run with case errors is still `completed`. `404` unknown run.

### GET /runs/{id}/results
- Response: list of `results` rows: `test_case_id`, `repeat_index`, `response {"text", "raw", "debug"}`, `latency_ms`, `error`. `404` unknown run.

## Internal: llm_client

Every platform LLM call goes through `backend/app/core/llm_client.py`. Send synthetic data only.

```python
from app.core.llm_client import complete
result = complete(prompt, system=None, json_schema=None, purpose="judge", seed=None)
```

- `purpose` is `"judge"` or `"generate"`; it picks the model and temperature from `models.yaml`.
- Returns `LLMResult(text, data, provider, model, temperature, input_tokens, output_tokens, cached)`. `data` is the parsed, schema-checked JSON when `json_schema` is given.
- Raises `BudgetExceeded`, `InvalidJSON` (invalid twice) or `AllProvidersFailed`, all subclasses of `LLMError`.
- Cache: `backend/.llm_cache/`, keyed on prompt, system, schema and seed. NOT on purpose, provider or model: delete the folder after changing models.
- Budget: per run = per client object (`get_client().budget.reset_run()` starts a new run); per day = UTC, shared through `budget.sqlite`. Each attempt, including retries, counts.
- Calls block; from async code use `asyncio.to_thread`.
- Tests: build `LLMClient` with `FakeProvider` (see `tests/test_llm_client.py`).

## Entry template
### METHOD /path
- Auth header:
- Request:
- Response:
- Error codes:
