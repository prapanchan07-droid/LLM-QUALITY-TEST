"""Storage used by the runner and the API, behind an interface so tests can
use an in-memory fake."""

import functools
import logging
import uuid
from typing import Any, Protocol

from psycopg import OperationalError
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from app.db import connection


logger = logging.getLogger(__name__)


class DuplicateError(Exception):
    pass


def _retry_dropped(method):
    """Run again once if the connection failed. Only for methods that are safe
    to repeat even when the first try reached the database: reads, updates to a
    fixed value, inserts guarded by `on conflict do nothing`, and the score
    replacement, which is one delete-and-insert transaction."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except PoolTimeout:  # no connection at all: the caller decides
            raise
        except OperationalError as exc:
            first = args[0] if args else None
            run_id = first.get("run_id") if isinstance(first, dict) else None
            if method.__name__ in ("set_run_status", "set_evaluation", "replace_scores"):
                run_id = first
            logger.warning("%s after %s, retrying once (run %s)",
                           method.__name__, type(exc).__name__, run_id or "-")
            return method(self, *args, **kwargs)

    return wrapper


class Repository(Protocol):
    def create_app(self, name: str, endpoint_url: str, auth_env_var: str, profile: dict) -> str: ...
    def get_app(self, app_id: str) -> dict | None: ...
    def find_app(self, name: str) -> dict | None: ...
    def list_apps(self, limit: int) -> list[dict]: ...
    def create_version(self, app_id: str, label: str, notes: str | None) -> str: ...
    def list_versions(self, app_id: str) -> list[dict]: ...
    def get_version(self, version_id: str) -> dict | None: ...
    def find_version(self, app_id: str, label: str) -> dict | None: ...
    def create_suite(self, app_id: str, name: str, pack: str, cases: list[dict]) -> str: ...
    def get_suite(self, suite_id: str) -> dict | None: ...
    def find_suite(self, app_id: str, name: str) -> dict | None: ...
    def list_suites(self, app_id: str) -> list[dict]: ...
    def page_cases(self, suite_id: str, excluded: bool | None, limit: int,
                   offset: int) -> tuple[int, list[dict]]: ...
    def list_cases(self, suite_id: str) -> list[dict]: ...
    def create_run(self, fields: dict) -> str: ...
    def set_run_status(self, run_id: str, status: str) -> None: ...
    def get_run(self, run_id: str) -> dict | None: ...
    def set_evaluation(self, run_id: str, status: str, error: str | None = None) -> None: ...
    def add_result(self, fields: dict) -> str: ...
    def list_results(self, run_id: str) -> list[dict]: ...
    def list_runs(self, suite_id: str | None = None, limit: int | None = None) -> list[dict]: ...
    def count_results(self, run_ids: list[str]) -> dict[str, dict]: ...
    def load_runs(self, run_ids: list[str]) -> dict: ...
    def add_cases(self, suite_id: str, cases: list[dict]) -> None: ...
    def set_suite_generation(self, suite_id: str, status: str, error: str | None = None,
                             metadata: dict | None = None) -> None: ...
    def set_case_expected(self, case_id: str, expected: dict) -> None: ...
    def replace_scores(self, run_id: str, rows: list[dict]) -> None: ...
    def list_scores(self, run_id: str) -> list[dict]: ...
    def create_comparison(self, report: dict, rows: list[dict]) -> dict: ...
    def get_comparison(self, comparison_id: str) -> dict | None: ...
    def list_comparisons(self, limit: int) -> list[dict]: ...
    def create_gate(self, comparison_set: dict, verdict: str, reasons: list) -> dict: ...
    def get_gate(self, gate_id: str) -> dict | None: ...
    def list_gates(self, limit: int) -> list[dict]: ...


def _plain(row: dict | None) -> dict | None:
    """UUIDs as strings, so both implementations return the same types."""
    if row is None:
        return None
    return {
        k: str(v) if k == "id" or k.endswith("_id") else v for k, v in row.items()
    }


class PostgresRepository:
    @_retry_dropped
    def _all(self, sql: str, params: tuple = ()) -> list[dict]:
        with connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                return [_plain(r) for r in cur.execute(sql, params).fetchall()]

    def _one(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    def _insert(self, table: str, fields: dict, conn: Any = None) -> str:
        # Table and column names come from this module only, never from input.
        columns = ", ".join(fields)
        marks = ", ".join(["%s"] * len(fields))
        sql = f"insert into {table} ({columns}) values ({marks}) returning id"
        values = tuple(Jsonb(v) if isinstance(v, dict) else v for v in fields.values())
        try:
            if conn is not None:
                return str(conn.execute(sql, values).fetchone()[0])
            with connection() as own:
                return str(own.execute(sql, values).fetchone()[0])
        except UniqueViolation:
            raise DuplicateError(table) from None

    def create_app(self, name, endpoint_url, auth_env_var, profile):
        return self._insert("apps", {
            "name": name, "endpoint_url": endpoint_url,
            "auth_env_var": auth_env_var, "profile": profile,
        })

    def get_app(self, app_id):
        return self._one("select * from apps where id = %s", (app_id,))

    def find_app(self, name):
        return self._one(
            "select * from apps where name = %s order by created_at limit 1", (name,)
        )

    def list_apps(self, limit):
        """Newest first. Named columns: nothing about the app's key."""
        return self._all(
            "select id, name, created_at from apps order by created_at desc, id desc limit %s",
            (limit,),
        )

    def list_versions(self, app_id):
        return self._all(
            "select id, label, notes, created_at from app_versions where app_id = %s "
            "order by created_at desc, id desc",
            (app_id,),
        )

    def create_version(self, app_id, label, notes):
        return self._insert(
            "app_versions", {"app_id": app_id, "label": label, "notes": notes}
        )

    def get_version(self, version_id):
        return self._one("select * from app_versions where id = %s", (version_id,))

    def find_version(self, app_id, label):
        return self._one(
            "select * from app_versions where app_id = %s and label = %s", (app_id, label)
        )

    def create_suite(self, app_id, name, pack, cases):
        """The suite and its cases are written in one transaction."""
        with connection() as conn, conn.transaction():
            suite_id = self._insert(
                "test_suites", {"app_id": app_id, "name": name, "pack": pack}, conn
            )
            for case in cases:
                self._insert("test_cases", {"suite_id": suite_id, **case}, conn)
        return suite_id

    def get_suite(self, suite_id):
        return self._one("select * from test_suites where id = %s", (suite_id,))

    def find_suite(self, app_id, name):
        return self._one(
            "select * from test_suites where app_id = %s and name = %s "
            "order by created_at limit 1",
            (app_id, name),
        )

    def list_suites(self, app_id):
        """Newest first, with the number of cases that run and that are held back."""
        return self._all(
            "select s.id, s.name, s.created_at, s.generation_status, "
            "count(c.id) filter (where not c.excluded) as included, "
            "count(c.id) filter (where c.excluded) as excluded "
            "from test_suites s left join test_cases c on c.suite_id = s.id "
            "where s.app_id = %s group by s.id order by s.created_at desc, s.id desc",
            (app_id,),
        )

    @_retry_dropped
    def page_cases(self, suite_id, excluded, limit, offset):
        """(how many match, the page). `excluded` None means both kinds."""
        where, params = "suite_id = %s", (suite_id,)
        if excluded is not None:
            where, params = where + " and excluded = %s", (suite_id, excluded)
        with connection() as conn, conn.pipeline():  # one round trip
            total = conn.cursor()
            page = conn.cursor(row_factory=dict_row)
            total.execute(f"select count(*) from test_cases where {where}", params)
            page.execute(
                "select id, category, group_key, input, expected, excluded, suspect_reason "
                f"from test_cases where {where} order by created_at, id limit %s offset %s",
                (*params, limit, offset),
            )
            return total.fetchone()[0], [_plain(row) for row in page.fetchall()]

    def list_cases(self, suite_id):
        return self._all(
            "select * from test_cases where suite_id = %s order by created_at, id",
            (suite_id,),
        )

    def create_run(self, fields):
        # The id is chosen here so that a repeated insert cannot make a second run.
        run_id = str(uuid.uuid4())
        self._create_run({**fields, "id": run_id})
        return run_id

    @_retry_dropped
    def _create_run(self, fields):
        columns = ", ".join(fields)
        marks = ", ".join(["%s"] * len(fields))
        with connection() as conn:
            conn.execute(
                f"insert into runs ({columns}) values ({marks}) on conflict (id) do nothing",
                tuple(Jsonb(v) if isinstance(v, dict) else v for v in fields.values()),
            )

    @_retry_dropped
    def set_run_status(self, run_id, status):
        with connection() as conn:
            conn.execute(
                "update runs set status = %s, "
                "started_at = case when %s = 'running' then now() else started_at end, "
                "finished_at = case when %s in ('completed', 'failed') then now() "
                "else finished_at end where id = %s",
                (status, status, status, run_id),
            )

    def get_run(self, run_id):
        return self._one("select * from runs where id = %s", (run_id,))

    @_retry_dropped
    def set_evaluation(self, run_id, status, error=None):
        with connection() as conn:
            conn.execute(
                "update runs set evaluation_status = %s, evaluation_error = %s where id = %s",
                (status, error, run_id),
            )

    @_retry_dropped
    def add_result(self, fields):
        """One row per run, case and repeat: storing it again changes nothing."""
        columns = ", ".join(fields)
        marks = ", ".join(["%s"] * len(fields))
        key = ("run_id", "test_case_id", "repeat_index")
        with connection() as conn:
            row = conn.execute(
                f"insert into results ({columns}) values ({marks}) "
                f"on conflict ({', '.join(key)}) do nothing returning id",
                tuple(Jsonb(v) if isinstance(v, dict) else v for v in fields.values()),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "select id from results where run_id = %s and test_case_id = %s "
                    "and repeat_index = %s",
                    tuple(fields[k] for k in key),
                ).fetchone()
        return str(row[0])

    def list_results(self, run_id):
        return self._all(
            "select * from results where run_id = %s "
            "order by test_case_id, repeat_index",
            (run_id,),
        )

    def list_runs(self, suite_id=None, limit=None):
        """Newest first. `limit null` in Postgres means no limit."""
        where, params = ("where suite_id = %s", (suite_id,)) if suite_id else ("", ())
        return self._all(
            f"select * from runs {where} order by created_at desc, id desc limit %s",
            (*params, limit),
        )

    def count_results(self, run_ids):
        """{"results", "errors"} per run id, in one query."""
        counts = {run_id: {"results": 0, "errors": 0} for run_id in run_ids}
        for row in self._all(
            "select run_id, count(*) as results, "
            "count(*) filter (where error <> '') as errors "
            "from results where run_id = any(%s::uuid[]) group by run_id",
            (list(run_ids),),
        ):
            counts[row["run_id"]] = {"results": row["results"], "errors": row["errors"]}
        return counts

    @_retry_dropped
    def load_runs(self, run_ids):
        """Everything needed to summarise or compare runs, on one connection:
        {"runs": {id: run}, "cases": {suite_id: [case]}, "results": {id: [result]}}.
        Each result carries its "scores". Replies are left out: they are the
        bulk of the data and neither needs them."""
        ids = [str(i) for i in run_ids]
        # Pipeline mode sends the three queries together: one round trip, not three.
        with connection() as conn, conn.pipeline():
            cursors = [conn.cursor(row_factory=dict_row) for _ in range(3)]
            cursors[0].execute("select * from runs where id = any(%s::uuid[])", (ids,))
            cursors[1].execute(
                "select id, suite_id, category, expected, group_key from test_cases where suite_id in "
                "(select suite_id from runs where id = any(%s::uuid[]))", (ids,))
            cursors[2].execute(
                "select r.id, r.run_id, r.test_case_id, r.repeat_index, r.latency_ms, r.error, "
                "coalesce(jsonb_agg(jsonb_build_array(s.metric, s.passed, s.judge, "
                "s.rule_version)) "
                "filter (where s.id is not null), '[]') as scores "
                "from results r left join scores s on s.result_id = r.id "
                "where r.run_id = any(%s::uuid[]) group by r.id "
                "order by r.test_case_id, r.repeat_index", (ids,))
            runs, cases, results = (cursor.fetchall() for cursor in cursors)
        loaded = {"runs": {}, "cases": {}, "results": {i: [] for i in ids}}
        for run in map(_plain, runs):
            loaded["runs"][run["id"]] = run
        for case in map(_plain, cases):
            loaded["cases"].setdefault(case["suite_id"], []).append(case)
        for result in map(_plain, results):
            result["scores"] = [
                dict(zip(("metric", "passed", "judge", "rule_version"), score))
                for score in result["scores"]
            ]
            loaded["results"][result["run_id"]].append(result)
        return loaded

    def add_cases(self, suite_id, cases):
        """One statement, so a suite gets all its cases or none."""
        if not cases:
            return
        with connection() as conn:
            conn.execute(
                "insert into test_cases "
                "(suite_id, category, input, expected, tags, excluded, suspect_reason, group_key) "
                "select %s, x.category, x.input, x.expected, "
                "array(select jsonb_array_elements_text(x.tags)), x.excluded, x.suspect_reason, "
                "x.group_key "
                "from jsonb_to_recordset(%s) as x(category text, input jsonb, expected jsonb, "
                "tags jsonb, excluded boolean, suspect_reason text, group_key text)",
                (suite_id, Jsonb(cases)),
            )

    @_retry_dropped
    def set_suite_generation(self, suite_id, status, error=None, metadata=None):
        with connection() as conn:
            conn.execute(
                "update test_suites set generation_status = %s, generation_error = %s, "
                "metadata = coalesce(%s, metadata) where id = %s",
                (status, error, None if metadata is None else Jsonb(metadata), suite_id),
            )

    @_retry_dropped
    def set_case_expected(self, case_id, expected):
        with connection() as conn:
            conn.execute(
                "update test_cases set expected = %s where id = %s",
                (Jsonb(expected), case_id),
            )

    @_retry_dropped
    def replace_scores(self, run_id, rows):
        """One transaction. The run row is locked so two evaluations cannot mix."""
        with connection() as conn, conn.transaction():
            conn.execute("select 1 from runs where id = %s for update", (run_id,))
            conn.execute(
                "delete from scores where result_id in "
                "(select id from results where run_id = %s)",
                (run_id,),
            )
            # One statement: a row per round trip takes minutes on a remote database.
            columns = ("result_id", "metric", "value", "passed", "judge", "rationale",
                       "rule_version")
            marks = "(" + ", ".join(["%s"] * len(columns)) + ")"
            for start in range(0, len(rows), 1000):
                batch = rows[start:start + 1000]
                conn.execute(
                    f"insert into scores ({', '.join(columns)}) values "
                    + ", ".join([marks] * len(batch)),
                    [row[c] for row in batch for c in columns],
                )

    def list_scores(self, run_id):
        return self._all(
            "select s.* from scores s join results r on r.id = s.result_id "
            "where r.run_id = %s order by r.test_case_id, r.repeat_index, s.metric",
            (run_id,),
        )

    @staticmethod
    def _comparison(row: dict) -> dict:
        return {"id": row["id"], "created_at": row["created_at"].isoformat(), **row["report"]}

    def create_comparison(self, report, rows):
        return self._create_comparison(str(uuid.uuid4()), report, rows)

    @_retry_dropped
    def _create_comparison(self, report_id, report, rows):
        """The report and its per-metric rows are written by one statement, so
        they are stored together in one round trip. A repeat changes nothing."""
        sql = (
            "with stored as ("
            " insert into comparison_reports (id, run_a_id, run_b_id, verdict, report)"
            " values (%s, %s, %s, %s, %s) on conflict (id) do nothing"
            " returning id, created_at, report"
            "), per_metric as ("
            " insert into comparisons"
            " (run_a_id, run_b_id, metric, delta, ci_low, ci_high, significant, report_id)"
            " select x.*, stored.id from stored, jsonb_to_recordset(%s) as x("
            " run_a_id uuid, run_b_id uuid, metric text, delta float8,"
            " ci_low float8, ci_high float8, significant boolean)"
            ") select * from stored"
        )
        with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            stored = cur.execute(sql, (
                report_id, report["baseline_run_id"], report["candidate_run_id"],
                report["verdict"], Jsonb(report), Jsonb(rows),
            )).fetchone()
            if stored is None:  # an earlier try reached the database
                stored = cur.execute(
                    "select id, created_at, report from comparison_reports where id = %s",
                    (report_id,),
                ).fetchone()
        return self._comparison(_plain(stored))

    def get_comparison(self, comparison_id):
        row = self._one("select * from comparison_reports where id = %s", (comparison_id,))
        return self._comparison(row) if row else None

    def list_comparisons(self, limit):
        """Newest first."""
        rows = self._all(
            "select * from comparison_reports order by created_at desc, id desc limit %s",
            (limit,),
        )
        return [self._comparison(r) for r in rows]

    @staticmethod
    def _gate(row: dict) -> dict:
        return {
            "id": row["id"], "created_at": row["created_at"].isoformat(),
            "verdict": row["verdict"], "reasons": row["reasons"], **row["comparison_set"],
        }

    def create_gate(self, comparison_set, verdict, reasons):
        return self._create_gate(str(uuid.uuid4()), comparison_set, verdict, reasons)

    @_retry_dropped
    def _create_gate(self, gate_id, comparison_set, verdict, reasons):
        with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            stored = cur.execute(
                "insert into gate_verdicts (id, comparison_set, verdict, reasons) "
                "values (%s, %s, %s, %s) on conflict (id) do nothing returning *",
                (gate_id, Jsonb(comparison_set), verdict, Jsonb(reasons)),
            ).fetchone()
            if stored is None:
                stored = cur.execute(
                    "select * from gate_verdicts where id = %s", (gate_id,)
                ).fetchone()
        return self._gate(_plain(stored))

    def get_gate(self, gate_id):
        row = self._one("select * from gate_verdicts where id = %s", (gate_id,))
        return self._gate(row) if row else None

    def list_gates(self, limit):
        """Newest first."""
        rows = self._all(
            "select * from gate_verdicts order by created_at desc, id desc limit %s",
            (limit,),
        )
        return [self._gate(r) for r in rows]
