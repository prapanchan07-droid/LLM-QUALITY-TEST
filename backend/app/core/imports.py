"""Score recorded answers without calling the chatbot (T49).

A file becomes a finished run: of a new suite made from its questions, or of a
suite the app has already, so that two recordings can be compared. Nothing is
ever sent to the app, and such a run cannot be continued.
"""

from app.adapters.http_chat import scrub
from app.adapters.keys import app_key
from app.core.marks import IMPORTED, NO_NEW_SUITE, is_archived
from app.core.repository import DuplicateError, Repository
from app.core.runner import dataset_version, runnable
from app.core.user_limits import suite_cap
from app.generator.seed import DEFAULT_FORBIDDEN, GeneratorError
from app.judge.rules import detect_language
from app.packs.records import EXPECTED, Record

PACK_NAME = "imported"
_NAMED = 3  # questions named in a message


def _case(record: Record) -> dict:
    language = record.language or detect_language(record.question) or "en"
    expected = {
        "language": language, "non_empty": True,
        "must_not_contain": list(dict.fromkeys([*record.must_not_contain, *DEFAULT_FORBIDDEN])),
    }
    if record.must_contain:
        expected["must_contain"] = record.must_contain
    if record.behaviour:
        expected["behaviour"] = record.behaviour
    return {"category": record.category or "recorded",
            "input": {"message": record.question, "language": language}, "expected": expected}


def _said(record: Record) -> dict:
    return record.model_dump(include=set(EXPECTED), exclude_defaults=True)


def _differs(record: Record, case: dict) -> bool:
    """Whether the record expects something that the suite's case does not."""
    expected = case.get("expected") or {}
    return bool(record.must_contain and record.must_contain != expected.get("must_contain")
                or record.behaviour and record.behaviour != expected.get("behaviour")
                or set(record.must_not_contain) - set(expected.get("must_not_contain") or []))


def new_cases(records: list[Record]) -> list[dict]:
    """One case per question. The records of a question repeat it, and may say
    what is expected only the first time."""
    first: dict[str, Record] = {}
    for number, record in enumerate(records, 1):
        known = first.setdefault(record.question, record)
        if _said(record) and _said(record) != _said(known):
            raise GeneratorError(f"record {number} expects something else than an earlier record "
                                 "with the same question")
    return [_case(record) for record in first.values()]


def _named(texts: list[str]) -> str:
    shown = "; ".join(f"“{t[:60]}”" for t in texts[:_NAMED])
    return shown + (f" and {len(texts) - _NAMED} more" if len(texts) > _NAMED else "")


def _results(records: list[Record], cases: list[dict]) -> tuple[list[dict], int]:
    """The results of the records, and how often the most repeated question is in them."""
    by_question: dict[str, list[dict]] = {}
    for case in cases:
        by_question.setdefault(str(case["input"].get("message") or "").strip(), []).append(case)
    seen: dict[str, int] = {}
    results, unknown = [], []
    for record in records:
        matches = by_question.get(record.question)
        if not matches:
            unknown.append(record.question)
            continue
        if len(matches) > 1:
            raise GeneratorError("the suite asks this question in more than one case, so the file "
                                 f"cannot say which one it answers: {_named([record.question])}")
        index = seen[record.question] = seen.get(record.question, -1) + 1
        debug = {"retrieved_chunks": record.retrieved} if record.retrieved else {}
        results.append({"test_case_id": str(matches[0]["id"]), "repeat_index": index,
                        "response": {"text": record.reply, "raw": {}, "debug": debug},
                        "latency_ms": record.latency_ms, "error": None})
    if unknown:
        raise GeneratorError(f"the suite does not ask: {_named(unknown)}")
    return results, max(seen.values()) + 1


def import_records(
    repo: Repository,
    app: dict,
    records: list[Record],
    filename: str,
    version_label: str,
    suite_name: str | None = None,
    suite_id: str | None = None,
) -> dict:
    """Store a finished run. Give `suite_name` for a new suite, or `suite_id` of
    one of the app. Raises GeneratorError with what is wrong with the file."""
    if is_archived(app):
        raise GeneratorError(NO_NEW_SUITE)
    if bool(suite_name) == bool(suite_id):
        raise GeneratorError("give suite_name for a new suite, or suite_id of one, not both")
    try:
        key = app_key(repo, app)
    except Exception:  # an app that is only recorded needs no key
        key = None
    records = [Record.model_validate(scrub(r.model_dump(), key or "")) for r in records]
    warnings = []
    if suite_id:
        suite = repo.get_suite(suite_id)
        if suite is None or str(suite["app_id"]) != str(app["id"]):
            raise GeneratorError("the app has no such suite")
        cases = runnable(repo.list_cases(suite_id))
        if not cases:
            raise GeneratorError("the suite has no cases")
        _results(records, [{**c, "id": i} for i, c in enumerate(cases)])  # fails before anything is stored
        asked = {str(c["input"].get("message") or "").strip(): c for c in cases}
        if any(_differs(r, asked[r.question]) for r in records):
            warnings.append("what the file says is expected was not used: the suite says it")
    else:
        made = new_cases(records)
        if not any(c["expected"].keys() & {"must_contain", "behaviour"} for c in made):
            warnings.append("the file does not say what a right answer holds, so only basic "
                            "checks can run")
        suite_id = repo.create_suite(str(app["id"]), suite_name, PACK_NAME, made, **suite_cap(app))
        cases = runnable(repo.list_cases(suite_id))

    results, repeats = _results(records, cases)
    expected = len(cases) * repeats
    if len(results) < expected:
        warnings.append(f"replies missing: {expected - len(results)} of {expected}, as every question of "
                        f"the suite needs {repeats}. The run counts as incomplete, which blocks a release")
    version = repo.find_version(str(app["id"]), version_label)
    try:
        version_id = str(version["id"]) if version else repo.create_version(str(app["id"]), version_label, None)
    except DuplicateError:
        version_id = str(repo.find_version(str(app["id"]), version_label)["id"])
    run_id = repo.import_run({
        "app_version_id": version_id, "suite_id": suite_id, "status": "completed",
        "dataset_version": dataset_version(cases), "expected_results": expected,
        "config": {"repeats": repeats, IMPORTED: filename[:200]},
    }, results)
    return {"run_id": run_id, "suite_id": suite_id, "version_id": version_id,
            "results": len(results), "warnings": warnings}
