# Browser check checklist (~10 minutes)

1. Start one API server (`8010`) from `backend/`: `..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010`
2. Start `mock_app` (`8001`) and the dashboard (`5173`, `VITE_USE_MOCK=false`, `VITE_API_URL=/api`).
3. Open `http://127.0.0.1:5173` — without a key you see **"Enter the admin key"**. Enter `QE_ADMIN_KEY` in the header box.
4. **Apps:** Click **Apps** — registered apps list appears with no keys/URLs exposed. Add form explains keys belong in server `.env` ending in `_TEST_KEY`.
5. Click **Connection settings** on an app — presets (**Simple**, **OpenAI-style**, **x-api-key**), write-only blank fields, and daily usage appear.
6. Click **Test connection** — plain-language result appears (or field picker buttons if `reply_not_found`).
7. **Runs:** Click **Runs** — new-run bar defaults to **3 repeats** and shows message estimate / remaining today. Runs show names, 8-char IDs, local time zones, and `completed` note.
8. **Run detail:** Open a completed run — test questions appear, `Use AI judge` starts unticked (with quota note), failed runs show `error` text and **Replies that failed**, stopped/failed runs show **Continue** or **Retry failed replies (N)** (with a check-first warning if every question timed out), and older runs with all replies saved show **Mark as finished**.
9. Toggle **Failed only** on Run detail — only failing results remain visible.
10. **Compare:** Click **Compare** — candidate dropdown offers only same-suite runs; clicking a past item opens it **above** the list, highlights the row, and caps at 10 with **Show more**.
11. Verify **Single failures that block a release**, **Root causes** (zero counts hidden), and judge note (**"The LLM judge was not used."** if neither run was judged).
12. **Gate:** Click **Gate** — open a past `block` gate; plain labels appear for `broken_fact`, `forbidden_phrase`, `built_in_phrase`, plus comparison table and root causes.
13. **Generate suite:** Click **Generate suite** — size reads **Most questions sent**, capped to `left_today`, with estimate banner. Leave **No LLM** ticked.
14. **Cases:** Click **Cases** — plain-word `Expected` (nested lists as `a or b`, `must_contain_any` as **At least one of**), collapsed **Must not mention**, **Show raw**, and excluded explanation appear.
15. When done, stop the servers cleanly (`Ctrl+C`).
