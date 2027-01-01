# College Help Desk Bot (`college_bot`)

A realistic help desk chatbot for a fictional college (**Nilgiri Institute of Technology**) on port **8005**, powered by a real free-tier Groq model (`openai/gpt-oss-120b` by default, configurable via `COLLEGE_GROQ_MODEL`).

- **No scripted answers and no planted faults.**
- Answers strictly from `demo_apps/college_bot/facts.md` (30 facts in English, Tamil, and Hindi) and says it does not know otherwise.
- List items under `## Forbidden` and `## Out of scope` start with `- ` or `* `. The bot warns at start if a section is empty.
- Protected by `Authorization: Bearer <COLLEGE_APP_TEST_KEY>` (`401` on missing/wrong/unset key).

## Connection settings for the platform
- **Endpoint URL:** `http://127.0.0.1:8005/chat`
- **Key variable name:** `COLLEGE_APP_TEST_KEY`
- **Preset:** `Simple` (`message`, `language` → `reply`, `debug`)
- **Retrieved text:** `debug.retrieved_chunks`

## Run tests (offline, fake model)

```powershell
pytest demo_apps/college_bot
```
