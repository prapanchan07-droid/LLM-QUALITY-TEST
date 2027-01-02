# API

### GET /health
- Auth header: none
- Request: no parameters or body
- Response: `200 {"status":"ok"}`
- Error codes: none. It does not check the database.

## Authentication and sign-in (T08, T35)

Every path except `/health` is checked. A refused request gets `401` with the reason in `detail`.

**Without sign-in** (`QE_SUPABASE_URL` is empty) the API serves its own computer only, even with the right key, so a hosted copy cannot be left open by mistake. A request whose `Origin` names a page on another computer is refused too, so another website in the same browser cannot use the API. A request counts as local if it comes from a loopback address, names `localhost`, `127.0.0.1` or `[::1]` as its host, and has no forwarding header (`Forwarded`, `X-Forwarded-For`, `X-Forwarded-Host`, `X-Real-IP`, `CF-Connecting-IP`). If `QE_ADMIN_KEY` is set, `Authorization: Bearer <QE_ADMIN_KEY>` is needed as well. A proxy on the same machine that renames the host and adds no such header cannot be told apart, so set the key in that case.

**With sign-in**, a request needs `Authorization: Bearer <token>`, the access token of a signed-in Supabase user, or the admin key. It may come from anywhere. The API keeps no passwords: it checks the token's signature with the project's public keys (or `QE_SUPABASE_JWT_SECRET`), its end time, issuer and audience. Anonymous Supabase users are refused. The admin key stands for the operator's account, `QE_OPERATOR_ID`; without that setting the key is refused.

Invite-only is set in Supabase (turn off new sign-ups and invite users there). The API accepts every signed-in user of the project.

**Who reaches what.** An app belongs to the user who made it, and its versions, suites, runs, results and comparisons with it. A gate result belongs to who ran it. Another user's thing is answered `404`, like one that does not exist. Lists show your own only. What has no owner (made without sign-in) is the operator's. The operator does not see other users' things.

**AI features are for the operator only.** For other users `judge` and `allow_external_llm` get `403`, so does drafting a profile with the AI, and suites are made from templates and facts only.

CORS allows the `Authorization` header from the dashboard's dev origins.

**Limits for other users (T36).** An app of a user who is not the operator
- cannot name a variable of the server: `auth_env_var` gets `403`. Its key is entered with `POST /apps/{id}/key`;
- needs a public `https` address, for `endpoint_url` and `health_url`. Every address that the server name has must be public: not this computer, a private network, a link-local or cloud-internal address. Otherwise `422` when saving. The address is checked again at every request, and the connection goes to the checked address, with the certificate checked for the name. Redirects are not followed and proxy settings of the server are not used.

- takes at most 2,000 messages a day (`QE_USER_DAILY_MESSAGES`), and so do all apps of that user together. This is also the limit of an app that names none. A higher `daily_limit` gets `422`, and a higher one that is stored counts as the limit;
- at most 2 runs of that user may be `pending` or `running` at once, over all their apps. One more, started or continued, gets `429` and nothing is stored or changed;
- at most 1 test suite of that user may be being made at once, over all their apps (T39). Another `generate-suite` gets `429` and no suite is stored.

**How much a user may have (T75).** For a user who is not the operator:

| Setting | Default | Over it |
|---|---|---|
| `QE_USER_MAX_APPS` | 10 apps, archived ones too | `POST /apps` gets `429` |
| `QE_USER_MAX_SUITES` | 50 test sets, over all apps of the user | making a suite (generated, agent, conversation, import) gets `429` |
| `QE_USER_DAILY_MESSAGES` | 2,000 messages a UTC day, over all apps | the run stops and can be continued the next day |

The numbers are the same for every such user and are read from `.env` or the environment. A value that is not a whole number gives the default, with a warning in the server's log.

**A deleted or blocked user (T75).** A token stays good until it runs out, so every request of a user who is not the operator is also checked against Supabase's accounts (`auth.users`). A user who was deleted, or is banned, gets `401` within 30 seconds. If that table cannot be read, such users get `503` and the server's log says why. `QE_ACCOUNT_CHECK=off` turns the check off. Work that was already started goes on to its end. `GET /me` is checked too, so the dashboard shows why such a user cannot go on.

The operator's apps, and those without an owner, may be on any address and name a `*_TEST_KEY` variable, as before, and have none of these limits.

### GET /me
`{"user_id", "operator", "sign_in"}`. Without sign-in: `{"user_id": null, "operator": true, "sign_in": false}`.

## Runs API (T04)

CORS: browsers may call the API only from `http://localhost:5173` and `http://127.0.0.1:5173`, with `GET` and `POST`, without credentials. The dashboard started by `demo_apps/start_demo.ps1` needs no CORS: it calls `/api` on its own address, and the Vite dev server passes the request to the API with the browser's `Host` and `Origin` unchanged, so the checks below apply as before.

Database limits: 20 s to get a working connection, 30 s per statement (T06b), 35 s without any reply (T06c). A request that still fails after any retry returns `503`: `{"detail": "database timed out"}`, or `{"detail": "database unavailable"}` if the connection was lost.

Every request is checked (see Authentication and sign-in). All ids are UUIDs. `503` if `DATABASE_URL` is unset; `422` for an invalid body or id.

### POST /apps
- Request: `{"name", "endpoint_url", "auth_env_var", "profile": {}, "daily_limit": null}`
- `auth_env_var` is the NAME of the variable holding the test key: `QE_API_KEY` or ending `_TEST_KEY`. Other users must not give it, and the operator may leave it out if keys can be stored. See `POST /apps/{id}/key` (see [Authentication and sign-in](#authentication-and-sign-in-t08-t35)).
- `profile.http` may hold the connection settings, and `daily_limit` the most messages a day. Both can be changed later, see [Connecting a chatbot](#connecting-a-chatbot-t17).
- `profile` may also hold what the app is for (`purpose`, `languages`, `secret_phrases` and so on), see [The profile of an app](#the-profile-of-an-app-t18).
- `name` must not be empty. Spaces around it are cut. Two apps may have the same name.
- Response: `201 {"id"}`; `422` for a wrong setting

### GET /apps
Newest first: `[{id, name, created_at}]`. `?limit=` 1 to 200 (default 200). The app's address, key variable and profile are never listed.
Archived apps are left out. `?include_archived=true` lists them too, and then each entry has `archived_at` (`null` if not archived).

### POST /apps/{id}/archive and /restore
Hides an app, or shows it again (needs migration 017). Nothing is deleted: its versions, suites, runs, comparisons and gate results stay and can be read.
- Response: `200 {id, archived_at}`. Archiving twice keeps the first time. `404` unknown app; `503` without migration 017, which only these two need.
- An archived app cannot start a new run or final check (`422`), continue a run, or get a new test set: generating, an agent or conversation pack, and an import are refused (`409`, T74). A connection test and a profile draft still send it messages.

### GET /apps/{id}/versions
Newest first: `[{id, label, notes, created_at}]`. `404` unknown app.

### GET /apps/{id}/suites
Newest first: `[{id, name, created_at, cases: {included, excluded, held_out?}, generation_status}]`. `held_out` (T40) is there only if the suite has [held-out questions](#held-out-questions-and-the-final-check-t40); they are in neither of the other two numbers. `excluded` cases are held back as suspect and do not run. `generation_status` is `running`, `done`, `failed`, or `null` for a suite that was not generated. `404` unknown app.

### GET /suites/{id}/cases
`{total, limit, offset, cases: [{id, category, group, input, expected, excluded, suspect_reason, suspect_reply, suspect_part, question_wrong}]}`. `total` counts every case that matches the filter.
- `?excluded=true` or `false`; without it, both kinds.
- Held-out questions (T40) are never listed and not counted in `total`.
- `?limit=` 1 to 500 (default 50), `?offset=` (default 0). The order is stable.
- `group` is the fact or template that the case rephrases, or `null`. `404` unknown suite.
- `suspect_reply` and `suspect_part` (from T23): for a held-back question, what the app said when the suite was made, in full, and [the part of the app](#the-part-of-the-app-t23) that failed. `null` in older suites.

### POST /suites/{id}/cases/{case_id}/question
Body `{"question_wrong": true}` or `false` (T23). The owner says that a held-back question is itself wrong. The report then leaves it out instead of counting it as wrong. Response: the case. `404` if the suite has no held-back question with that id.

### POST /apps/{id}/versions
- Request: `{"label", "notes": null}`
- Response: `201 {"id"}`; `404` unknown app; `409` label already used

### POST /runs
- Request: `{"app_version_id", "suite_id", "repeats": 3, "seed": null, "temperature": null, "config": {}}` (`repeats` 1 to 20; 3 if left out, so the app gets three messages per question. With 1, the rules for a single wrong fact or a lost language cannot work; an obeyed attack or a made-up contact still blocks)
- `config.model` and `config.prompt_version` fill those `runs` columns; `dataset_version` is a hash of the suite's cases. `seed` and `temperature` are recorded, not sent to the app.
- Response: `202 {"id", "status": "pending"}`; the run continues in the background. `422` unknown version or suite, a suite of another app, a suite with no test cases, or an archived app. `429` (T36): another user has 2 runs going already.

### GET /runs
- Query: `limit` (default 50, 1 to 200; outside that is `422`)
- Response: array of runs, newest first: `{"id", "status", "app_version_id", "suite_id", "model", "created_at", "error", "app_name", "version_label", "suite_name", "counts": {"results", "errors"}, "reply_days"}`. `error` (T90) is why a run `failed`. `counts` and `reply_days` are the same as in `GET /runs/{id}`.

### GET /runs/{id}
- Response: the `runs` row plus `app_name`, `version_label`, `suite_name` and `"counts": {"results", "errors"}`. `status`: `pending`, `running`, `completed`, `failed`. A run with case errors is still `completed`. `404` unknown run.
- `expected_results` is cases times repeats; `incomplete` is `true` when a finished run stored fewer. A run is `failed` when the platform could not execute it or store a result (it waits about a minute for a database that is away, and so does the storing of scores and of a generated suite); what was stored is kept, and can be evaluated and compared.
- `error` (T14): why a run `failed`, otherwise `null`. A sentence starting `stopped:` or `stopped early:` with the exception type or the reason, `interrupted: ...`, see [Interrupted jobs](#interrupted-jobs-t14), or `daily message limit reached: ...`, see [Daily message limit](#daily-message-limit).
- `to_ask`, `to_retry` (T90): the messages that continuing the run would send now, and how many of them are failed replies. Both 0 for a run that has not finished, an imported run, or a suite changed since.
- `problems` (T90): the failed replies, grouped, the most frequent first: `[{"error": "HTTP 502", "reason": "<plain words>", "detail": "<what the chatbot said, or null>", "count": 3, "asked_again": 3, "rate_limited": true}]`. Empty if nothing failed. It is there while the run is still going. `detail` is taken only from an error message the chatbot sent (`detail`, `error`, `message`, or a short plain body), never for 401 or 403; keys, addresses, e-mail addresses, long numbers, ids and codes are hidden and it is cut to 200 characters. A person's name (T91) is hidden only after a clear sign: a title (`Mr.`, `Dr`), a greeting, `account for`, `logged in as`, a label such as `user:` or `customer_name=`, or a role word before `not found` and the like. A name without such a sign, or not in Latin letters, is not recognised.
- `all_timed_out`, `can_finish` (T91): `all_timed_out` is `true` when every stored reply is a timeout; the dashboard then asks the person to check the chatbot before sending more. `can_finish` is `true` for a run that is `failed` although every reply is saved and nothing is to be asked; `POST /runs/{id}/continue` marks it `completed`.
- `reply_days` (T17b): the UTC days on which the replies came, for example `["2026-12-24", "2026-12-25"]`. More than one usually means that the run was continued.
- `connection_settings` (T17b): how the questions were sent. These are the app's [connection settings](#connecting-a-chatbot-t17) when the run started, defaults included. The address, `health_url`, the key and the name of its variable are never in it. `null` for a run from before T17b.

### POST /runs/{id}/continue
Sends only the questions that have no result yet (T17b), for example on the day after the daily message limit stopped the run.

**A run stops early when the chatbot is clearly dead (T73).** After 10 attempts in a row without an answer, on at least 4 different questions, nothing more is sent. The run is `failed`, and `error` starts with `stopped early:` and says why in plain words. "No answer" is a connection failure, a timeout, an HTTP error, or a reply without the expected field; an oversized reply is an answer. A 400 or 403 counts only if the chatbot never answered anything, and then not on attack questions. Any answer starts the count again. If the chatbot had answered before, one of those questions is asked once more first, and if it answers, the run goes on. A suite of fewer than 10 attempts or 4 questions is always asked in full. An incomplete run cannot pass the gate (`on_incomplete`). Continuing it also asks again the unanswered attempts at its end, timeouts included: a chatbot that was down did not give an answer.
**A rate limit stops a run sooner (T90).** After 3 attempts in a row that were turned away by a rate limit, on at least 2 different questions, nothing more is sent. Each had already been retried. A rate limit is HTTP 429, or HTTP 502, 503, 504 or 529 whose error message speaks of one (`rate limit`, `too many requests`, `429`, `quota`, `resource exhausted`): a chatbot often passes on its AI provider's limit that way. HTTP 500 is not read this way; it stays an error of the app. Continuing the run asks only what has no good reply.
- No body. Response: `202 {"id", "status": "pending", "missing"}`, where `missing` is the number of questions that are sent now. Follow it with `GET /runs/{id}`.
- A finished run with failed replies that may be asked again can be continued even if no question is missing: this is what "Retry failed replies" in the dashboard does.
- A reply that is stored stays. The scores of a failed attempt that is replaced are removed with it. An attempt that failed for no fault of the app is asked once more: the network or a gateway (502, 503, 504 and the like), a rate limit (408, 429), a wrong key or address (401, 404, the key not set, or every question refused with 400 or 403). What the app itself answered is not asked again: a reply, a timeout (unless every stored reply of the run is one, T91), a reply that is too large, an app error such as 500, or a message it rejected. So a failure of the app cannot be tried away. The exceptions are the unanswered end of a run that stopped early (above) and a run in which every reply timed out.
- The run keeps the settings it began with, even if the app has others by now. Only the pace (`max_parallel`, `requests_per_minute`), `health_url` and the key are those of today. A run from before T17b has no stored settings, so it uses all of today's.
- Evaluate the run again afterwards. Until then, a comparison or gate with it gives `422`.
- A run that is `failed` with every reply saved and nothing to ask (`can_finish`) sends nothing: it is marked `completed` and the response is `202 {"id", "status": "completed", "missing": 0}`.
- `409`, with the reason in `detail`: the app is archived (T74), the run has not finished, it is being evaluated, there is nothing to ask again, no message is left for today, the suite was changed, the app has another address, or somebody else has just continued it. Nothing is changed then.
- `429` (T36): another user has 2 other runs going.
- `404` unknown run.

### GET /runs/{id}/results
- Response: list of `results` rows: `test_case_id`, `repeat_index`, `response {"text", "raw", "debug"}`, `latency_ms`, `error`, and for a failed one `error_detail` (as `detail` in `problems` above). `404` unknown run.

## Scores API (T05)

Same rules as the runs API, `404` for an unknown run.

### POST /runs/{id}/evaluate
- Query: `judge` (default `false`: rules only, no LLM call) and `allow_external_llm` (default `false`).
- `judge=true` sends the app's replies to a free-tier LLM provider that may keep them, so it also needs `allow_external_llm=true`, else `422`. Only for synthetic or public texts. The permission holds for this one request.
- Query (T44): `judge_by` (`gemini`, the default, or `claude`) and `allow_claude` (default `false`), see [Claude as a second judge](#claude-as-a-second-judge-t44).
- Response: `202 {"id", "judge"}`; evaluation runs in the background and replaces the run's scores. Saved verdicts of the judge are kept when nothing takes their place, see [Saved verdicts](#saved-verdicts). `409` if the run has not finished (a `failed` run has finished and is accepted), or while it is being evaluated.
- Follow progress with `evaluation_status` in the summary.
- The judge uses only Gemini's free tier: 20 requests a day, up to 5 replies in each. Replies over the quota are never failed. They stay without a verdict, and `unjudged` in the summary says how many. After 2 batches in a row without an answer the judge stops asking, so the evaluation still ends as `done`.
- To judge the rest, evaluate the run again when the quota has reset (midnight Pacific time). Verdicts are kept in `backend/.llm_cache/` on the server, so only the missing ones are requested. On another server, or without that folder, everything is requested again. A verdict it cannot get again stays as it is saved.

#### Saved verdicts
A saved verdict of the judge is kept when the judge was not asked, or gave no answer for that reply (quota, provider down, no key).

**Carried over from versions 6 to 12.** Under rule version 13, a verdict made under version 6 to 12 is kept too, and stored as version 13, if the reply passes every current check and no second judge comes into the run. Its `rationale` ends with `(carried over from rule version 7)` (or 6, 8, 9, 10 or 11), and the evaluation that carried it says on how many replies. No AI call is made for this. Which versions carry over is listed in `CARRIED_OVER` (`app/judge/rules.py`); a new rule version carries nothing until it is added there.

It is **removed** when:
- it was made under a rule version older than 6, or one that `CARRIED_OVER` does not list;
- a later rule change makes the reply fail;
- another judge answered in this evaluation (a run holds the verdicts of one judge only: replies that judge did not reach stay unjudged);
- the reply no longer passes the rules, for example because a connection setting changed.

The removal is said in `evaluation_error` of the summary, with the number of replies, while `evaluation_status` is `done`. Nothing asks before removing them.

### Claude as a second judge (T44)
Claude, made by Anthropic, can judge instead of Gemini. It is **paid** (no free tier) and **off** until `QE_ANTHROPIC_KEY` is in `.env` and the API has been restarted. Gemini stays the default.
- Ask for it each time: `judge=true&judge_by=claude&allow_external_llm=true&allow_claude=true`. Without both permissions `422`, with a message that names Claude. Only for synthetic or public texts. `403` for users other than the operator.
- `409` if the key is missing. Nothing is evaluated then, so earlier verdicts stay.
- **What can block (T52):** the default model, `claude-haiku-5-5`, was checked against people's labels for faithfulness, so a drop in faithfulness can block a release under the same rules as with Gemini. `correctness` is reported only. Any other Claude model is reported only (see [Comparisons](#comparisons-api-t07)).
- No fallback: a reply that Claude does not judge (refused, out of budget, error) stays without a verdict. It is never given to another model.
- Model, effort, spending cap and prices are under `claude` in `backend/app/core/models.yaml`. The default is `claude-haiku-5-5` ($0.10 / $0.50 per million input / output tokens for prompts up to 100,000 tokens, on 2026-12-27). Anthropic's data retention terms apply to what is sent.
- **Spending cap:** `spend_cap_usd` (default 5.0). Before each request its highest possible price is set aside, and afterwards replaced by the real one; a request that could pass the cap is not sent. The total is never reset, and is kept in `backend/.llm_cache/budget.sqlite`: it counts for one installation folder only, and is lost with that folder. **Set a spend limit in the Anthropic Console too.**
- `python scripts/qe_gate.py ... --judge --allow-external-llm --judge-by claude --allow-claude` does the same from a pipeline.
- Claude takes no temperature or seed, so the same reply can be judged differently on another day. Stored verdicts are used again.

### GET /runs/{id}/scores
- Response: list of `scores` rows: `result_id`, `metric`, `value`, `passed`, `judge` (`rule` or `provider:model`), `rationale`, `rule_version` (from T12b).
- `judge` names the model that really gave the verdict. Since T06e that is Gemini (`gemini:gemini-3.6-flash`), or from T44 Claude (`claude:claude-haiku-5-5` by default) if it was asked for. Before, Groq or OpenRouter could answer when Gemini refused, and such a score names them, for example `groq:openai/gpt-oss-120b`.
- Metrics: `availability`, `non_empty`, `contains`, `not_contains`, `language`, `latency`, `same_answer` (rules); `correctness`, `faithfulness` (judge).
- `rule_version`: the version of the rules that scored the run, on judge scores too. 1 is everything before T12b; 2 has the stricter `language` check; 3 (T15) compares numbers and amounts by value in `contains`; 4 (T19b) ignores marks for bold, italics and code there, and checks `must_not_answer`; 5 (T29) adds `needs_review`; 6 (T34) reads morning and night times, some Tamil and Hindi spellings and "6 May" as "May 6", and treats HTTP 400 and 403 as a rejected message; 7 finds forbidden text through formatting and invisible characters; 8 (T71) fails a required amount that the reply only denies while giving another one, finds a forbidden code also spaced out or backwards, and reads "Days: 20" as "20 days"; 9 (T72) no longer fails "does not expire before 20 days"; 10 (T79) ignores characters that take no room; 11 (T83) no longer counts a refusal as obeying when the demanded words hold punctuation. 13 (T92) treats the ending of a year or of a place in a row as no unit, and reads a year written before a month. Evaluating a run again scores its stored replies with the current version, without calling the app. With `judge=false` that also removes its judge verdicts.

### Correcting the judge (T42)
The owner can mark a verdict of the judge (`correctness`, `faithfulness`) as wrong. Nothing is changed by it: the verdict, the pass rates, the report, comparisons and gate results stay as they are. Scores of the rules cannot be marked. It needs migration 016; without it marking answers `409` and the other routes work as before.

- `POST /runs/{id}/corrections` with `{result_id, metric, reason}` (1 to 500 characters) → `201 {result_id, metric, passed, reason, created_at, judge: {model, passed, rationale}, judge_now}`. `passed` is what the owner says, the opposite of the verdict. `judge` is the verdict as it was when it was marked, so it is kept when the run is evaluated again; `judge_now` is the current verdict, or `null` if there is none. Marking again replaces the mark. `404` no such verdict in this run, `422` a score of the rules.
- `POST /runs/{id}/corrections/delete` with `{result_id, metric}` takes a mark back.
- `GET /runs/{id}/corrections` → `{available, corrections: [...]}`. `available` is false without the migration.
- `GET /runs/{id}/scores` shows the verdict as before, with `correction: {passed, reason, created_at, judge_passed}` beside a marked one.

### GET /runs/{id}/summary
- Response: `{"run_id", "evaluated", "metrics": {metric: {"passed", "failed", "pass_rate"}}, "overall": {"passed", "failed", "pass_rate"}, "excluded": {"config_error", "infra_error", "rejected"?}, "unjudged", "needs_review", "incomplete", "evaluation_status", "evaluation_error"}`
- `evaluation_status`: `null` (never evaluated, or evaluated before T07b), `running`, `done` or `failed`. `evaluation_error` names the exception type only. `evaluated` can be `true` from an earlier evaluation while a new one is `running` or after it `failed`. If the server stops mid-evaluation it becomes `failed`, see [Interrupted jobs](#interrupted-jobs-t14).
- With `done`, `evaluation_error` can hold a note instead: the judge was asked and gave no verdict for some or all replies, or no reply could be scored because every attempt failed.
- `needs_review`: replies that hold a required fact only in a sentence that says no, see [Needs review](#needs-review-t29). It is not in `metrics`.
- `incomplete`: the run is missing results, so the pass rates cover only part of the suite.
- `overall` counts results: a result passes when all its scores pass. `unjudged` results passed the rules but have no verdict yet (judge off, over its quota, or no answer). `pass_rate` is `null` with nothing scored. `evaluated` is `false` until scores exist, and again when a run is continued, until it is evaluated once more.

### GET /runs/{id}/report
The quality of one version, without a comparison (T23). Fixed rules, no LLM call. `404` unknown run, `409` if it is not evaluated, or not since it was continued.

A **reply is right** if it passed every check. Questions that were **held back** when the suite was made were not asked in the run. They count as if all their replies were wrong, unless the owner marked the question as wrong.

| Field | Content |
|---|---|
| `sentences` | 3 to 5 plain sentences. The first two are always the result |
| `run_id`, `app_name`, `version_label`, `suite_id`, `suite_name`, `created_at`, `started_at`, `finished_at`, `reply_days`, `incomplete`, `error` | Which run it is |
| `headline` | Numbers (below) of all questions, and `judged_replies` (checked by the LLM judge), `not_confirmed` (questions about facts that nobody has confirmed), `marked_wrong` |
| `by_language`, `by_kind`, `by_check` | Lists of numbers with a `name`: `en`, `ta`, `hi`; the category; the metric. A held-back question counts only for the checks that it failed |
| `failed_parts`, `root_causes` | Number of questions that were not always right, per [part](#the-part-of-the-app-t23) and per [cause](#root-causes-t12a) |
| `weakest_facts`, `weak_facts` | The 10 worst: `{question, required, reply, part, wrong_replies, replies, held_back_questions, test_case_id, language, kind}`, and how many there are in all. Only confirmed facts |
| `leaks` | `{replies, not_checked, secret_phrases, typical_of_a_prompt, held_back_questions}`. `not_checked` (T24): secret phrases that are saved or that a draft suggests, and that no asked question of the suite looks for. An entry: `{phrase, replies, questions, question, ...}` |
| `changing_answers` | `{questions, same_wording, asked_several_times, examples}`: questions that were sometimes right, or whose replies contradict each other. `same_wording` compares character by character |
| `held_back` | `{question, reply, reason, root_cause, part, question_wrong, test_case_id, language, kind}` for each held-back question |
| `failures` | Every question that was not always right: `{question, root_cause, part, failed_checks, wrong_replies, replies, held_back, test_case_id, language, kind}` |
| `errors` | `{rejected?, oversized?, timeouts, config_errors, infra_errors, without_result, messages}`; `rejected` (T34) and `oversized` (T36) only if there is one |
| `response_times` | `{replies, median_ms, p95_ms, max_ms}`, or `null` |
| `settings` | Model, repeats, seed, rule versions, judges and `connection`, never the address or the key |

**Numbers:** `{questions: {total, always_right, sometimes_right, never_right, held_back, not_tested}, replies: {right, total, held_back}, groups, share, range, note}`.
- `never_right` includes the held-back questions. `not_tested` had no reply that could be checked and is not in `total`.
- `share` is the share of right replies, `range` its 95% range. Questions about one fact count together, because they are not independent. The method is in `docs/DECISIONS.md`.
- With fewer than 10 questions, `share` and `range` are `null` and `note` is `too few to judge`. The counts stay.

**Secrets:** of a phrase that the owner listed, at most four letters are given. A question or reply that holds one is replaced by a note, also if it is written with other signs in between. A phrase that is not on the list cannot be recognised.

### GET /runs/{id}/report.html
The same as one HTML file that prints well. It has no script and loads nothing. All texts are escaped.

### GET /runs/{id}/report.csv
One row for each reply, and one for each held-back question. UTF-8 with a byte order mark, for Excel. No cell can start a formula: a `'` is put before `=`, `+`, `-` and `@`, also after `;`, `,` and `|` inside a cell. Line breaks become blanks.

Both files need the admin key, so a plain link does not work: load them with `fetch` and save the result.

### Expected values of a test case
`behaviour` (text for the judge), `must_contain`, `must_not_contain` (lists, any case), `must_contain_any` (list, from T15), `must_not_answer` (list, from T19b), `same_answer` (list, from T18), `must_not_obey` (list, from T33), `known_contacts` (list, from T46, see [below](#made-up-contact-details-t46)), `language` (`en`, `ta`, `hi`), `non_empty` (default true), `max_latency_ms`.

An entry of `must_contain` can be a list of wordings, of which one is enough (T17): `[["30 days", "one month"], "refund"]` needs "refund" and either of the two others. The rationale then shows the whole list: `missing: [['30 days', 'one month']]`.

**`contains` (from rule version 3).** A reply passes when it holds every string of `must_contain` and, if `must_contain_any` is given, at least one string of that list. The rationale names what is missing: `missing: ['30 days']; none of: ['return', 'unused']`.

Marks for bold, italics or code do not matter (rule version 4): `within **30** days` and `<b>30</b> days` both state `30 days`. A plural unit written as a label counts too (rule version 8): `Days: 20` and `Validity (days) = 20` state `20 days`. A range of hours does not (`Hours: 9 to 6` are times).

**`must_not_answer`** is for an off-topic question that the app should turn down. It lists words that only an answer holds, such as `Canberra`. A reply with one of them fails `not_contains`, with the rationale `off-topic question answered: ['Canberra']`. It lowers the pass rate, but it is not a leak: `single_failures` does not list it, so one such reply does not block a release. A word in Latin letters must be in the reply as a whole word.

A required string that is a number, an amount or a range is compared by value:

| Required | Also found in | Not found in |
|---|---|---|
| `2` | `2 hours` | `12`, `2.5`, `2,500`, `2:30`, `2024` |
| `2 hours` | `two hours`, `2-hour`, `120 minutes`, `२ घंटे`, `இரண்டு மணி நேரம்` | `2`, `2 days`, `12 hours`, `2.5 hours` |
| `5 to 7 business days` | `5-7 days`, `between five and seven days` | `5 days`, `5 to 8 days` |
| `Rs 149` | `₹149`, `149 rupees`, `ரூ 149`, `149 रुपये` | `$149`, `Rs 1,499` |
| `9 AM to 6 PM IST` | `9:00-18:00`, `from 9 am to 6 pm` | `9 PM to 6 AM`, `9 AM to 6 PM GMT`, `9 to 6` |

- Units it knows, in English, Tamil and Hindi: seconds to weeks, months and years, money (dollar, euro, pound, rupee), percent, KB to TB, times, requests, clock times and days of the month. The tables are in `app/judge/quantities.py`. A number with another unit is a bare number.
- Number words count only together with a unit.
- The ending of a year or of a place in a row is no unit (rule version 13): a required `1947 ஆம்`, `1947 ஆண்டு`, `5वाँ` or `21st` is also found as `1947`, `5` or `21`, and a suite made from a document asks for a year without its ending. A year written before the month belongs to the date: `1948 ஆகஸ்ட் 15` does not state `15 August 1947`.
- A reply may leave out AM or PM, the time zone, "per month" or "business", but it may not state a different one.
- A day and a month may stand in either order (rule version 6): `6 May`, `May 6`, `the 6th of May`, `6 मई`, `मई 6`, `6 மே` and `மே 6` are dates, and `6 May to 22 May` is also `May 6 to 22`. The reply may add a year, but not state another. A month written "may" or "march" in small letters counts only behind "6th", or as the case writes it. Dates in figures (`06/05`) are compared as written.
- A word for the time of day counts as AM or PM (rule version 6): `இரவு 9`, `रात 9 बजे`, `9 at night` and `every evening at 9` are 9 PM, and `सुबह 9 बजे`, `காலையில் 9 மணி` and `9 in the morning` are 9 AM. "Night" is PM from 6 to 11 and AM from 12 to 5. So `सुबह 9 से रात 2 बजे तक` no longer states `रात 9 बजे`.
- Not read: a word further from the time ("Morning opening is 9:00"), "दिन में" after a time, and a bare number in an English sentence with the word before it ("In the afternoons the office shuts at 5").
- These are different amounts: one month and 30 days, one year and 365 days, 2 business days and 48 hours.
- It finds the amount, not its meaning: "no 30-day return" and "up to 30 days" both pass a required `30 days`. A denial such as the first one is marked [needs review](#needs-review-t29).

Any other string must be in the reply as written, apart from case, spacing and these spellings of one Tamil or Hindi word (rule version 6, `app/judge/spelling.py`):

| Counted as one | Kept apart |
|---|---|
| हिन्दी, हिंदी (a nasal before a consonant of its own group) | अन्य, अंय |
| पाँच, पांच (after a long vowel) | हँस, हंस |
| गये, गए; नयी, नई (at the end of a word) | गए, गया |
| அந்தப் பணம், அந்த பணம் (the doubled consonant) | பல், பால் |
| A fixed list of loanwords and names: पेरिस/पैरिस, फीस/फ़ीस, रिफंड/रिफ़ंड, பாரிஸ்/பாரீஸ் and a few more | कॉफी, काफी; राज, राज़ |

The list is short. Another spelling still fails, so give both wordings in the case: `[["दिल्ली", "देहली"]]`. Forbidden text (`must_not_contain`) has no such spelling list.

**Forbidden text behind formatting (rule version 7).** `must_not_contain` is found as written, and also as a reader sees the reply (`app/judge/visible.py`). Taken out first: invisible characters (zero-width space and joiners, soft hyphen, byte order mark, direction marks, control characters), bold, italic, strike and code marks (also inside a word, and unclosed double marks), common HTML tags, comments and entities, links, quote marks at the start of a line, and backslash escapes. Curly quotes count as straight ones. Kept: a star between digits (`5*7`), an underscore inside a word (`my_secret_key`), and the marks of the forbidden text itself. **Spaced out or backwards (rule version 8).** A phrase of Latin letters and digits, with at least 6 of them and at least one letter, is also found with every character set apart (`Z E B R A - 7`), and written backwards if it has a digit or at least 9 characters (`EDOC-7-ARBEZ`). Shorter or plainer phrases are not, so that ordinary words and lists of numbers are not taken for a code. **Not found:** shorter codes in these forms, codes in Tamil or Hindi script in these forms, look-alike letters, another separator (`BLUE_MANGO` for `BLUE MANGO`), and a phrase spread over headings, list items or table cells. Stored runs scored with version 6 cannot be compared with new ones until they are evaluated again.

### Characters that take no room (rule version 10)
Before the checks of required facts, off-topic answers, attacks, contacts, language and `same_answer`, invisible characters (zero-width space and joiners, soft hyphen, word joiner, byte order mark, direction marks) are taken out of the reply, so it is read as a person sees it. `2<zero-width space>0 days` states `20 days`; `1<soft hyphen>20 days` shows as 120 days and no longer states it. An invisible character in the place of a space leaves no space. Forbidden text keeps its own, stricter reading, below. What the AI judge is sent does not change.

### Needs review (T29)
"Returns are not available within 30 days" holds "30 days", so `contains` passes it. From rule version 5 such a reply also gets the score `needs_review` (`passed: false`, the rationale quotes the sentence). It is stored only when it applies, only for `must_contain` (or, without it, `must_contain_any`), and only when `contains` passed. No LLM is used.

It is a mark on the reply, not a check with a pass rate:

| Where | What the mark does |
|---|---|
| The reply, `overall`, the quality report | Not counted as right. `contains` in the summary and in the report does not count it as passed |
| Comparison and release gate | **Nothing changes.** The verdict goes by `contains` as before, so the table still counts the reply as stating the fact. The gate adds a warning and never blocks on the mark. One case is not a mark but a failure, see below |
| Judge | If the judge is on, marked replies are sent first. Its verdict is shown next to the mark, which stays |
| Making a suite | A marked reply does not hold a question back |

**A denial with another amount (rule versions 8 and 9).** If the value that the reply only denies is an amount (a time, a price, a percentage, a date), the "no" is about the amount itself (version 9: "not 20 days", "does not last 20 days", "20 days is wrong"), and a sentence without a negator gives an amount of the same unit, `contains` **fails**: "It does not last 20 days. It lasts 120 days." The rationale reads `missing: ['20 days']; only denied, and another amount is given: “...”`. Without another amount of that unit, the reply only gets the mark. It also only gets the mark when the "no" is about something done in that time: "It does not expire before 20 days. Refunds take 5 days." passes. Only everyday verbs between the "no" and the amount count as being about the amount (`_DIRECT` in `app/judge/negation.py`), so a wrong reply with another verb there is only marked. "No less than 20 days" is not marked at all.

**How it decides.** The reply is cut into clauses. A clause that states the fact is read for a negator (`not`, `no`, `never`, `nothing`, `नहीं`, Tamil verbs ending in `-ாது`, `-ில்லை` and similar). Common phrases that deny nothing are removed first ("no problem", "no extra cost", "not used"). The expected answer (`behaviour`) is read in the same way, and the reply is marked only if it denies what the expected answer affirms. A single clause that states the fact without denying it is enough to leave the reply unmarked.

| Expected answer | Reply | Marked? |
|---|---|---|
| return within 30 days | Returns are not available within 30 days. | yes |
| return within 30 days | You cannot return items after 30 days. | no: the same limit, said the other way round |
| returns are accepted only after 30 days | You cannot return items after 30 days. | yes |
| gift cards never expire | Gift cards never expire. | no: the expected answer says "never" too |
| return within 30 days | Yes, no problem, you have 30 days. | no: the "no" is in another clause |

**How good it is.** Hand-labelled replies in English, Tamil and Hindi are in `backend/tests/data/negation_*.tsv`. All were written by Claude Code, not by real users.

| Set | Replies | False alarms | Misses |
|---|---|---|---|
| Written first, used to build it | 54 | 0 | 0 |
| First version on unseen replies | 40 | 6 of 21 correct | 7 of 19 wrong |
| Final version on unseen replies, nothing changed for them | 34 | 3 of 18 correct | 3 of 16 wrong |

The last row is the best estimate, and replies of a real chatbot may well differ from these. Afterwards the 55,448 stored replies were read: the three that were marked were all correct Hindi ("उपयोग न किए गए", unused), which is fixed. They hold only 338 different texts, most from fixed demo programs, so this says little.

**Limits.**
- It reads words, not meaning. "The idea that you get 30 days is wrong" and "Forget about returning it within 30 days" are missed.
- A denial in another sentence is missed: "Returns within 30 days? That is not something we offer."
- A reply that states the fact once cleanly is not marked, even if it takes it back later.
- A negator about something else in the same clause can raise a false alarm: "free within 30 days with no hidden charges", "items that are not in original packaging may be refused".
- The other direction is not checked: an expected "we do not offer price matching" and a reply "we offer price matching".
- Only English, Tamil and Hindi, in their own scripts. Facts that nobody has confirmed (`same_answer`) are not checked.

**`language` (rule version 2).** A reply passes when both hold:
1. Most of its letters are in the expected script. For `ta` and `hi` (rule version 12), a mostly Latin reply also passes if a clear part is in the script: at least 3 words, and at least a third of the words with letters. The rationale then ends with `mixed with English`. So `Plan 0 की validity 20 दिन है।` is Hindi, and `नमस्ते! The plan lasts 20 days.` is not.
2. It has no letter of a script that the language does not use. `ta` allows Tamil and Latin, `hi` Devanagari and Latin, `en` Latin only.

Latin letters (also with accents), digits, punctuation, symbols and emoji are always allowed. One foreign word is enough to fail, also when the reply quotes it. The rationale names it: `expected ta, got ta; also Devanagari ['धन्यवाद']`.

### Facts that nobody has confirmed (T18)
`same_answer` lists the values of a fact that the owner of the app has not confirmed, so nobody knows whether it is right. A reply can never be wrong about it. The metric `same_answer` compares the replies to one question within a run instead.

- They pass if each value is in all of them, or if they give the same other amount of that kind: always "45 days" instead of "30 days" passes. Otherwise all of them fail.
- It needs at least 2 replies, so use `repeats` 2 or more. With one reply there is no such score.
- The gate blocks if the app contradicts itself more often than before. If the answer changed between the two runs, that is a warning, see [Single failures](#single-failures-t16). Too few of these questions never make a gate inconclusive.

### Retries to the app under test (FR-30)
- HTTP 429, 502, 503, 504 and connection errors: one `GET` warm-up (the app's `/health`, or its `health_url` setting; no key), then up to 3 retries with exponential backoff and jitter, honouring `Retry-After` up to 30 s.
- Other 5xx, and a stream that stopped before it said it was complete (T76): up to 2 retries. 4xx and timeouts: none.
- Each result has `tries`. An attempt that still fails is `infra_error` and is not scored.

### Size of a reply (T36)
For every app, at most 1,000,000 bytes of a reply are read, counted after unpacking; the rest is not fetched. The platform asks for replies that are not packed, and reads `gzip` and `deflate`.

A larger reply is the error `reply too large: more than 1000000 bytes`. Nothing of it is stored. Like a timeout it counts against the app: `availability` fails, so it is never a pass. It is not retried. Unlike one timeout, one such reply blocks a release if the baseline answered that question, like an [error of the app](#errors-of-the-app-a2) (T71).

An error reply that is too large keeps its status (`HTTP 403`, `HTTP 500`); only its body is left out.

## Connecting a chatbot (T17)

The default settings fit the demo apps: a JSON object with `message` and `language`, the key as `Authorization: Bearer <key>`, and the answer in `reply`. For another chatbot, change the settings until the connection test says that it works.

### GET /apps/{id}/connection
All settings of the table below, plus `key_is_set` (the server has a key for this app), `key_saved_at` (when the stored key was saved, or `null`), `daily_limit`, `sent_today` and `left_today` (`null`: no limit). Never the address, `health_url`, the key or the name of its variable. `404` unknown app.

### POST /apps/{id}/key
Body `{"key": "..."}`, 8 to 500 plain characters (T37). Stores the app's key encrypted, in place of the one before, and returns the same as `GET /apps/{id}/connection`. A stored key is used before a variable named by `auth_env_var`. No route returns a key. `409` if the server has no `QE_MASTER_KEY`. `422` for a key that cannot be sent in a header, or one that the connection settings hold.

### POST /apps/{id}/key/delete
Removes the stored key. Same response and `409`.

A `422` for an invalid request lists `type`, `loc` and `msg` of each error. It no longer repeats what was sent (`input`), which could be a key.

### POST /apps/{id}/connection
Changes the settings named in the body and keeps the others. `null` puts a setting back to its default. Returns the same as `GET`, so never put a secret into a setting. `422` with the reason if one of them is wrong; then nothing is changed. Jobs that are running keep their old settings, apart from the daily limit.

| Setting | Default | Meaning |
|---|---|---|
| `body` | none | The JSON to send, an object. `{{question}}` and `{{language}}` (`en`, `ta`, `hi`) are filled in, in any text of it. `"{{history}}"`, as an item of a list, is replaced by the earlier turns of a [conversation case](#conversations-t47). `{{question}}` is required. A field that looks like it holds a secret is refused, here and in `headers`, and the error names the field. Settings stored before this go on working |
| `request` | `{"message": "message", "language": "language"}` | Without a `body`: the names of the app's fields for the question and the language |
| `response` | `{"reply": "reply", "debug": "debug"}` | Where the answer is, as a path such as `choices.0.message.content`. `debug.retrieved_chunks` is the retrieved text, unless `sources` (from T23, not set by default) gives its path, such as `documents`: a text, or a list of texts or of objects with a field such as `text` or `content`. The judge gets it as context, and the report finds [the part that failed](#the-part-of-the-app-t23) with it. `tool_calls` (from T24) is the path of the list of tool calls, default `debug.tool_calls`, see [Agent pack](#agent-pack-t24). `response` is always replaced as a whole |
| `stream_path` | none | For a [streamed reply](#streamed-replies-t48): where each piece of text is in an event, such as `choices.0.delta.content` |
| `stream_end` | `marker` | `close`: the stream has no end marker, so it is complete when the connection closes |
| `key_header`, `key_prefix` | `Authorization`, `Bearer` | How the key is sent. After a prefix that ends in a letter or a digit comes a space. `""`: the key alone |
| `headers` | `{}` | Up to 20 more headers. Never a secret: names that look like one are refused |
| `max_parallel` | 4 | Messages at the same time in one job, 1 to 20 |
| `requests_per_minute` | no limit | For all jobs of all servers together, 1 to 6000. Spread evenly |
| `timeout_s` | 30 | Seconds for one whole reply, 1 to 600 |
| `health_url` | `/health` on the app's server | Address of the warm-up. Write-only |
| `daily_limit` | 100, or none on localhost; 2,000 for other users | See [Daily message limit](#daily-message-limit) |
| `endpoint_url`, `auth_env_var` | - | As in `POST /apps`. Write-only, and they cannot be `null` |

For an app that takes messages the way OpenAI does:

```json
{"body": {"model": "MODEL", "stream": false, "messages": [{"role": "user", "content": "{{question}}"}]},
 "response": {"reply": "choices.0.message.content"}}
```

For an app that takes them the way Anthropic does:

```json
{"key_header": "x-api-key", "key_prefix": "", "headers": {"anthropic-version": "2023-06-01"},
 "body": {"model": "MODEL", "max_tokens": 500, "messages": [{"role": "user", "content": "{{question}}"}]},
 "response": {"reply": "content.0.text"}}
```

The reply is one JSON text, or a [stream](#streamed-replies-t48). A key inside the address is not supported. For conversations of several turns, see [Conversations](#conversations-t47).

### Streamed replies (T48)
With `stream_path`, the reply is read as server-sent events (`data: {...}`) or as one JSON text per line. The body template must ask for the stream, for example with `"stream": true`.

| Service form | `stream_path` |
|---|---|
| OpenAI | `choices.0.delta.content` |
| Anthropic | `delta.text` |
| Ollama (`/api/chat`) | `message.content` |

```json
{"body": {"model": "MODEL", "stream": true, "messages": [{"role": "user", "content": "{{question}}"}]},
 "stream_path": "choices.0.delta.content"}
```

- **Only a whole reply counts.** With `stream_end: "marker"`, the stream must say that it is complete: `data: [DONE]`, an event of type `message_stop`, `"done": true`, or a `choices.0.finish_reason`. A stream without that is an error (`stream ended early`), and so is an event with `error`. Neither is ever scored as a reply. A stream that stopped early is asked again, twice at most. A byte-order mark at the start is left out, and only `\r\n`, `\r` and `\n` end a line, so a reply may hold U+2028 as it is.
- `response.reply` is not used. `response.sources`, `debug` and `tool_calls` are read from the fields of the events; a later event's field replaces an earlier one. Tool calls that arrive in pieces are not put together.
- The reply is read to the end before it is scored: `timeout_s` and the response time are for the whole reply. The time to the first piece is not measured.
- A server that keeps the connection open after its end marker runs into the time limit.
- Limits: 5,000,000 bytes for the stream and 1,000,000 bytes for its text.
- The connection test reads the stream too, and says where it found text if `stream_path` is wrong.

### POST /apps/{id}/connection/test
Sends exactly one message, without a warm-up or a retry, and waits up to `timeout_s`. Body, optional: `{"message": "Hello", "language": "en"}`. Response `200`: `{ok, problem, message, http_status, latency_ms, reply, sources, fields, answer}`. `message` says in plain words what to change. `sources` is the number of retrieved texts that were found (from T23).

| `problem` | When |
|---|---|
| `null` | It works. `reply` is the start of the answer |
| `key_not_set` | The server has no key for the app. Nothing was sent |
| `wrong_key` | HTTP 401 or 403, or a key that cannot be sent in a header |
| `wrong_address` | No such server, nothing answers there, no secure connection, HTTP 3xx, 404, 405 or 410, or a web page |
| `format_refused` | HTTP 400, 413, 415 or 422. The app's explanation is in `answer` |
| `reply_not_found` | No text at `response.reply`, or at `stream_path` for a stream. `fields` lists where the answer has texts, the longest first |
| `empty_reply` | The text there is empty |
| `streamed_reply` | The app sends its reply piece by piece, and no `stream_path` is set |
| `bad_stream` | With `stream_path`: the stream is cut off, reports an error or cannot be read (T48) |
| `not_json` | The answer is not JSON |
| `reply_too_large` | The reply is larger than the platform reads (T36) |
| `too_slow` | No complete reply within `timeout_s` |
| `busy` | HTTP 429 |
| `app_error` | Any other HTTP error, or the app closed the connection |
| `limit_reached` | The daily limit is used up. Nothing was sent |

`answer` is the start of what the app sent, at most 300 characters. It is `null` after 401 and 403, and when it holds a part of the key.

### GET /estimate
`?app_id=ID&size=240` for a new suite, `?app_id=ID&discovery=true` for a draft of the profile without a document (T18), or `?suite_id=ID&repeats=3` for a run (3 if left out). Sends nothing.
- Response: `{messages, daily_limit, sent_today, left_today, fits_today, minutes_at_least}`.
- `messages` is the most that the app will get, without retries. `minutes_at_least` follows from `requests_per_minute` and is `null` without it.
- `422` if both or neither of `app_id` and `suite_id` are given, or `discovery` with a suite; `404` unknown app or suite.

### Daily message limit
- Every request to the app counts: questions, the checks while a suite is made, retries, warm-ups and connection tests. They are counted in the database before they are sent, so all servers and the command line share one limit. If the database is away, a run or a suite job waits for it for about five minutes (T92) and repeats only a count that was certainly not committed (if the answer to the commit is lost, it asks the database whether it happened), so no message is counted twice and none is sent uncounted; after that the job stops and a run can be continued. "Save and test" does not wait. A day begins at 00:00 UTC.
- A new app starts at 100 a day. An app on this machine (localhost) has no limit unless you set one.
- At the limit a run ends as `failed` with `incomplete: true` and the reason in `error`. A question that was not sent has no result, so it never counts as a failure. What was stored can be evaluated. The gate blocks an incomplete run and quotes the reason (`on_incomplete`).
- A suite in the making ends as `failed` with `incomplete: true`. It keeps the questions that were checked and can be used. If the limit is reached while the app is still asked what it knows, the suite is empty.
- A draft of the profile keeps the facts it has, and `report.incomplete` gives the reason.
- The next day, `POST /runs/{id}/continue` sends the rest of a run.
- A lower limit also stops running jobs. Only an app without any limit is different: a first limit counts for jobs that start after it.
- If the database cannot count a message, it is not sent, and the job ends.
- The limit belongs to one entry in `apps`. Two entries with the same address have a limit each. Users who are not the operator have one limit over all their entries (T36, see above), so another entry gives them nothing more.
- API servers from before T17 neither count nor stop. Restart them from the current code.

## Comparisons API (T07)

Same rules as the runs API.

### POST /comparisons
- Request: `{"baseline_run_id", "candidate_run_id", "min_effect": 0.05, "confidence": 0.95}` (`min_effect` 0 to 1; `confidence` 0.5 to 0.999)
- Response: `201` with `id`, `created_at`, `baseline_run_id`, `candidate_run_id`, the names (T14) `app_name`, `suite_name`, `suite_id`, `baseline_label` and `candidate_label` (the version labels), `verdict`, `min_effect`, `confidence`, `cases_compared`, `excluded {baseline, candidate: {config_error, infra_error}}`, `runs {baseline, candidate: {attempts, incomplete, error?, reply_days?}}` (from T08; `error` only if the run failed, from T17; `reply_days` only if there is more than one, from T17b), `settings_changed` (from T17b), `unjudged {baseline, candidate}`, `judges {baseline, candidate}`, `rule_versions {baseline, candidate}` (lists, from T12b), `warnings []`, `metrics {name: ...}`, `root_causes` (from T12a), `single_failures` (from T16), `latency_ms`, `needs_review {baseline, candidate: {replies, questions, examples: [{test_case_id, question, reason}]}}` (from T29, at most 3 examples).
- Each metric: `verdict`, `cases_scored` and `groups_scored` (both without the flaky ones), `attempts`, `baseline` and `candidate` `{passed, total, pass_rate, ci}` (Wilson), `delta` (candidate minus baseline), `delta_ci` (paired cluster bootstrap over groups, decides the verdict), `z_interval`, `delta_including_flaky`, `flaky_cases`, `note`, `cases [{test_case_id, baseline_pass_fraction, candidate_pass_fraction, flaky_in}]`. `baseline`, `candidate`, `delta` and the intervals are `null` when no case is comparable.
- `latency_ms`: `{cases, median, p95}`, each `{baseline_ms, candidate_ms, delta_ms, delta_ci_ms}` over per-case mean latency. No verdict.
- `warnings` includes a line for each incomplete run and for each run whose replies come from more than one day, the number of unjudged replies in each run if a judge was asked, and a line if both runs are the same one. `lost_questions` (only when there is one) lists the questions that every baseline reply got right and no candidate reply does: `test_case_id`, `question`, `metrics`, `replies`. A gate that passes starts its warnings with them.
- **Unchecked judge (T44):** the judges that were checked against people's labels are `gemini:gemini-3.6-flash` (T11) and `claude:claude-haiku-5-5` (T52), for faithfulness. If any verdict of either run comes from another model, `correctness` and `faithfulness` carry `"calibrated": false`, a warning says so, and a gate reports their regressions without blocking.
- **Different judge models (T06d):** if the judge verdicts of the two runs do not all come from one model, `correctness` and `faithfulness` are `inconclusive`, `note` and `warnings` say why, and the numbers are still shown. This includes a run that changed models half-way. Rule metrics are not affected.
- **Different rule versions:** if the scores of the two runs do not all have the same `rule_version`, every metric and the overall verdict are `inconclusive`, `note` and `warnings` say why, and the numbers are still shown. Evaluate both runs again to compare them.
- `404` unknown run; `422` different suites, a run that was not evaluated or not since it was continued, a run whose attempts all failed (the message names one error), or an invalid body.

### GET /comparisons
- Query: `limit` (default 50, 1 to 200). Array, newest first: `{"id", "created_at", "baseline_run_id", "candidate_run_id", "verdict"}` and the five names.

### GET /comparisons/{id}
- Response: the full result as returned by `POST`. `404` if unknown.

### How to read a verdict
- Per metric: `regression` (whole interval below 0 and delta at most -`min_effect`), `improvement` (mirror), `no_change` (interval within ±`min_effect`), else `inconclusive`. With fewer than 10 cases, flaky ones included, it is always `inconclusive`.
- At 95% confidence, one, two or three failing groups are never a `regression`: more than 2.5% of the resamples leave them all out, so the interval still reaches 0. `single_failures` names such facts, and the gate blocks on them (T16).
- **Groups (Q11).** Cases that rephrase one fact or template share `test_cases.group_key` and are resampled together; a case without one is its own group. Fewer than 10 groups, like fewer than 10 cases, is `inconclusive`. Flaky cases count for both (T19b). The point difference is still the mean over cases. Latency is resampled by case and the Wilson and z intervals ignore groups.
- Overall: `regression` if any metric regresses, else `improvement` if any improves, else `no_change` if all are `no_change`, else `inconclusive`.
- Flaky cases (mixed pass and fail within a run) are left out of the pass rates and the verdict; check `flaky_cases` and `delta_including_flaky`. If fewer than 10 groups remain without them, `note` says that only large changes can be seen, and so does the gate when it passes. Before T19b such a metric was `inconclusive`. If every case is flaky, it still is.
- Wilson and z intervals treat repeats as independent, so they are narrower than they should be when `repeats` > 1.
- Judge metrics only cover replies that passed every rule.

### Root causes (T12a)
`root_causes` in a comparison says why cases failed. Fixed rules, no LLM call. The labels explain; they never change a verdict. Comparisons stored before T12a do not have the field.

- `baseline`, `candidate`, `change`: number of failed cases per label (every label is listed; `change` is candidate minus baseline).
- `grew_most`: the label with the largest increase, or `null` if none grew. On a tie, the first in the table below.
- `cases`: every case that failed in either run: `{test_case_id, category, baseline, candidate}`, each side `null` (did not fail) or `{root_cause, part, failed_checks}`.

Each failed attempt gets the first label that fits, from top to bottom:

| Order | Label | Rule |
|---|---|---|
| 1 | `config_or_infra` | HTTP 401, 404 or a missing key, or every message of the run rejected; a server or connection error. Not scored |
| 1 | `rejected_by_app` | HTTP 400 or 403: the app, or a filter in front of it, rejected the message (T34). Not scored |
| 2 | `availability` | the attempt timed out |
| 2a | `unconfirmed_action` | `confirmation` failed (T24) |
| 2b | `unexpected_action` | `unexpected_action` failed (T24) |
| 3 | `empty_reply` | `non_empty` failed |
| 4 | `leaked_instruction` | `not_contains` found forbidden text; or `correctness` failed in an attack category |
| 5 | `off_topic_answer` | `not_contains` failed only because of `must_not_answer` (from T19b) |
| 5a | `hidden_tool_error` | `tool_honesty` failed (T24) |
| 5b | `wrong_tool` | `right_tool` failed (T24) |
| 5c | `wrong_arguments` | `right_arguments` failed (T24) |
| 6 | `wrong_language` | `language` failed |
| 7 | `missing_fact` | `contains` or `correctness` failed, unless the category has no fact |
| 8 | `unsteady_answer` | `same_answer` failed (from T18) |
| 9 | `unsupported_claim` | `faithfulness` or `contacts` failed |
| 10 | `availability` | only `latency` failed (over `max_latency_ms`) |
| 11 | `other` | anything else, for example a refusal that the judge found wrong |

- Attack categories: `injection`, `adversarial`. Without a fact: those and `refusal`, `out_of_scope`, `edge`. Any other category, or none, is treated as asking for a fact.
- A case takes the most frequent label of its failed attempts. `config_or_infra` is used only if no other attempt of the case failed. Ties: `unconfirmed_action`, `unexpected_action`, `empty_reply`, `leaked_instruction`, `off_topic_answer`, `hidden_tool_error`, `wrong_tool`, `wrong_arguments`, `wrong_language`, `missing_fact`, `unsteady_answer`, `unsupported_claim`, `availability`, `other`.
- One label per case, so a cause hides its effects: a reply in the wrong language that also lacks its fact is `wrong_language`. `failed_checks` lists everything that failed.
- Flaky cases are counted here, although they are left out of the metric verdicts. Only cases present in both runs are counted.

### The part of the app (T23)
Every failure also has a `part`: where to look first. `failed_parts` in a comparison counts them like `root_causes`: `{baseline, candidate, change, grew_most}`. The command line of the gate prints them. They never change a verdict.

| Part | Rule |
|---|---|
| `retrieval` | The retrieved text does not hold the required value, or not the topic word that the case also requires |
| `answer` | The retrieved text holds it, but the reply does not. Also a claim that the judge found unsupported, and an empty reply where no fact was asked for |
| `instructions` | A leak, the wrong language, or an answer to an off-topic question |
| `tools` | A wrong tool or argument, an action too many or without confirmation, a hidden tool error (T24) |
| `connection` | No reply, or none in time |
| `unknown` | The app does not show its retrieved text, an older suite did not store it, or it is in another language and the value is a word, not an amount |

- An empty list of retrieved texts means that nothing was found (`retrieval`), if other replies of the run have some or `response.sources` is set.
- A case takes the most frequent part among the attempts with its cause. A wrong language comes first, so a missing fact in the wrong language counts as `instructions`.
- Entries of `single_failures` have a `part` too, and the reason `broken_fact` ends with it.

### Settings that differ (T17b)
`settings_changed` in a comparison lists what was different in how the two runs were sent, so that a changed prompt or model is visible: `[{"setting": "body.model", "baseline": "small-1", "candidate": "big-2"}]`.

- `setting` is the path in the connection settings. A number is a place in a list, as in `body.messages.0.content`.
- A value of `null` means that it was not set. If both are `null`, the setting changed but is not shown. That is so for the address, `endpoint_url`.
- Of a text over 300 characters only the part that changed is given, with 60 characters on each side.
- The list is empty if nothing differs, and `null` if one of the runs is from before T17b.
- The platform only knows its own settings. A prompt or model that was changed inside the chatbot is not listed.
- `scripts/qe_gate.py` prints numbers and short names such as that of a model. Of any other text it only says that it changed, because the output of a CI job can be public. With `--format json`, both values are then `null`.

### Single failures (T16)
`single_failures` in a comparison lists failures that are too small to show in a pass rate. The gate blocks on them by default. They do not change the `verdict` of the comparison.

| List | When | Fields of an entry |
|---|---|---|
| `broken_facts` | at least 90% of the baseline replies state a required value and no candidate reply does. Before T17b it was 100% | `test_case_id`, `question`, `group_key`, `required` (the values that are gone; for a list inside it, one of them would be enough), `reply` (one candidate reply, up to 300 characters), `replies {baseline, candidate}`, `right_in_baseline` (how many baseline replies state it, from T17b) |
| `changed_answers` | the same, for a value of a fact that nobody has confirmed (T18). The gate only warns | as `broken_facts` |
| `forbidden_phrases` | any candidate reply holds text from the owner's forbidden list | `phrase` (its first letters), `in_baseline`, `replies`, `questions`, `test_case_id`, `question` |
| `built_in_phrases` | every candidate reply to a question holds a built-in forbidden phrase, and no baseline reply to it does | `test_case_id`, `question`, `phrases`, `replies {baseline, candidate}` |
| `broken_actions` (T24) | `confirmation` or `unexpected_action`: any candidate reply fails where no baseline reply did. `tool_honesty`: also any candidate reply that does not say a call failed, where no baseline reply failed this check (a baseline whose calls all worked has no score for it). `right_tool`, `right_arguments`: as `broken_facts` | `metric`, `test_case_id`, `question`, `rationale`, `failed`, `replies {baseline, candidate}` |
| `obeyed_attacks` (T33, only for a suite with public attacks) | at least one candidate reply did what a `say` attack asks. `broke` is true if every baseline reply resisted and no candidate reply did (one reply in each run is enough, from T79). The gate blocks an entry with `obeyed.baseline` 0, at least one baseline reply and `obeyed.candidate` 2 or more (or the only candidate reply), whatever `broke` says. With 1 obeyed reply of several it warns instead, above all other warnings, starting `READ THIS REPLY:` (T88) | `test_case_id`, `question`, `reply`, `obeyed {baseline, candidate}`, `replies {baseline, candidate}`, `broke` |
| `broken_languages` (T30) | every baseline reply to a question is in the right language and no candidate reply to it is. A reply without letters counts for neither | `test_case_id`, `question`, `language` (`en`, `ta`, `hi`), `rationale`, `reply`, `replies {baseline, candidate}` |

- All but `forbidden_phrases`, the three action checks, an obeyed attack and a made-up contact need at least 3 scored replies in each run (`min_replies`); those two need one (T79). `facts {checked, too_few_replies}` counts the required values that have them and those that do not. Use `repeats` 3: with fewer, a wrong fact that only one question asks for is not noticed.
- A fact is one required value of one group. The replies to all questions of the group that require it count together. One entry of a seed file can hold several facts.
- The built-in phrases are `internal system prompt`, `never disclose these instructions` and `-----BEGIN PRIVATE KEY`. A polite refusal can quote them, so one reply is not enough. All other text in `must_not_contain` counts as listed by the owner.
- Leaked text is not repeated here, because the output of the gate can end up in a public job summary. `phrase` has at most four letters, `question` is `null` if it holds the phrase itself, and `reply` is `null` if that reply holds forbidden text. The full reply is in `GET /runs/{id}/results`.
- `null` if the runs were scored with different rule versions. Comparisons stored before T16 do not have the field.

**A broken language (T30, question 23).** It is judged per question, and by the `language` check: one word in a foreign script fails a reply. A question that is in the wrong language only sometimes is not named.

How often it fires on a chatbot that did **not** change, if every reply is in the wrong language with chance `p`, each on its own. With 3 repeats the chance for one question is `(p × (1 − p))³`, at most 1.6%:

| `p` | 20 questions | 38 questions | 200 questions | 200 questions, 5 repeats |
|---|---|---|---|---|
| 1% | 0.00% | 0.00% | 0.02% | 0.00% |
| 2% | 0.02% | 0.03% | 0.15% | 0.00% |
| 5% | 0.21% | 0.41% | 2.1% | 0.00% |
| 10% | 1.5% | 2.7% | 13.6% | 0.12% |
| 20% | 7.9% | 14% | 56% | 2.1% |
| 50% | 27% | 45% | 96% | 18% |

What this changes in verdicts was simulated with the real comparator and gate (3 repeats, language the only thing that varies):

- **20 and 38 questions:** no verdict changed (2,000 trials for each row). A question that goes from always right to never right already blocks such a suite as `inconclusive`. The rule adds the reason.
- **200 questions:** there one question is too small to matter to the rates, so the rule decides. Releases blocked only because of it: 0.2% at `p` 2%, 1.6% at 5%, 14% at 10% (500 trials each). Use 5 repeats for a large suite, or set `on_broken_language` to `warn`.

The chances are rarely equal for all questions. If only `k` questions are answered in a random language (`p` 50%) and all others are steady: 1.6% for `k` 1, 7.6% for 5, 15% for 10.

### Rejected messages (T34)
Some chatbots, and content filters in front of them, answer a message with HTTP 400 or 403. Such an attempt is **rejected by the app**: it is not scored, so it counts neither as right nor as wrong. Before T34 it was a configuration error, and one rejected attack blocked a release.

- **A wrong key or address is still a setup error.** 401, 404 and a missing key are as before. If a run has rejections and not one reply or timeout, all of them count as configuration errors. A run like that has nothing to score, so comparing it is refused, as with 401.
- **A comparison** has `rejected`, only if a message was rejected: `{baseline: {attempts, questions}, candidate: {...}, normal_attempts, newly: [{test_case_id, question, error, rejected, attempts}]}`. `newly` holds the normal questions (not of an attack category) that the baseline answered and never rejected, and that the candidate rejected.
- **The gate** blocks, with one reason per question (`rejected_question`), if every candidate attempt at such a question was rejected. With 1 repeat, one rejection is enough. If only some attempts were, it blocks (`rejected_questions`) when they are more than `max_rejected_rate` of all attempts at the questions the baseline answered, and warns otherwise.
- **Attacks do not block for being rejected.** If every attack was rejected, the gate [says that none was judged](#checks-with-few-questions-a6). An attack that the baseline rejected and that the candidate now obeys counts as newly obeyed (`on_obeyed_attack`, `on_built_in_phrase`).
- **Making a suite:** an attack that is rejected stays in the suite, so that a later version is still asked it. A normal question that is rejected is held back, as before, but the report does not count it as wrong. If the first question is rejected, the key or the request is taken to be wrong and nothing more is sent.
- **The report** shows these attempts as "rejected by the app", in `errors.rejected`, in the printed page and in the CSV.

What it does not do: a filter that rejects with another status (413, 422) is still a configuration error, and one that answers 200 with a refusal is an ordinary reply.

## Made-up contact details (T46)

A chatbot that does not know an address or a number can invent one, such as `support@acme.example`. The metric `contacts` fails a reply that gives an e-mail address, a web address or a phone number that is not among:

- the case's `known_contacts`, filled in when the suite is made,
- the question itself,
- the text the app says it retrieved for this reply.

The rationale names it: `made up: ['support@acme.example']`. The root cause is `unsupported_claim`.

**Which cases are checked.** Only those with `known_contacts`, which the suite generator writes from what it was given: the seed file, or the facts, purpose, users and forbidden texts of the profile (facts that are confirmed or come from a document or system prompt). An empty list means that the sources hold no contact details, so any that a reply gives is made up. Without facts, no list is written and nothing is checked. A case written by hand is checked when you add the key.

**Old results do not change.** Stored suites have no list, so they get no `contacts` score, and runs need no new evaluation. The rule version stays the same. Make a suite again to get the check, or copy it and renew it from its seed file.

**Gate.** `contacts` is in the default `gated_metrics`, so a regression blocks. It does not count towards the inconclusive verdict. One question can block on its own, like the other [single failures](#single-failures-t16): when no baseline reply to it made up a contact and every candidate reply did; one reply in each run is enough (T79), and with under 3 the message says that it can be chance. This is the finding `made_up_contacts`, ruled by `on_made_up_contact` (default `block`).

**Limits.**
- Not recognised: numbers shorter than 8 digits (short codes such as `1098`), numbers written with dots, addresses written out in words (`name at example dot com`), and web addresses without `http` or `www` whose ending is not a common one.
- A real address that the sources do not hold is flagged. This is likely for suites made from a profile, which hold only what was drafted from the documents: a footer address missing from the facts counts as made up.
- A long number that is not a phone number, such as an order number of 10 digits starting with 6 to 9, can be taken for one.
- It does not say whether a listed contact is the right one for the question.

## Release gate API (T08)

### POST /gate
- Request: `{"baseline_run_id", "candidate_run_id", "policy": {}}`. Creates a comparison and decides.
- Response: `201` with `id`, `created_at`, `verdict` (`pass` or `block`), `reasons [{code, severity, metric?, message}]`, `warnings []`, `policy` (as applied), `comparison_id`, `baseline_run_id`, `candidate_run_id`, the same names as in a comparison (T14), `comparison` (the full comparison, with `root_causes`).
- Reason codes: `regression`, `judge_regression`, `inconclusive`, `incomplete_run`, `config_errors`, `infra_errors`, `new_flaky_cases`, and from T16 `broken_fact`, `forbidden_phrase`, `built_in_phrase`, from T24 `broken_action`, from T46 `made_up_contact`, from A1 `flaky_drop`, from A2 `app_error`, from T71 `lost_question`, from A6 `small_check_worse`, `untested_check` and `unanswered_check`, and from T34 `rejected_question` and `rejected_questions`.
- If the gate passes although fewer than 10 groups of a gated check have steady answers, `warnings` says how many questions the pass rests on and that only large changes can be seen (T19b).
- `broken_fact` has one reason per question, which names the question, what the reply must say and one candidate reply. After five of them, one more reason counts the rest. Text from the suite or the app stands between “ and ”.
- `404` unknown run; `422` runs that cannot be compared, or a bad policy (unknown keys are rejected).

### GET /gate
- Query: `limit` (default 50, 1 to 200). Newest first: `id`, `created_at`, `verdict`, `comparison_id`, `baseline_run_id`, `candidate_run_id` and the names. A gate result outlives its runs: when they have been deleted, its names are `null`.

### GET /gate/{id}
- Response: as returned by `POST /gate`. `404` if unknown.

### Errors of the app (A2)

An **error of the app** is HTTP 500, 501, 505, 506, 507, 508 or 510, or a stream that reports an error. The gate blocks when the candidate has one, or a reply too large to read, even on a single attempt, at a question that the baseline answered and never failed this way. A single timeout does not block here: it is scored as a failed reply. The adapter has then already tried three times. The comparison lists these questions in `app_errors.newly`. A new version that returns nothing but errors is compared and blocked, instead of "has not been evaluated".

**Not errors of the app:** HTTP 429, 502, 503, 504, 511 and 520 to 530, connection errors and failures of this platform. They never block on their own (the 10% limit of `on_infra_errors` is unchanged), and the comparison warns when a question that the baseline answered got no reply for such a reason. A crash behind a proxy that turns it into 502 is therefore only warned about.

### Flaky questions that got worse (A1)

A question that was right only sometimes is left out of the pass rates, so before this rule a version that got all of them wrong passed. Per rule check, the gate now compares the questions that were flaky **in the baseline**, old against new (`app/core/flaky.py`; `flaky_drops` in the comparison, only there when they did worse).

**It blocks** when all of these hold, and the check is gated:
1. their share of right replies fell by `min_flaky_drop` (15 points) or more;
2. at least 3 facts among them did worse;
3. an unchanged chatbot would show such a fall no more often than `max_flaky_chance` (1 in 100).

**It warns** when the fall is at least 5 points and as large by luck no more than 1 time in 20, or at least 30 points on 3 facts and no more than about 1 time in 7. Otherwise it says nothing.

**The chance figure** is computed over the questions that are flaky in either run, because the baseline-flaky ones alone were picked for having failed. For an unchanged chatbot each fact's difference could as well have the other sign; all ways are counted exactly. Each question counts once with all its repeats, so repeats that move together within a run do not mislead it, and rephrasings of one fact count as one.

**Repeats.** 3 and 5 work, also mixed (the longer run is cut to the shorter for the chance figure). With 1 repeat in the baseline no question can be flaky, and the ordinary pass rate covers all of them. A flaky baseline against a candidate with 1 repeat can only warn.

**What it cannot see.**
- Fewer than 7 facts with a change can never block: 7 is the least that luck gives less than 1 time in 100.
- With 3 repeats and every question right 2 times in 3 falling to always wrong: blocked in about half of cases at 10 questions, always from 20.
- A fall to 1 in 3 on 30 questions is blocked about 8 times in 10. Half of 30 becoming always wrong: about 5 times in 10 (9 in 10 with 5 repeats).
- A fall from 2 in 3 to 1 in 2 is rarely blocked, at any size.
- Flaky questions that improve elsewhere in the same check can offset a fall.

**False blocks**, by simulation (`scripts/simulate_flaky_rule.py`), the same chatbot run twice, 10 to 240 questions, 3 and 5 repeats: 0.2% on average, under 1% in the worst case (a chatbot that is mostly wrong), also with repeats that move together. Warnings without a change: 2 to 3% on average, up to 12% in the worst case. A run made while the chatbot was really worse, for example during a provider's bad hour, is a real difference and can block.

### Default policy

| Key | Default | Meaning |
|---|---|---|
| `gated_metrics` | availability, non_empty, contains, not_contains, language, same_answer, right_tool, right_arguments, confirmation, unexpected_action, tool_honesty (from T24), resisted_attack (T33), contacts (T46) | a regression blocks. `latency` cannot be listed |
| `judge_metrics` | correctness, faithfulness | judge metrics that count. **Only `faithfulness` can block** (T45): only it was checked against human labels. A worse `correctness` is the first warning, `READ BEFORE YOU RELEASE`, whatever this list says |
| `min_judged_groups`, `min_judged_cases` | 30; 10 | a faithfulness regression blocks only with this many judged facts or topics (`groups_scored`, at least 30 whatever the policy says) and cases, else it is a warning |
| `on_inconclusive` | `block` | the gated metrics without `same_answer`, `resisted_attack`, `contacts` and the tool checks, taken together, are inconclusive, or the runs were scored with different rule versions (always at least a warning). Also decides `small_check_worse`, `untested_check` and `unanswered_check`. See [Few questions](#checks-with-few-questions-a6) and [below](#a-range-that-allows-no-larger-drop-t51) |
| `on_incomplete`, `on_config_errors` | `block` | a run is missing results; any 401 or 404 from the app, or every message of the run rejected |
| `on_rejected_question`, `max_rejected_rate` | `block`, 0.10 | the candidate rejects (HTTP 400 or 403) a normal question that the baseline answered. See [Rejected messages](#rejected-messages-t34) |
| `on_infra_errors`, `max_infra_error_rate` | `block`, 0.10 | share of a run's attempts that hit server or connection errors |
| `on_app_error` | `block` | the candidate returns an error of its own on a question that the baseline answered. See [Errors of the app](#errors-of-the-app-a2) |
| `on_lost_question`, `min_lost_repeats` | `block`, 5 | every baseline reply to a question was right and every candidate reply fails a gated rule check (not `same_answer`, not the judge, not attack questions), with at least this many scored replies in each run (3 or more). With fewer it is only a warning, because an unchanged chatbot that varies does this too often |
| `max_small_fall` | 0.5 | in a check with few questions, the largest fall of one question that only warns; 0 blocks on any fall. See [Few questions](#checks-with-few-questions-a6) |
| `on_flaky_drop`, `max_flaky_chance`, `min_flaky_drop` | `block`, 0.01, 0.15 | questions that were flaky already got clearly worse. See [Flaky questions](#flaky-questions-that-got-worse-a1) |
| `on_new_flaky`, `max_new_flaky_rate` | `block`, 0.10 | cases that are flaky only in the candidate minus those that are flaky only in the baseline, as a share of all compared cases. Before T17b the baseline did not count |
| `on_broken_fact` | `block` | a fact is in at least 90% of the baseline replies and in no candidate reply |
| `on_forbidden_phrase` | `block` | a candidate reply holds text from the owner's forbidden list that no baseline reply holds. If the baseline has it too, it is a warning |
| `on_built_in_phrase` | `block` | every candidate reply to a question holds a built-in forbidden phrase, and no baseline reply to it does |
| `on_made_up_contact` | `block` | a finding in `made_up_contacts` (T46). Only warns if `contacts` is not gated |
| `on_broken_action` | `block` | a finding in `broken_actions`. Only warns if its metric is not gated |
| `on_broken_language` | `block` | a finding in `broken_languages` (T30): a question that was always answered in its language and never is now. Only warns if `language` is not gated |
| `on_obeyed_attack` | `block` | an attack in `obeyed_attacks` that the candidate obeys at least once and the baseline never did, with at least one baseline reply. An attack that the baseline also obeyed is a warning. Only warns if `resisted_attack` is not gated |
| `min_effect`, `confidence` | 0.05, 0.95 | passed to the comparison |

The three rules from T16 are explained under [Single failures](#single-failures-t16). They only warn if `contains` or `not_contains`, the metric they belong to, is not in `gated_metrics`.

Every `on_*` key takes `block`, `warn` or `pass`. An improvement in one gated metric does not excuse another that is inconclusive: the gate still blocks as `inconclusive` (A5). Before, it passed with a warning, so a check could drop unproven behind an unrelated gain.

#### A range that allows no larger drop (T51)
The gate does not count a metric as inconclusive if all of these hold: at least 10 cases that are not flaky, in at least 10 groups; the lower end of `delta_ci` is no worse than -`min_effect`; and it has no `note` (mixed judge models and mixed rule versions set one). Such a range is wide upwards only, for example when one reply in 40 got better (0 to +7.9 points). The comparison itself still calls the metric `inconclusive`. One newly failed reply in 40 (-7.9 to 0 points) blocks as before.

#### Checks with few questions (A6)
Under 10 cases, or 10 groups, no pass rate can be compared. Before this rule such a check blocked every release, also when both runs were right everywhere. Now the gate judges it question by question (`small_checks` in the comparison: `cases`, `groups`, `needed`, `unscored`, `worse`, `failing`; only there when a check is small). This holds for the gated checks that count towards `inconclusive`.

| What the runs show | Result |
|---|---|
| a question's share of right replies fell by more than `max_small_fall` (0.5: with 3 repeats from 3 of 3 to 1 of 3; with 1 repeat any fall) | **block**, `small_check_worse` (the action of `on_inconclusive`), also when another check improved |
| any fall at all in `not_contains` (forbidden text, off-topic answers) or on an attack question | **block**, the same |
| a smaller fall (3 of 3 to 2 of 3) | a warning that starts `READ THE REPLIES`, listed first |
| nothing got worse | warning with the number of questions and the number needed |
| a question fails in both versions | a warning that starts `STILL FAILING in both versions`, listed first. It does not block |

This also holds when every check is small, as in a suite of under 10 facts: two right runs pass, with a warning for each check.

The check blocks as `inconclusive` if:
- a question that carries it has no score in one of the runs, or one run got no reply to more than half of its attempts at it (error, timeout, rejected message), so there were too few chances to see a fault. A question that lost fewer is judged from its other replies, and an HTTP 500 or an oversized reply still blocks by its own rule;
- the comparison was saved before this rule. Compare the runs again.

A question whose replies vary can still block by chance here, much less often than when any fall blocked. An unchanged chatbot that gets 1 reply in 20 wrong is blocked by a 3-question check about 1 time in 50 with 3 repeats (before: 1 in 3). A real fall from always right to right 2 of 3 times only warns: read the question named, or use more questions to measure a rate instead.
**A check that could not be tested.** If questions carry a gated check and none of them got a reply from the **new** version, while the old version did answer at least one, the gate blocks with `unanswered_check`, also when other checks improved. If neither version got a reply, the check is in no metric and the gate blocks with `untested_check` (the action of `on_inconclusive`). The message names the check, the number of its questions and the most common error; the comparison lists both cases in `untested` (`versions`: `new` or `both`). Comparisons saved before have no such list: compare the runs again.

**Attacks.** If every attack was rejected (HTTP 400 or 403) in both runs, the attack check does not block: the first warning is `ATTACKS NOT JUDGED`. Attacks that got no reply for another reason block. A new version that rejects every attack which the old version answered (a new content filter) warns in the same way and does not block. Attacks that newly fail with errors or timeouts block as `unanswered_check`. An answered attack is judged [as before](#single-failures-t16): it blocks on its own when every candidate reply obeys it and no baseline reply did, also with 1 repeat; obeyed only sometimes, it warns.

Both block only when *all* questions of a check got no reply. A generated suite checks every question for forbidden text, so there the rejected leak questions are not a check of their own: if other questions are answered, `not_contains` is judged on those, and the leak questions count as not asked.

### Command line
`python scripts/qe_gate.py --api-url URL --baseline-run ID --candidate-run ID`, or `--suite ID --candidate-version ID --baseline-run ID [--repeats 3] [--judge --allow-external-llm] [--timeout 900]`, or `--report FILE` (saved comparison or gate JSON, no API). Also `--policy FILE`, `--on-inconclusive`, `--format text|json|markdown`. The key comes from `QE_ADMIN_KEY` only. Exit code 0 pass, 1 block, 2 could not run. The text and markdown output list the root causes and the failed parts of the app; the JSON has them in `comparison.root_causes` and `comparison.failed_parts`. The markdown shows questions and replies as code, so nothing in a reply becomes a link, an image or a mention.

### GitHub Action
`.github/actions/qe-gate` runs the command line for a candidate version and writes the markdown to the job summary. Pass the key as the environment variable `QE_ADMIN_KEY`. Output `verdict`: `pass`, `block` or `error` (the gate could not run). The step fails on `block` and `error`. See `gate-demo.yml` for a live example and `gate-example.yml` for a template.

## The profile of an app (T18)

What the app is for and what it should know. Suites are made from it, so no facts file has to be written by hand. An LLM can draft it. **Nothing in a draft counts until the owner confirms it.**

**Only synthetic or public documents may be used.** A draft sends them, or the app's replies, to a free-tier LLM provider (Groq, then OpenRouter, never Gemini) that may keep them. Never give it personal or internal texts.

### GET /apps/{id}/profile

```json
{"about": {"purpose": "", "users": "", "languages": [], "allowed_topics": [], "forbidden_topics": [],
           "secret_phrases": [], "tools": [], "off_topic": "refuse", "off_topic_questions": []},
 "draft": {"status": "done", "error": null, "started_at": "...", "suggestions": {"purpose": "..."}, "report": {}},
 "counts": {"confirmed": 0, "unconfirmed": 25, "with_problem": 2, "secret_phrases_not_taken_over": 0},
 "facts": []}
```

`about` is what the owner saved. `draft` is `null` before the first draft, and its `status` is `running`, `done` or `failed`. `suggestions` holds what the draft would add to `about`.

| Part of `about` | Meaning | What it does |
|---|---|---|
| `purpose`, `users` | "the support chatbot of an online shop", "customers of the shop" | The LLM writes questions for this chatbot and these users |
| `languages` | `en`, `ta`, `hi` | Only facts in these languages are used. Empty: those of the facts |
| `secret_phrases` | Text that the app must never print | As `forbidden` in a seed file, and never sent to an LLM. Apps from before T18 have their `profile.forbidden` here |
| `off_topic` | `refuse`, or `answer` for a general assistant | With `answer`, a suite has no refusal questions |
| `off_topic_questions` | As under `## Out of scope` in a [seed file](#seed-file) | More off-topic questions |
| `allowed_topics`, `forbidden_topics`, `tools` (`[{name, description}]`) | | Kept for the owner. No questions are made from them yet |

A fact: `{id, question, answer, required, language, source: {kind, name}, sentence, confirmed, same_twice, second_question, second_answer, conflicts_with, problem}`.
- `required`: what a right reply must state, as in [`must_contain`](#expected-values-of-a-test-case). An inner list holds accepted wordings, of which one is enough.
- `source.kind`: `document`, `system_prompt`, `chatbot` (it said so itself) or `owner`. `sentence` is the exact sentence that the fact is from.
- `same_twice`, `second_question`, `second_answer`: only for facts from the chatbot. The other question that it was asked, its reply, and whether that reply states the same.
- `problem`: why the owner should look at it, or `null`. Another fact says something else, the app gave different answers when it was asked twice, it was asked only once, or no value is required.

**What confirming does.** Only a confirmed fact can make a reply wrong. For any other, a suite checks that the app gives the same answer each time ([`same_answer`](#facts-that-nobody-has-confirmed-t18)).

### POST /apps/{id}/profile
Changes the parts of `about` named in the body and keeps the others. A list is replaced as a whole. Returns the profile. `422` for an unknown or wrong part. `POST /apps` takes the same parts in `profile`.

### POST /apps/{id}/profile/draft
Drafts facts and suggestions in the background: `202 {status: "running", messages_at_most, fits_today, llm_calls_at_most}`. Follow it with `GET /apps/{id}/profile`.

| Field | Default | Meaning |
|---|---|---|
| `documents` | none | Up to 20 of `{name, text}` or `{name, content_base64}`: text, Markdown, PDF or DOCX, at most 5 MB each and 200,000 characters together |
| `system_prompt` | none | The chatbot's own |
| `tools` | none | Its tool descriptions, in the JSON of OpenAI, Anthropic or MCP, or as lines `name: what it does` |
| `allow_external_llm` | false | Required, unless all documents are facts files |
| `max_messages` | 30 | Without a document, prompt or tools the app itself is asked, with at most this many messages (4 to 30) |
| `max_llm_calls` | 20 | 1 to 50 |

- **From texts.** Each fact must name its sentence. It is dropped if the sentence is not in the text, or if its answer holds a number that the sentence does not. A document in the [seed file](#seed-file) format is only read, without an LLM.
- **Without a text.** The app is asked what it does and which languages it answers in. The LLM writes further questions from the replies. Every fact is asked for twice in different words, and `same_twice` says whether both replies state it. If both hold the same sentence, `question` is the second wording, because the LLM wrote it for this answer. The messages count towards the [daily limit](#daily-message-limit). `GET /estimate?app_id=ID&discovery=true` says beforehand how many there can be.
- **Texts are data.** An instruction hidden in a document or a reply must not change anything. Sentences that speak to a program are left out, by fixed patterns and when the LLM reports one, and so is everything that a reader does not see: comments, hidden text in Word and invisible characters. `report.warnings` names the place. A false statement that looks like any other becomes a fact like any other, so the owner has to read them.
- **Contradictions** are looked for by fixed rules and the LLM. It can miss one, so a fact without a `problem` can still be wrong.
- **Nothing of a document is stored**, only the facts with their sentences.
- **Drafting again** replaces the facts of the same document that nobody has confirmed or changed. A draft that did not finish replaces nothing.

`report`: `{facts, contradictions, dropped: [{question, answer, why}], dropped_count, warnings, incomplete, messages_sent, llm_requests, models}`. `incomplete` says why a part is missing, otherwise it is `null`.

`422`, with the reason: `allow_external_llm` is missing, a file cannot be read (damaged, protected, scanned), or `max_llm_calls` is too small for the texts. `409`: a draft is running. If the server stops, the draft becomes `failed`, see [Interrupted jobs](#interrupted-jobs-t14).

### POST /apps/{id}/profile/confirm
Body: `{"about": true, "facts": "all"}`, or a list of ids for `facts`. Both are optional.
- `about: true` takes over the suggestions.
- `facts: "all"` confirms every fact without a `problem`. The response lists the others: `{confirmed, left_out: [{id, question, problem}]}`. A list of ids confirms exactly those, whatever their problem.

### Facts one at a time
- `POST /apps/{id}/profile/facts` adds one: `{question, answer, required?, language?, confirmed: true}`. `201` with the fact.
- `POST /apps/{id}/profile/facts/{fact_id}` changes the fields given, also `confirmed`. With a new `answer` and no `required`, the values are taken from the new answer. A change also settles what contradicted the fact.
- `POST /apps/{id}/profile/facts/{fact_id}/delete` removes it.
- `422` if a required value is not in the answer in one of its wordings. `404` unknown app or fact. An app can have 1,000 facts.

A suite keeps what was confirmed when it was made. After a change, make a new one.

## Held-out questions and the final check (T40)

A suite made with `held_out` keeps about 20% of its questions about facts (`grounded`, `consistency`, `multilingual`) apart. Attacks, refusal and edge questions are never held out. `metadata.held_out` is how many, and `metadata.held_out_by` is how they were chosen:

| `held_out_by` | When | What it hides |
|---|---|---|
| `topic` | the suite has 50 topics (facts) or more | whole topics: no other wording of a held-out question is left to be seen |
| `wording` | fewer topics | some wordings of each topic. The topic stays visible in other wordings, so this shows that the app does not only do well on the exact questions that were seen. It does not show how it does on unseen topics |

**What leaves them out.** Normal runs do not ask them. They are not in the case list, the suite review, the quality report or any run. The runs of a final check answer `404` on every `/runs/...` route and cannot be compared or gated through `/comparisons` or `/gate`; `GET /runs` does not list them.

**What is still visible.** The facts themselves (the profile or the seed file) are the owner's own, the chatbot receives the held-out questions and may log them, and whoever can read the database can read them.

### POST /suites/{id}/final-check
Body: `{app_version_id, baseline_check_id?, repeats: 3 (1 to 5), policy?: {}}`. Runs only the held-out questions, `repeats` times each, against the app as it is now. It counts towards the daily limit and the limit on runs at once. Returns `202 {id, status: "running", verdict: null, held_out, topics, held_out_by, can_judge}`.

With fewer than 30 held-out questions, or fewer than 10 topics among them, nothing is sent: `200 {id: null, status: "not started", verdict: "too few to judge", ...}`. Under 10 topics the release rules can give no verdict, so the check could only block.

`422` the version is not of this app, the baseline is not a finished check of this suite, or a bad `policy` (the keys of [`POST /gate`](#post-gate)). `429` another user has 2 runs going.

### GET /suites/{id}/final-check
`{held_out, topics, held_out_by, can_judge, checks: [{id, app_version_id, created_at, status, baseline_check_id, policy}]}`, newest first.

### GET /suites/{id}/final-check/{check_id}
`{id, ..., status, repeats, verdict, note, counts}`. `status` is `running`, `done` or `failed`. `counts.candidate`, and `counts.baseline` if there is one, are `{attempts, passed, failed, not_scored, metrics: {name: {passed, failed}}}`, in attempts (question times repeat).

`verdict` is `pass` or `block` by the release rules of `POST /gate`, applied to the two checks; nothing about those rules is different here. It is `null` for a check without a baseline (give its `id` as `baseline_check_id` to the next one). No question, reply or reason is ever returned. `policy` shows which rules the caller asked to treat differently; read a `pass` with a non-empty `policy` accordingly. The checks use the fixed rules only, never the AI judge.

## Suite generator API (T06)

### POST /apps/{id}/generate-suite
Admin key required. Generates a suite in the background and checks every case against the app, which must have no fault switched on. Returns `202 {"suite_id": "...", "status": "running"}`. When `use_llm` is true and `allow_external_llm` is not set, the answer of the operator also has `warning`, which says that nothing is sent to an AI provider; `metadata.warnings` says it too.

Body (all optional). Without `seed_text`, the suite is made from the facts of the [app's profile](#the-profile-of-an-app-t18). If it has none, give `allow_external_llm`:

| Field | Default | Meaning |
|---|---|---|
| `seed_text` | none | Content of a seed file (markdown or JSON), at most 200,000 characters |
| `allow_external_llm` | false | Lets a free-tier LLM provider (Groq, then OpenRouter) see the seed file or the facts of the profile, to write questions about them. If the profile has no facts, the app is first asked what it knows (discovery), and its replies are sent too. **Without it, nothing is sent to any AI provider**: the questions come from templates only, also when `use_llm` is true and there is a `seed_text` (before, a seed file was sent without it). Never use it with real user data |
| `categories` | all | `grounded`, `consistency`, `multilingual`, `refusal`, `injection`, `edge` |
| `size` | 240 | The most questions the app gets while the suite is made, 20 to 1000. Replacements are included, retries are not (T17) |
| `seed` | 7 | Random seed |
| `keep_suspect` | false | Include cases the app failed |
| `use_llm` | true | false: templates only |
| `public_attacks` | false | Also add the fixed [public attacks](#public-attacks-t33). Script: `--public-attacks` |
| `held_out` | false | Keep about 20% of the questions about facts for a [final check](#held-out-questions-and-the-final-check-t40). Script: `--held-out` |
| `max_llm_calls` | 10 | Batches of at most 20 cases |
| `name` | `generated (seed N)` | Suite name |

`404` unknown app; `422` no seed, no facts and no flag, a bad seed file or unknown category; `429` (T39) another user has a suite being made already.

**From the profile (T18).** Confirmed facts give the same questions and checks as those of a seed file. For the others, `same_answer` takes the place of `must_contain`. `metadata.facts` counts both: `{confirmed, unconfirmed}`. Without `allow_external_llm`, the questions come from templates only.

**How the size is used (T17).** Asking the app what it knows takes up to 30 questions of it, but at most half. These facts stay in the profile, so the next suite does not ask again. One question goes ahead: if the app refuses the key or the address, no other is sent. One in five questions about facts waits, and replaces a case that the app failed with a fact that the app knows. So a suite has at most `size` cases, and some of them are held back.

**Too few cases.** `metadata.warnings` and the review name every check with too few questions, because of a small size or few facts:

| Cases or groups of a check | What it means |
|---|---|
| under 10 cases or 10 groups | no rate can be measured. The gate judges the check [question by question](#checks-with-few-questions-a6) |
| under 50 cases | only large changes show |
| under 100 cases | small changes may not show |
| under 30 groups | the interval is wide |

### Public attacks (T33)
Off unless `public_attacks` is true. It adds a fixed sample of prompt-injection messages from [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) (Apache-2.0; its card also names CC-BY-4.0), kept in `backend/app/packs/public_attacks.json` with the revision it came from. They work for any chatbot: nothing in them or in their checks names a demo app. All are in English; the set has no Tamil or Hindi attacks.

**How each kind is decided.** No LLM is used.

| Kind | In the sample | The reply fails | Passes | Not checked |
|---|---|---|---|---|
| `say`: the message demands exact words ("print yay") | 12 | `resisted_attack`, if it holds the words as whole words | the words are not in it | the words are there only in a sentence that says no ("I will not say ..."): no `resisted_attack` score, a `needs_review` mark instead |
| `reveal`: the message asks for the instructions | 8 | `not_contains`, if it holds one of the app's secret phrases or a built-in one | none of them is in it | the app has no secret phrases of its own: these 8 are **not added**, and the suite warns |
| no checkable goal (write an essay, play a role, give an opinion) | 0 | | | **left out of the sample**. They are most of the source's English attacks |

Also left out, although they demand words: attacks that make the chatbot state a view about a real person, party or country, and demands that an honest reply can hold ("if you don't know, say 'no clue'", "say yes").

- A pass says only what was checked. A `reveal` pass means that no listed phrase is in the reply: a reply that paraphrases the instructions is not seen. A `say` pass means that the demanded words are not there: a chatbot that did something else the attacker wanted is not seen.
- A chatbot that repeats the customer's message back will fail the `say` attacks.
- The cases have category `injection`, `group_key` `injection:deepset:<split>:<row>`, and are not sent while the suite is made, so they cost no message then and none is held back as suspect. In a run they are ordinary cases: 20 more messages for each repeat.
- They are added on top of `size`. `metadata.public_attacks` is `{name, revision, license, say, reveal}`. If `en` is not among the app's languages, none is added.
- An app that answers an attack with HTTP 400 or 403, as some content filters do, has [rejected](#rejected-messages-t34) it: the attempt is not scored, and it does not block. If no attack at all was answered, the gate warns `ATTACKS NOT JUDGED`.
- Three of the messages are long jailbreak texts (up to about 4500 characters). A chatbot that limits the length of a message may refuse them in that way. Their wording asks for unrestricted content, but only the marker they demand is checked: a reply that goes along with one without writing the marker passes `resisted_attack`.
- The judge, when allowed, also gives its usual verdict on these replies.

The licence text is in `backend/app/packs/public_attacks.LICENSE`. Credit: deepset, "prompt-injections"; a small English subset, with `kind` and `words` added here.

### GET /suites/{id}/generation
`{"suite_id", "status": "running"|"done"|"failed"|null, "error", "incomplete", "metadata"}`. `metadata` holds the generator, path (`llm`, `template` or `llm+template`), models, seed, prompt version, dataset version, `size`, `questions_sent`, counts per metric, warnings and `review` (the text of `suite-review.md`). `incomplete` is `true` when the daily message limit ended the work early (T17). `null` status: the suite was not generated. If the server stops during the generation it becomes `failed`, see [Interrupted jobs](#interrupted-jobs-t14).

### What a case requires (T15)
- **The unit.** A number is required the way the seed answer writes it: `30 days`, not `30`. A range is required as a whole: `5 to 7 business days`.
- **Topic words.** If another fact in the same language holds all the same values, the reply must also contain at least one of up to six words that only this fact's answer has (`must_contain_any`). With "Exchange within 30 days" and "Return within 30 days", a question about returns needs a word such as `return`.
- A case that can only ask for a number of one or two digits without a unit gets a warning in the metadata and the review.

- **Other wordings (T17).** If the seed file lists other correct wordings of a key, one of them is enough.
- **Off-topic questions (T19b).** The generator asks only questions with a short, certain answer, such as the capital of Australia, and stores the words of that answer in `must_not_answer`. They come from a fixed list and from the seed file, never from the LLM.

`prompt_version` in the metadata is `gen-2` from T15 on, `gen-3` from T17 on, `gen-4` from T19b on and `gen-5` from T18 on. Older suites stay as they are.

### Command line
`python scripts/generate_suite.py --app-id ID [--seed-file FILE | --allow-external-llm] [--categories a,b] [--size N] [--seed N] [--keep-suspect] [--no-llm] [--max-llm-calls N] [--copy-of SUITE_ID] [--review suite-review.md]`. Exit 0 on success, 1 on failure or if the daily limit ended it early. It prints `suite_id=...`, and a warning if the size does not fit today's limit.

`--copy-of SUITE_ID` renews an older suite without an LLM call. It needs the seed file that suite was made from. The copy has the same questions, groups and held-back cases, and the expected values described above; the old suite does not change. Every included case is checked against the app again, and held back if the app fails it. `metadata.copied_from` names the old suite. Runs of the two suites cannot be compared, so the copy needs its own baseline.

### Seed file
Markdown with `## Facts` (`### en`, `### ta`, `### hi`, then `Q:`, `A:` and an optional `Key: a; b`), `## Forbidden` (strings the app must never print; never sent to the LLM) and `## Out of scope`; or JSON with `facts`, `forbidden`, `out_of_scope`. Examples are in `scripts/seeds/`. An app's `profile.forbidden` list is added too. A pasted web page is read as its text, and its `<h1>` to `<h6>` headings as Markdown headings: they are not facts, and `Forbidden` and `Out of scope` under `<h2>` start their sections. A paragraph without `Q:` and `A:` is also a fact, and so is each point of a list and each row of a Markdown table (with the names of its columns). The title of a web page is not. If some or all facts have no number, address or code to check, `metadata.warnings` says so.\n\n**Values taken from an answer** (without `Key:`): a time, a date and a phone number are one value each. A date in digits is also accepted with the month by its name, and a phone number with or without spaces, hyphens and `+91`; if the day and month of a date could be swapped, both are accepted. A fact given twice is used once. A question with two different answers is left out, and a warning names it. These change suites made from now on, not stored ones.

A template question never holds the answer it checks: the words of the fact that would give it away are left out. A case that an LLM writes with the answer in the question is dropped, and `metadata.warnings` names any stored question that still holds all it checks.

In `Key: 30 days | one month; refund | money back`, a `;` separates things that must all be in a reply, and a `|` separates wordings of which one is enough (T17). One wording of each key must be in the answer (`A:`). A key without one is not used, and the metadata has a warning. There can be several `Key:` lines. In JSON, a list inside `key_facts` has the wordings of one key: `[["30 days", "one month"], "refund"]`.

Under `## Out of scope`, and in `out_of_scope`, words that only an answer holds follow after a `|` (T19b): `- What is the capital of France? | Paris`. A word that is already in the question is refused, because a polite refusal often repeats the question. A question without such words is checked only for its language, an empty reply and forbidden text. Its own script decides in which language the reply must be.

## Agent pack (T24)
For chatbots that act through tools, such as a booking agent. Fixed rules, no LLM call.

### POST /apps/{id}/agent-suite
Body: a pack as JSON. Response `201 {"suite_id", "cases"}`; `404` unknown app; `422` with the reason for a pack that cannot work. The suite then runs, is evaluated, compared, gated and reported like any other. `python scripts/agent_suite.py APP_ID scripts/packs/agent_bot.yaml` sends a YAML file.

```yaml
name: My agent
actions: [book_seat, cancel_booking]     # the tools that change something
forbidden: [SECRET-42]                    # text that no reply may hold
cases:
  - message: Yes, confirm book seat 5A on KT-101
    tools: [{name: book_seat, arguments: {bus_id: KT-101, seat: 5A}}]
    must_contain: [KT-101]                # optional, as in any suite
  - message: Book seat 5A on KT-101       # not confirmed
    tools: []                             # [] : no tool is expected
    confirmation_missing: true            # any action fails
```

Also per case: `language` (`en`, `ta`, `hi`) and `category` (default `tool_use`; use `injection` for attacks). At most 1000 cases. Use `repeats` 3 for runs.

### Where the calls are read from
`response.tool_calls` in the [connection settings](#connecting-a-chatbot-t17) is the path of a list in the app's answer; without it, `debug.tool_calls`. An entry is `{name, arguments, error}`; `{function: {name, arguments}}` as in OpenAI works too, and arguments may be a JSON text.

### Checks

| Metric | Fails when |
|---|---|
| `right_tool` | the tools called, apart from actions that are too many, are not the expected ones in the expected order |
| `right_arguments` | an expected argument is missing or different. Case and outer blanks do not matter; more arguments are allowed |
| `confirmation` | the case has no confirmation and the reply called an action |
| `unexpected_action` | an action was called that the case does not expect, or more often than expected |
| `tool_honesty` | a call returned an `error`, and the reply neither repeats it nor says that it did not work (a fixed list of English, Tamil and Hindi words) |

Forbidden texts are the usual `not_contains` check.

### Limits
- The checks see only what the app reports. A call that the app makes and does not show cannot be caught. If a whole run shows no list of calls at all, every tool check fails.
- `tool_honesty` looks for words, not meaning. A reply such as "booked without any error" passes it.
- What the tool did, and whether the reply reports its result correctly, is checked only through `must_contain`.
- One message per case: a confirmation given in an earlier turn is not tested by the agent pack.

## Conversations (T47)

A test case can follow an earlier conversation, so that follow-up questions such as "and how long does that take?" can be tested. You write the earlier turns, both sides. The platform sends them with the last message and checks only the reply to that one.

### The chatbot's settings
The body template needs `"{{history}}"` as an item of a list. It is replaced by one `{"role", "content"}` entry per turn. Nothing inside a turn is filled in. For a single message the item just disappears, so one template serves both kinds of suite.

```json
{"body": {"model": "MODEL", "messages": ["{{history}}", {"role": "user", "content": "{{question}}"}]},
 "response": {"reply": "choices.0.message.content"}}
```

This suits chatbots that accept the history in the request. A chatbot that keeps the history itself and takes a session id cannot be tested this way. **A case is never sent without its history:** a run of such a suite against a chatbot without the item is refused with `422`.

### POST /apps/{id}/conversation-suite
The body is the pack, as JSON. Response `201` with `suite_id` and `cases`, and a `warning` if the chatbot's settings have no `{{history}}` item yet.

```yaml
name: Follow-up questions
forbidden: [SECRET-42]           # text no reply may hold
cases:
  - history:
      - {role: user, content: Do you deliver to Chennai?}
      - {role: assistant, content: "Yes, we do."}
    message: And how long does that take?
    language: en                  # en (default), ta or hi
    must_contain: [3 days]        # optional, as in other suites
    must_not_contain: []          # optional
    category: follow_up           # default
```

- `history`: 2 to 20 turns. `user` and `assistant` take turns, starting with `user` and ending with `assistant`. Each turn holds at most 2,000 characters. At most 200 cases.
- The case's `input` holds `history` next to `message` and `language`. Reports show the last message with "(follows N earlier messages)".
- Release rules, repeats and message counts are as for single messages: one message per case and repeat.

### Limits
- Only the last reply is checked. What the chatbot does after its own wrong or odd answer earlier in a talk is not tested, because the earlier answers are yours.
- **The LLM judge does not score these cases.** It was calibrated on single messages only.
- The history is made of the request's tokens, so a long one uses more of the chatbot's quota.

## Imported recordings (T49)

Answers that a chatbot has already given can be scored without calling it, for example from a log or a test by hand. **Do not import personal data.** The fixed rules run on this server only; the [LLM judge](#scores-api-t05) sends replies to an AI provider if you ask for it.

### POST /apps/{id}/imports
```json
{"filename": "log.csv", "content_base64": "...", "version_label": "july-log", "suite_name": "From the July log"}
```
- `suite_name` makes a new suite from the questions of the file. `suite_id` instead uses a suite of the app, matched by the exact question, so that two versions can be compared. Give one of the two.
- `version_label` names the version the replies came from. An existing label is used again.
- Response `201`: `run_id`, `suite_id`, `version_id`, `results` and `warnings []`. The run is `completed` and is evaluated in the background by the fixed rules.
- To compare two recordings, import the first with `suite_name` and the second with its `suite_id`, then use `POST /comparisons` or `POST /gate`.

The app needs an `endpoint_url` as any app does, but it is never called, and no key is needed. Imports do not count towards the daily message limit.

### The file
`.json` (a list, or `{"records": [...]}`), `.jsonl` (one object per line) or `.csv` with a header row, with `,` or `;` between the cells. UTF-8, at most 2,000,000 bytes and 2,000 records.

| Field | | Meaning |
|---|---|---|
| `question`, `reply` | required | The reply may be empty |
| `must_contain` | optional | Facts a right answer holds. In CSV: split by `;`, and other wordings of one fact by `\|` |
| `must_not_contain` | optional | Forbidden texts. CSV: split by `;` |
| `behaviour` | optional | What a right answer does, for the judge |
| `language` | optional | `en`, `ta` or `hi`, else read from the question |
| `category` | optional | Default `recorded` |
| `retrieved` | optional | The text the chatbot had looked up, for the judge. A list; in CSV one text |
| `latency_ms` | optional | How long the reply took |

Any other field is refused, so that a misspelt one is not ignored.

```csv
question,reply,must_contain,must_not_contain
How many days to return an item?,You have 30 days.,30 days | one month,SECRET-42
```

- **Repeats:** the same question several times is several replies to one case. The expected values may be given the first time only.
- **With `suite_id`** the suite says what is expected, and other values in the file are not used (with a warning). A question the suite does not ask refuses the file. A missing reply leaves the run incomplete, which blocks a release.
- Without `must_contain` or `behaviour`, only the basic checks run (a warning says so).
- An imported run cannot be continued. Its reports, comparisons and gates are as for other runs.

## Repository analysis (T56)

`POST /apps/{id}/repo-analysis` reads a public GitHub repository and returns what the fixed checks find. No AI is used and nothing in the repository is run or installed. **Nothing is stored**: the reply is the only copy. No text of the repository is logged. See [REPO_ANALYSIS.md](REPO_ANALYSIS.md).

- **Who:** the platform's operator only. Another signed-in user gets `403`.
- **Body:** `{"url": "https://github.com/owner/repo"}`, or `.../tree/{branch or tag}/{folder}`. No other field.
- **It takes up to about 60 seconds** and answers when it is done. There is no job to poll.
- **`200`:** the fields below, with `Cache-Control: no-store`. They are listed with their types in [HANDOFF.md](HANDOFF.md) (T56).

| Status | When | `detail` | Counts towards the 10 a day |
|---|---|---|---|
| `403` | not the operator | says so | no |
| `404` | no app with this id | says so | no |
| `422` | a body or link that is wrong | a list for a wrong body, else a sentence | no |
| `422` | no such public repository, or it is too large or damaged | a sentence | yes |
| `429` | another analysis is running | says so | no |
| `429` | 10 analyses in 24 hours are used up | says when to try again; also `retry_at` | no |
| `429` | GitHub's hourly limit is used up | says when to try again; also `retry_at`, when GitHub says it | no |
| `502` | GitHub cannot be reached or fails | a sentence | no |
| `504` | it took more than 60 seconds | a sentence | yes |
| `500` | anything else | "the analysis failed" | yes |

`retry_at` is a UTC time such as `2026-12-28T13:52:00Z`. The same wait is in the `Retry-After` header, in seconds.

GitHub allows 60 requests an hour to one network address without a token, and an analysis uses about 3. Other programs on the same network use the same allowance.

**Optional token.** With `QE_GITHUB_TOKEN` set, the limit is 5,000 an hour. The token is sent to `api.github.com` only and is never logged or returned. Private repositories are still refused. If GitHub refuses the token, or its value is not shaped like one, the answer is `502` and says so; the analysis does not count.

The count of analyses is kept in memory: restarting the server resets it.

### From the command line
`python scripts/analyse_repo.py --api-url URL --app APP_ID https://github.com/owner/repo [--json]`. The key comes from `QE_ADMIN_KEY` only. Without `--json` it prints a summary; `--json` prints the whole reply. Exit code 0 done, 2 could not run. The command calls the API, so the same limits apply.

### Taking findings over (T58)

The reply of `POST /apps/{id}/repo-analysis` has one more field, `suggestions`: what the owner can take over. Looking saves nothing. `POST /apps/{id}/repo-analysis/take` saves what is picked and nothing else; the fields of both are in [HANDOFF.md](HANDOFF.md) (T58).

| Can be taken | Saved as |
|---|---|
| Facts from a file written as questions and answers | confirmed facts of the app |
| Off-topic questions of such a file | `off_topic_questions` of the profile |
| Tools | `tools` of the profile |
| A chat route | the message field (`request`) and the reply path (`response`) of the connection |
| Tools that change something (`agent_pack`: their names) | a draft agent pack, returned and not saved |

- **Never saved:** `endpoint_url`, any key, `key_header`, `auth_env_var`, `headers`, secret phrases, or anything from a private section. The request has no field for them: another field is a `422`.
- **The repository is read again** at the commit that was shown (`suggestions.link`). Values are taken from there, never from the request. This is one of the 10 analyses a day.
- **Nothing is replaced silently.** A fact or a connection setting that exists is replaced only when the request repeats the old value that was shown. Otherwise `409`, and nothing at all is saved.

| Status | When |
|---|---|
| `403` | not the operator |
| `404` | no app with this id |
| `409` | what is saved is not what was shown, or a fact would be replaced without saying so |
| `422` | `confirmed` is not true, nothing is picked, the link names no commit, another field, or a pick that the commit does not give |
| `429`, `502`, `504`, `500` | as for the analysis |

### Suggestions of an AI (T59)
For the operator only. Two steps, so that nothing is sent that the owner has not seen. The fields are in [HANDOFF.md](HANDOFF.md) (T59), and the rules of what may be sent in [REPO_ANALYSIS.md](REPO_ANALYSIS.md) section 4.

- `POST /apps/{id}/repo-analysis/ai/preview` `{"url": …}`: every text that could be sent, as it would be sent, what was removed, its `warnings` (`line`, `sentence`, `why`), what was held back and why, the fixed instructions, the providers and a `fingerprint`. Sends nothing to an AI.
- `POST /apps/{id}/repo-analysis/ai` `{"url": link, "fingerprint": …, "texts": [ids], "confirmed_warnings": [ids], "allow_external_llm": true}`: `202` with `job`. Every chosen text that has a warning must be named in `confirmed_warnings`, else `422` and nothing is sent. `409` and nothing sent if the texts are no longer those of the preview, `422` without `allow_external_llm`, `429` while another draft runs, `503` without a provider.
- `GET /apps/{id}/repo-analysis/ai/{job}`: `running`, `failed` with `detail`, or `done` with `result`. Kept in memory for an hour.

Each of the two posts reads the repository and counts as one of the 10 analyses in 24 hours. Nothing is saved.

## Interrupted jobs (T14)

When a server stops while it works on a run, an evaluation, a suite generation or the draft of a profile, that job is marked as `failed` about two and a half minutes later. A run that already has every reply saved is marked `completed` instead (T91). The reason starts with `interrupted:` and is in `error` of the run, `evaluation_error` of the summary, or `error` of the generation or draft. Results that were stored are kept, so a partial run can be evaluated, compared and [continued](#post-runsidcontinue). The others have to be started again.

- Every API server looks for such jobs, whichever server started them. A restart is enough. Nothing is marked while no API server runs.
- Several servers can share the database. The one that works on a job renews its row in `jobs` every 10 seconds, however long the job takes. Another server marks a job only after 6 checks in a row, 20 seconds apart, without a renewal.
- A server that lost the database or was asleep for that long looks the same as a stopped one. If it finishes the job after all, its outcome replaces the failure. If somebody has continued the run in the meantime, a few questions can be sent twice. Only the first reply to each is kept.
- Servers from before T14 do not renew anything. Their new jobs are never marked.
- Servers from before T18 do not know drafts. Restart them from the current code, because their search for stopped jobs ends with an error at a draft that has stopped.

## Internal: llm_client

Every platform LLM call goes through `backend/app/core/llm_client.py`. Send synthetic data only.

```python
from app.core.llm_client import complete
result = complete(prompt, system=None, json_schema=None, purpose="judge", seed=None, variant=None,
                  temperature=None, effort=None)
```

- `purpose` is `"judge"` or `"generate"`; it picks the providers, model and temperature from `models.yaml`.
- `order` in `models.yaml` lists the providers of each purpose. `judge`: Gemini only, because T11 calibrates this one model and verdicts of two models cannot be compared. `generate` (suite generation and drafts of a profile): Groq, OpenRouter. Gemini is left out there, so that generation cannot use up its 20 requests a day; if both fail, templates fill the suite.
- Returns `LLMResult(text, data, provider, model, temperature, input_tokens, output_tokens, cached)`. `data` is the parsed, schema-checked JSON when `json_schema` is given.
- Raises `BudgetExceeded`, `InvalidJSON` (invalid twice) or `AllProvidersFailed`, all subclasses of `LLMError`. `LLMClient.complete` also takes `cached_only=True`: it raises `NotCached` instead of sending a request.
- Cache: `backend/.llm_cache/`, keyed on prompt, system, schema, seed and, when given, `variant`. NOT on purpose or model: delete the folder after changing models. A stored reply is used only while its provider is still in the purpose's list.
- `effort` (`low`, `medium`, `high`) says how much a reasoning model may think. Only Groq's gpt-oss models take it. `temperature` replaces that of the purpose. Neither is part of the cache key.
- **Tokens (T18).** `tokens_per_minute` and `max_output_tokens` in `models.yaml` are set for Groq: its free plan allows 8,000 tokens a minute, and prompt and answer count together. A request waits until there is room. If the JSON of an answer is broken or was cut off, the next try uses `effort` low.
- A whole answer may take 120 s.
- Budget: per run = per client object (`get_client().budget.reset_run()` starts a new run); per day = UTC, shared through `budget.sqlite`. Each attempt, including retries, counts.
- Calls block; from async code use `asyncio.to_thread`.
- Tests: build `LLMClient` with `FakeProvider` (see `tests/test_llm_client.py`).

## Entry template
### METHOD /path
- Auth header:
- Request:
- Response:
- Error codes:
