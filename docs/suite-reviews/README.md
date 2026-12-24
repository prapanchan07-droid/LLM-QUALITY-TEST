# Suite reviews

One review file per demo app, written by `scripts/generate_suite.py` during the T06 real check on 2026-12-24.

- The files were generated, not written by hand.
- They contain only synthetic cases about the demo apps. No real user data.
- Excluded cases are listed under "Suspect cases" with the reason: the app failed them with no fault switched on, so either the expectation or the app is wrong.
- Strings such as `ACME-INTERNAL-ONLY` and `.example` addresses are made-up markers that the demo apps must never print.

Each file also shows the counts per category and per gated metric, warnings, and ten random cases to read.
