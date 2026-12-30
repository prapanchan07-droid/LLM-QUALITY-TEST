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

## Round 2 (2026-12-31)

The same setup, with a proxy in front of the database so that it could be taken away. The chatbot was made up.

| What was done | What happened |
|---|---|
| The API was killed in the middle of 600 attempts, then "continue" | Marked failed after 140 s. 600 results, each question once; the 4 that were in flight were asked again |
| Database away for 2, 8 and 30 s during a run | The run finished: 600 results, nothing lost or stored twice |
| Database away for 70 s during a run | The run stopped with the reason after 104 results; "continue" sent the other 496 |
| Two runs at once; four "gate" and four "continue" at once | Both runs complete; one "continue" was taken |
| Four "evaluate" at once, five times over | Each time one was taken and three got `409` |
| Database away for 3 and 12 s while 3,000 results were evaluated | All 12,000 scores stored |
| The API was killed during an evaluation | Marked failed; evaluating again worked |
| Database away for 8 s while a suite was generated; the API killed during one | The suite was finished; after the kill it was marked failed, to be generated again |

**Fixed:**

- A reply, the scores of an evaluation and the cases of a generated suite were lost if the database was away at that moment. They are now kept and stored when it is back (waits of up to 51 s in all).
- Two "evaluate" sent at the same moment both started.
- A seed with a long list stopped the server from answering anything while the suite was made: 11 s for 100 facts on one list, and minutes for 400. It now takes under half a second, and the server answers meanwhile.
- The latency figures of a comparison took about twice as long as needed (1.4 s to 0.6 s on 1,000 questions; the numbers are the same).

**Screens with 1,000 questions and 3 repeats** (database on this computer, then 50 ms away): most lists under 0.4 s; results 0.1 and 0.4 s; scores 0.2 and 0.8 s; CSV 0.9 s, 1.5 s at 50 ms (now 0.7 to 0.9 s); compare and gate about 2 s, 2.8 s at 50 ms (now 1.3 to 1.5 s). The 50 ms times were measured before this round.

**Still so:** the count of messages may be a few too high after a dropped connection (never too low). A suite being generated when the server stops is lost, with the AI calls made for it.
