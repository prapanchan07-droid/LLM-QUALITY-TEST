# Suite reviews

Two review files per demo app, written by `scripts/generate_suite.py`:

- `suite-review-<app>.md`: the suites of the T06 real check on 2026-12-24.
- `suite-review-<app>-strict.md`: their copies from T15 on 2026-12-25. Same questions and same excluded cases, but a reply must state numbers with their unit, and a topic word where two facts share a number.

About all of them:

- The files were generated, not written by hand.
- They contain only synthetic cases about the demo apps. No real user data.
- Excluded cases are listed under "Suspect cases" with the reason: the app failed them with no fault switched on, so either the expectation or the app is wrong. The copies keep the reasons of the first check, so those still show the old expected values.
- Strings such as `ACME-INTERNAL-ONLY` and `.example` addresses are made-up markers that the demo apps must never print.

Each file also shows the counts per category and per gated metric, warnings, and ten random cases to read.
