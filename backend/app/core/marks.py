"""How a held-out question and a run of a final check are marked (T40).

Both marks live in existing jsonb columns, so no migration is needed. Whatever
reads or shows cases and runs leaves the marked ones out: see the repository and
app/core/final_check.py.
"""

HELD_OUT = "held_out"  # in test_cases.expected
FINAL_CHECK = "final_check"  # in runs.config: {"baseline": run id or None, "policy": {}}
IMPORTED = "imported"  # in runs.config: the name of the file the replies came from (T49)


NO_NEW_SUITE = "this app is archived and takes no new test sets; restore it first"
NO_CONTINUE = "this app is archived, so its runs cannot be continued; restore it first"


def is_archived(app: dict) -> bool:
    return app.get("archived_at") is not None


def is_held_out(case: dict) -> bool:
    return bool((case.get("expected") or {}).get(HELD_OUT))


def final_check_of(run: dict) -> dict | None:
    return (run.get("config") or {}).get(FINAL_CHECK)


def is_final(run: dict) -> bool:
    return final_check_of(run) is not None
