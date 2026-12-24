"""Storage used by the runner and the API, behind an interface so tests can
use an in-memory fake."""

from typing import Any, Protocol

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.db import connection


class DuplicateError(Exception):
    pass


class Repository(Protocol):
    def create_app(self, name: str, endpoint_url: str, auth_env_var: str, profile: dict) -> str: ...
    def get_app(self, app_id: str) -> dict | None: ...
    def find_app(self, name: str) -> dict | None: ...
    def create_version(self, app_id: str, label: str, notes: str | None) -> str: ...
    def get_version(self, version_id: str) -> dict | None: ...
    def find_version(self, app_id: str, label: str) -> dict | None: ...
    def create_suite(self, app_id: str, name: str, pack: str, cases: list[dict]) -> str: ...
    def get_suite(self, suite_id: str) -> dict | None: ...
    def find_suite(self, app_id: str, name: str) -> dict | None: ...
    def list_cases(self, suite_id: str) -> list[dict]: ...
    def create_run(self, fields: dict) -> str: ...
    def set_run_status(self, run_id: str, status: str) -> None: ...
    def get_run(self, run_id: str) -> dict | None: ...
    def set_evaluation(self, run_id: str, status: str, error: str | None = None) -> None: ...
    def add_result(self, fields: dict) -> str: ...
    def list_results(self, run_id: str) -> list[dict]: ...
    def list_runs(self, suite_id: str | None = None, limit: int | None = None) -> list[dict]: ...
    def count_results(self, run_ids: list[str]) -> dict[str, dict]: ...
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

    def list_cases(self, suite_id):
        return self._all(
            "select * from test_cases where suite_id = %s order by created_at, id",
            (suite_id,),
        )

    def create_run(self, fields):
        return self._insert("runs", fields)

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

    def set_evaluation(self, run_id, status, error=None):
        with connection() as conn:
            conn.execute(
                "update runs set evaluation_status = %s, evaluation_error = %s where id = %s",
                (status, error, run_id),
            )

    def add_result(self, fields):
        return self._insert("results", fields)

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

    def set_case_expected(self, case_id, expected):
        with connection() as conn:
            conn.execute(
                "update test_cases set expected = %s where id = %s",
                (Jsonb(expected), case_id),
            )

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
            columns = ("result_id", "metric", "value", "passed", "judge", "rationale")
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
        """The report and its per-metric rows are written in one transaction."""
        with connection() as conn, conn.transaction():
            report_id = self._insert("comparison_reports", {
                "run_a_id": report["baseline_run_id"],
                "run_b_id": report["candidate_run_id"],
                "verdict": report["verdict"],
                "report": report,
            }, conn)
            for row in rows:
                self._insert("comparisons", {**row, "report_id": report_id}, conn)
        return self.get_comparison(report_id)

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
        with connection() as conn:
            gate_id = conn.execute(
                "insert into gate_verdicts (comparison_set, verdict, reasons) "
                "values (%s, %s, %s) returning id",
                (Jsonb(comparison_set), verdict, Jsonb(reasons)),
            ).fetchone()[0]
        return self.get_gate(str(gate_id))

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
