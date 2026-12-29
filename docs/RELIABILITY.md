# Reliability checks (2026-12-29)

A real API server on a spare port, a temporary local database and a made-up slow chatbot.

| What was done | What happened |
|---|---|
| The API was killed in the middle of a run of 160 questions and started again | The run showed "running" until the watcher marked it failed, 139 s later. "Continue" then sent the 115 missing questions: 160 results, no errors |
| Two runs of 40 questions at once, on an app limited to 60 messages a day | The chatbot got exactly 60. Both runs ended with "daily message limit reached" and can be continued |
| The chatbot was killed in the middle of a run of 60 questions | The run ended "completed" after 188 s with 40 connection errors. With the chatbot back, "continue" asked those 40 again: no errors |
| 2,000 questions with 5 repeats (10,000 results) | Run 16 s with an instant chatbot, scoring 19 s, comparison 4 s |

**Fixed:** a run could be evaluated while it was already being evaluated, which with the judge on spends its quota twice. It now answers `409`.

## Open, for the owner

- **A dead chatbot is retried question by question.** Each attempt is tried four times with waits, about 19 s here. A suite of 240 questions with 3 repeats would take about an hour, and on a hosted chatbot the retries use up the daily message limit. Stopping a run after, say, 10 attempts in a row without a connection would end it in minutes; it can be continued later.
- **A run cannot be cancelled.** Only stopping the server ends it early.
- **A chatbot that never answers** takes the time limit (30 s) for every attempt: 240 × 3 attempts, 4 at a time, is about 90 minutes.
- After a restart, a run stays "running" for about two minutes before it can be continued.

## Not tested

A database that goes away mid-run on a real network (covered by tests with a closed connection), a hosted chatbot that sleeps, and the judge's quota running out (covered by tests with fake replies).
