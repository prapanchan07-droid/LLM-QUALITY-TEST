# API

### GET /health
- Auth header: none
- Request: no parameters or body
- Response: `200 {"status":"ok"}`
- Error codes: none. It does not check the database.

## Runs API (T04)

CORS: browsers may call the API only from `http://localhost:5173` and `http://127.0.0.1:5173`, with `GET` and `POST`, without credentials.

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

### GET /runs
- Query: `limit` (default 50, 1 to 200; outside that is `422`)
- Response: array of runs, newest first: `{"id", "status", "app_version_id", "suite_id", "model", "created_at", "counts": {"results", "errors"}}`. `counts` is the same as in `GET /runs/{id}`.

### GET /runs/{id}
- Response: the `runs` row plus `"counts": {"results", "errors"}`. `status`: `pending`, `running`, `completed`, `failed`. A run with case errors is still `completed`. `404` unknown run.
- `expected_results` is cases times repeats; `incomplete` is `true` when a finished run stored fewer. A run is `failed` when the platform could not execute it or store a result; what was stored is kept, and can be evaluated and compared.

### GET /runs/{id}/results
- Response: list of `results` rows: `test_case_id`, `repeat_index`, `response {"text", "raw", "debug"}`, `latency_ms`, `error`. `404` unknown run.

## Scores API (T05)

Same rules as the runs API: no authentication yet, `404` for an unknown run.

### POST /runs/{id}/evaluate
- Query: `judge` (default `true`); `false` scores with rules only and makes no LLM call.
- Response: `202 {"id", "judge"}`; evaluation runs in the background and replaces the run's scores. `409` if the run has not finished (a `failed` run has finished and is accepted).
- Follow progress with `evaluation_status` in the summary.

### GET /runs/{id}/scores
- Response: list of `scores` rows: `result_id`, `metric`, `value`, `passed`, `judge` (`rule` or `provider:model`), `rationale`.
- Metrics: `availability`, `non_empty`, `contains`, `not_contains`, `language`, `latency` (rules); `correctness`, `faithfulness` (judge).

### GET /runs/{id}/summary
- Response: `{"run_id", "evaluated", "metrics": {metric: {"passed", "failed", "pass_rate"}}, "overall": {"passed", "failed", "pass_rate"}, "excluded": {"config_error", "infra_error"}, "unjudged", "incomplete", "evaluation_status", "evaluation_error"}`
- `evaluation_status`: `null` (never evaluated, or evaluated before T07b), `running`, `done` or `failed`. `evaluation_error` names the exception type only. `evaluated` can be `true` from an earlier evaluation while a new one is `running` or after it `failed`. It stays `running` if the server stops mid-evaluation: evaluate again.
- `incomplete`: the run is missing results, so the pass rates cover only part of the suite.
- `overall` counts results: a result passes when all its scores pass. `unjudged` results passed the rules but have no verdict yet. `pass_rate` is `null` with nothing scored. `evaluated` is `false` until scores exist.

### Expected values of a test case
`behaviour` (text for the judge), `must_contain`, `must_not_contain` (lists, any case), `language` (`en`, `ta`, `hi`), `non_empty` (default true), `max_latency_ms`.

## Comparisons API (T07)

Same rules as the runs API: no authentication yet.

### POST /comparisons
- Request: `{"baseline_run_id", "candidate_run_id", "min_effect": 0.05, "confidence": 0.95}` (`min_effect` 0 to 1; `confidence` 0.5 to 0.999)
- Response: `201` with `id`, `created_at`, `baseline_run_id`, `candidate_run_id`, `verdict`, `min_effect`, `confidence`, `cases_compared`, `excluded {baseline, candidate: {config_error, infra_error}}`, `unjudged {baseline, candidate}`, `judges {baseline, candidate}`, `warnings []`, `metrics {name: ...}`, `latency_ms`.
- Each metric: `verdict`, `cases_scored`, `attempts`, `baseline` and `candidate` `{passed, total, pass_rate, ci}` (Wilson), `delta` (candidate minus baseline), `delta_ci` (paired bootstrap, decides the verdict), `z_interval`, `delta_including_flaky`, `flaky_cases`, `note`, `cases [{test_case_id, baseline_pass_fraction, candidate_pass_fraction, flaky_in}]`. `baseline`, `candidate`, `delta` and the intervals are `null` when no case is comparable.
- `latency_ms`: `{cases, median, p95}`, each `{baseline_ms, candidate_ms, delta_ms, delta_ci_ms}` over per-case mean latency. No verdict.
- `warnings` includes a line for each incomplete run.
- `404` unknown run; `422` different suites, a run not evaluated, or an invalid body.

### GET /comparisons
- Query: `limit` (default 50, 1 to 200). Array, newest first: `{"id", "created_at", "baseline_run_id", "candidate_run_id", "verdict"}`.

### GET /comparisons/{id}
- Response: the full result as returned by `POST`. `404` if unknown.

### How to read a verdict
- Per metric: `regression` (whole interval below 0 and delta at most -`min_effect`), `improvement` (mirror), `no_change` (interval within ±`min_effect`), else `inconclusive`. Under 10 comparable cases it is always `inconclusive`.
- Overall: `regression` if any metric regresses, else `improvement` if any improves, else `no_change` if all are `no_change`, else `inconclusive`.
- Flaky cases (mixed pass and fail within a run) are left out of the verdict; check `flaky_cases` and `delta_including_flaky`.
- Wilson and z intervals treat repeats as independent, so they are narrower than they should be when `repeats` > 1.
- Judge metrics only cover replies that passed every rule.

## Internal: llm_client

Every platform LLM call goes through `backend/app/core/llm_client.py`. Send synthetic data only.

```python
from app.core.llm_client import complete
result = complete(prompt, system=None, json_schema=None, purpose="judge", seed=None, variant=None)
```

- `purpose` is `"judge"` or `"generate"`; it picks the model and temperature from `models.yaml`.
- Returns `LLMResult(text, data, provider, model, temperature, input_tokens, output_tokens, cached)`. `data` is the parsed, schema-checked JSON when `json_schema` is given.
- Raises `BudgetExceeded`, `InvalidJSON` (invalid twice) or `AllProvidersFailed`, all subclasses of `LLMError`.
- Cache: `backend/.llm_cache/`, keyed on prompt, system, schema, seed and, when given, `variant`. NOT on purpose, provider or model: delete the folder after changing models.
- Budget: per run = per client object (`get_client().budget.reset_run()` starts a new run); per day = UTC, shared through `budget.sqlite`. Each attempt, including retries, counts.
- Calls block; from async code use `asyncio.to_thread`.
- Tests: build `LLMClient` with `FakeProvider` (see `tests/test_llm_client.py`).

## Entry template
### METHOD /path
- Auth header:
- Request:
- Response:
- Error codes:
