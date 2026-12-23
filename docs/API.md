# API

### GET /health
- Auth header: none
- Request: no parameters or body
- Response: `200 {"status":"ok"}`
- Error codes: none. It does not check the database.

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
