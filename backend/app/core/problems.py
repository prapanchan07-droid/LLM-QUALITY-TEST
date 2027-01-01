"""The failed attempts of a run, grouped and in plain words (T90)."""

from app.adapters.error_text import error_detail, rate_limited
from app.core.dead import plain_reason


def _raw(result: dict) -> dict | None:
    return (result.get("response") or {}).get("raw")


def with_detail(results: list[dict]) -> list[dict]:
    """Each failed result with what the app itself said about it."""
    return [{**r, "error_detail": error_detail(r["error"], _raw(r))} if r["error"] else r for r in results]


def problems(results: list[dict], again: set[tuple[str, int]]) -> list[dict]:
    """One entry for each error and reason, the most frequent first. `again`: the
    failed attempts that continuing the run would ask again."""
    found: dict[tuple[str, str], dict] = {}
    for result in results:
        error = result["error"]
        if not error:
            continue
        reason = plain_reason(error, _raw(result))
        entry = found.setdefault((error, reason), {
            "error": error, "reason": reason, "detail": None, "count": 0, "asked_again": 0,
            "rate_limited": rate_limited(error, _raw(result))})
        entry["count"] += 1
        entry["asked_again"] += (str(result["test_case_id"]), result["repeat_index"]) in again
        entry["detail"] = entry["detail"] or error_detail(error, _raw(result))
    return sorted(found.values(), key=lambda e: (-e["count"], e["error"]))
