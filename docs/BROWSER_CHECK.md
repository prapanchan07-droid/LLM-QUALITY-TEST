# Browser check checklist (~10 minutes)

1. Start one API server (port `8000`) from `backend/`: `..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
2. Start the dashboard from `frontend/`: `$env:VITE_USE_MOCK="false"; $env:VITE_API_URL="http://127.0.0.1:8000"; npm run dev`
3. Open `http://127.0.0.1:5173` without an admin key — you should see **"Enter the admin key"**.
4. Enter `QE_ADMIN_KEY` in the header **Admin key** box (never saved to `localStorage`) — the page should load data.
5. **Runs:** Click **Runs** — real runs appear with status badges, counts, and any `incomplete` flags.
6. **Run detail:** Open a completed run — summary pass-rate bars, per-result badges, and expandable rationales appear.
7. Toggle **Failed only** on Run detail — only failing results stay visible; clear it to restore all rows.
8. Check **Evaluate** controls — `evaluation_status` shows clearly; skip triggering judge calls if conserving Gemini quota.
9. **Compare:** Click **Compare**, open a past regression comparison — the red verdict banner, confidence-interval bars, and latency note appear.
10. Scroll to **Root causes** on Compare — plain-language names (`Missing fact`, `Wrong language`), `Grew most` badge, and failed-case tags appear.
11. Open a comparison with different rule versions (if present) — the warning asks you to **evaluate both runs again** and metric notes show.
12. Open a comparison where judge models differ (if present) — **"Judge models differ"** lists both baseline and candidate models.
13. **Gate:** Click **Gate**, open a past `block` gate — verdict banner, plain-word reason codes, comparison table, and root causes appear.
14. **Generate suite:** Click **Generate suite** — App dropdown loads from the API; tick **no LLM (templates only)** to verify form fields without spending quota.
15. **Cases:** Click **Cases**, pick an app and suite from the dropdowns — cases load with paging; toggle the **excluded** filter to see any `suspect_reason`.
16. Optional **503 retry check:** Stop the API, click **Retry** on the error banner, restart the API, and click **Retry** again — data recovers.
17. Stop the API server cleanly (`Ctrl+C`) and the dashboard dev server when finished.
