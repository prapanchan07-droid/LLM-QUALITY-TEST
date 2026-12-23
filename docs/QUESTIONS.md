# Open questions

| # | Date | Asked by | Question | Safest assumption meanwhile | Answer |
|---|------|----------|----------|-----------------------------|--------|
| 1 | 2026-12-23 | Claude Code | `docs/SRS.md` does not exist. Where are the requirements? | No requirements are assumed; no feature work until it is added. | Added as `docs/SRS.md` (a Word file despite the `.md` name). |
| 2 | 2026-12-23 | Claude Code | No task briefs exist for T01 to T12. Who provides `docs/tasks/TNN.md`? | No task is started without a brief. | T01 to T03 added; T04 to T12 still missing. |
| 3 | 2026-12-23 | Claude Code | The folder is not a git repository and has no remote. Which remote should task branches be pushed to? | Git is left uninitialised until answered. | Initialised locally in T01. Remote still needed. |
| 4 | 2026-12-23 | Claude Code | NFR-1 needs model, prompt version, dataset version, seed and temperature per run, and FR-4 needs versioned datasets. The T01 table list has no columns for them. Add them in a later migration? | Schema follows the T01 brief exactly. | Yes: added in `002_run_reproducibility.sql`. |
| 5 | 2026-12-23 | Claude Code | `docs/SRS.md` is a .docx file. Convert it to Markdown so agents can read it directly? | Left as is; text extracted when read. | Yes: converted in T01b. |
| 6 | 2026-12-23 | Claude Code | FR-30 says HTTP 429, timeouts and cold starts are infrastructure errors, retried after a warm-up call. The T04 brief retries only 5xx and connection errors. When should FR-30 be implemented? Scoring (T05) must not count these errors as quality failures meanwhile. | Followed the T04 brief. | |
| 7 | 2026-12-23 | Claude Code | The platform API has no authentication. Which task adds it, before any non-local deployment? | Run on 127.0.0.1 only. | |
