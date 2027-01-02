"""Storage used by the runner and the API, behind an interface so tests can
use an in-memory fake."""

import functools
import logging
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from psycopg import OperationalError
from psycopg.errors import (InsufficientPrivilege, InvalidSchemaName, UndefinedColumn, UndefinedTable,
                            UniqueViolation)
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from app.core.marks import is_final, is_held_out
from app.core.root_cause import ON_SOURCES
from app.db import connection


logger = logging.getLogger(__name__)


class DuplicateError(Exception):
    pass


class OverLimit(ValueError):
    """The owner has as many of something as they may have (app/core/user_limits.py)."""


class TooManyApps(OverLimit):
    pass


class TooManySuites(OverLimit):
    pass


class TooManyRuns(ValueError):
    """The owner has as many runs going as is allowed."""


class TooManyGenerations(ValueError):
    """The owner has as many suites being made as is allowed."""


@dataclass(frozen=True)
class Scope:
    """Whose things a list shows."""

    user_id: str
    unowned: bool  # also those without an owner: the operator's

    def where(self, column: str) -> tuple[str, tuple]:
        unowned = f" or {column} is null" if self.unowned else ""
        return f"({column} = %s{unowned})", (self.user_id,)


def _scoped(scope: Scope | None, column: str) -> tuple[str, tuple]:
    """A where clause, or nothing: without sign-in no query names an owner."""
    if scope is None:
        return "", ()
    condition, params = scope.where(column)
    return f"where {condition} ", params


class NotCounted(OperationalError):
    """The database failed and did not commit the count: nothing was counted, so
    it is safe to try again (T92)."""


@contextmanager
def _counting():
    """A connection for a transaction that counts messages, and the function to
    call when only the commit is left. A failure before that call raises
    NotCounted, because nothing was committed."""
    committing = []
    try:
        with connection() as conn:
            yield conn, lambda: committing.append(True)
    except PoolTimeout:
        raise
    except OperationalError as exc:
        if committing:
            raise
        raise NotCounted(type(exc).__name__) from exc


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
    def create_app(self, name: str, endpoint_url: str, auth_env_var: str, profile: dict,
                   daily_limit: int | None = None, owner_id: str | None = None,
                   max_apps: int | None = None) -> str: ...
    def account_active(self, user_id: str) -> bool | None: ...
    def owner_of(self, kind: str, target_id: str) -> dict | None: ...
    def set_app_key(self, app_id: str, nonce: bytes, ciphertext: bytes) -> None: ...
    def get_app_key(self, app_id: str) -> dict | None: ...
    def delete_app_key(self, app_id: str) -> None: ...
    def update_app(self, app_id: str, fields: dict) -> None: ...
    def get_app(self, app_id: str) -> dict | None: ...
    def find_app(self, name: str) -> dict | None: ...
    def list_apps(self, limit: int, scope: Scope | None = None,
                  include_archived: bool = False) -> list[dict]: ...
    def set_app_archived(self, app_id: str, archived: bool) -> dict | bool | None: ...
    def messages_today(self, app_id: str) -> int: ...
    def messages_today_of(self, owner_id: str) -> int: ...
    def add_messages(self, app_id: str, count: int) -> None: ...
    def claim_messages(self, app_id: str, wanted: int, default_limit: int | None,
                       seconds_between: float, owner_id: str | None = None,
                       owner_limit: int | None = None) -> dict | None: ...
    def create_version(self, app_id: str, label: str, notes: str | None) -> str: ...
    def list_versions(self, app_id: str) -> list[dict]: ...
    def get_version(self, version_id: str) -> dict | None: ...
    def find_version(self, app_id: str, label: str) -> dict | None: ...
    def create_suite(self, app_id: str, name: str, pack: str, cases: list[dict],
                     owner_id: str | None = None, max_generating: int | None = None,
                     max_suites: int | None = None) -> str: ...
    def get_suite(self, suite_id: str) -> dict | None: ...
    def find_suite(self, app_id: str, name: str) -> dict | None: ...
    def list_suites(self, app_id: str) -> list[dict]: ...
    def page_cases(self, suite_id: str, excluded: bool | None, limit: int,
                   offset: int) -> tuple[int, list[dict]]: ...
    def list_cases(self, suite_id: str, held_out: bool | None = False) -> list[dict]: ...
    def create_run(self, fields: dict, owner_id: str | None = None,
                   max_active: int | None = None) -> str: ...
    def set_run_status(self, run_id: str, status: str, error: str | None = None,
                       settings: dict | None = None) -> None: ...
    def restart_run(self, run_id: str, owner_id: str | None = None,
                    max_active: int | None = None) -> bool: ...
    def get_run(self, run_id: str) -> dict | None: ...
    def set_evaluation(self, run_id: str, status: str, error: str | None = None) -> None: ...
    def start_evaluation(self, run_id: str) -> bool: ...
    def add_result(self, fields: dict) -> str: ...
    def import_run(self, fields: dict, results: list[dict]) -> str: ...
    def stored_attempts(self, run_id: str) -> set[tuple[str, int]]: ...
    def list_results(self, run_id: str) -> list[dict]: ...
    def list_runs(self, suite_id: str | None = None, limit: int | None = None,
                  scope: Scope | None = None, final: bool = False) -> list[dict]: ...
    def count_results(self, run_ids: list[str]) -> dict[str, dict]: ...
    def load_runs(self, run_ids: list[str]) -> dict: ...
    def load_report(self, run_id: str) -> dict | None: ...
    def load_replies(self, result_ids: list[str]) -> dict[str, dict]: ...
    def add_cases(self, suite_id: str, cases: list[dict]) -> None: ...
    def set_suite_generation(self, suite_id: str, status: str, error: str | None = None,
                             metadata: dict | None = None) -> None: ...
    def set_case_expected(self, case_id: str, expected: dict) -> None: ...
    def set_question_wrong(self, suite_id: str, case_id: str, wrong: bool) -> dict | None: ...
    def replace_scores(self, run_id: str, rows: list[dict]) -> None: ...
    def list_scores(self, run_id: str) -> list[dict]: ...
    def list_corrections(self, run_id: str) -> list[dict] | None: ...
    def set_correction(self, fields: dict) -> bool: ...
    def delete_correction(self, result_id: str, metric: str) -> bool: ...
    def create_comparison(self, report: dict, rows: list[dict]) -> dict: ...
    def get_comparison(self, comparison_id: str) -> dict | None: ...
    def list_comparisons(self, limit: int, scope: Scope | None = None) -> list[dict]: ...
    def create_gate(self, comparison_set: dict, verdict: str, reasons: list,
                    owner_id: str | None = None) -> dict: ...
    def get_gate(self, gate_id: str) -> dict | None: ...
    def list_gates(self, limit: int, scope: Scope | None = None) -> list[dict]: ...
    def renew_job(self, kind: str, target_id: str) -> None: ...
    def list_jobs(self) -> list[dict]: ...
    def fail_job(self, kind: str, target_id: str, beat_at: datetime, reason: str) -> bool: ...
    def list_facts(self, app_id: str) -> list[dict]: ...
    def replace_facts(self, app_id: str, sources: list[tuple], facts: list[dict]) -> None: ...
    def update_fact(self, app_id: str, fact_id: str, fields: dict) -> None: ...
    def confirm_facts(self, app_id: str, fact_ids: list[str]) -> int: ...
    def delete_fact(self, app_id: str, fact_id: str) -> None: ...
    def get_draft(self, app_id: str) -> dict | None: ...
    def start_draft(self, app_id: str) -> bool: ...
    def finish_draft(self, app_id: str, error: str | None = None, about: dict | None = None,
                     report: dict | None = None) -> None: ...


# Names for ids, joined so that a list needs no query per row. Never select an
# app's address or key variable here.
_RUNS = (
    "select {}, a.name as app_name, v.label as version_label, s.name as suite_name "
    "from runs r join app_versions v on v.id = r.app_version_id "
    "join apps a on a.id = v.app_id join test_suites s on s.id = r.suite_id "
)
# A list leaves out the connection settings, which can hold a long prompt.
_LISTED = ", ".join(f"r.{column}" for column in (
    "id", "status", "error", "app_version_id", "suite_id", "model", "created_at"))
NAMES = ("app_name", "suite_name", "suite_id", "baseline_label", "candidate_label")
_NAMES = (
    "a.name as app_name, s.name as suite_name, s.id as suite_id, "
    "va.label as baseline_label, vb.label as candidate_label"
)


def _named(baseline: str, candidate: str) -> str:
    """The joins for _NAMES, from two run ids. Outer joins: a gate result stays
    when its runs are deleted, and then has no names."""
    return (
        f" left join runs ra on ra.id = {baseline} left join runs rb on rb.id = {candidate} "
        "left join test_suites s on s.id = ra.suite_id left join apps a on a.id = s.app_id "
        "left join app_versions va on va.id = ra.app_version_id "
        "left join app_versions vb on vb.id = rb.app_version_id "
    )


_REPLY_DAY = "(r.created_at at time zone 'utc')::date::text"
_UTC_DAY = "(now() at time zone 'utc')::date"
# A claim and its answer in one statement: whoever comes second waits for the row
# and then sees the first claim. `sent` never passes the limit, and a new day
# starts at 0. The limit is read each time, so lowering it stops running jobs.
def _claim_sql(most: str) -> str:
    return f"""
with a as (
    select id, {most} as most, {_UTC_DAY} as today,
           %(gap)s * interval '1 second' as gap
    from apps where id = %(app)s
)
insert into app_usage as u (app_id, day, granted, sent, next_at)
select a.id, a.today, g.n, g.n, clock_timestamp() + g.n * a.gap
from a, lateral (select least(%(wanted)s, a.most) as n) g
on conflict (app_id) do update set (day, granted, sent, next_at) = (
    select greatest(u.day, a.today), g.n, before.sent + g.n,
           greatest(u.next_at, clock_timestamp()) + g.n * a.gap
    from a,
         lateral (select case when u.day >= a.today then u.sent else 0 end as sent) before,
         lateral (select greatest(0, least(%(wanted)s, a.most - before.sent)) as n) g
)
returning granted, sent, (select most from a) as limit,
    greatest(0, extract(epoch from next_at - clock_timestamp()) - granted * %(gap)s)::float8 as wait_s
"""


_OWN_MOST = "coalesce(daily_limit, %(default)s::integer)"
_CLAIM = _claim_sql(_OWN_MOST)
# With one limit over all apps of an owner: what the others have had today is taken off.
_CLAIM_OF_OWNER = _claim_sql(
    f"greatest(0, least({_OWN_MOST}, %(owner_limit)s::integer - (select coalesce(sum(o.sent), 0) "
    "from app_usage o join apps b on b.id = o.app_id "
    f"where b.owner_id = apps.owner_id and b.id <> apps.id and o.day >= {_UTC_DAY})))")


def _wait_for_owner(conn, owner_id: str) -> None:
    """Until the transaction ends, no other one counts for this owner."""
    conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 36))", (owner_id,))


def _require_room(conn, owner_id: str, max_active: int, run_id: str) -> None:
    """Raises TooManyRuns. `run_id`: the run that is about to start does not count."""
    going = conn.execute(
        "select count(*) from runs r join app_versions v on v.id = r.app_version_id "
        "join apps a on a.id = v.app_id where a.owner_id = %s and r.id <> %s "
        "and r.status in ('pending', 'running')", (owner_id, run_id)).fetchone()[0]
    if going >= max_active:
        raise TooManyRuns(f"you have {going} runs going, and at most {max_active} may go at once. "
                          "Wait until one of them has finished")


def _require_app_room(conn, owner_id: str, max_apps: int) -> None:
    """Raises TooManyApps."""
    have = conn.execute("select count(*) from apps where owner_id = %s", (owner_id,)).fetchone()[0]
    if have >= max_apps:
        raise TooManyApps(f"you have {have} apps, and at most {max_apps} are allowed (archived apps count "
                          "too). Ask the operator of this platform for more")


def _require_suite_room(conn, owner_id: str, max_suites: int) -> None:
    """Raises TooManySuites."""
    have = conn.execute(
        "select count(*) from test_suites s join apps a on a.id = s.app_id where a.owner_id = %s",
        (owner_id,)).fetchone()[0]
    if have >= max_suites:
        raise TooManySuites(f"you have {have} test sets, and at most {max_suites} are allowed. Ask the "
                            "operator of this platform for more")


def _require_free_generator(conn, owner_id: str, max_generating: int) -> None:
    """Raises TooManyGenerations."""
    going = conn.execute(
        "select count(*) from test_suites s join apps a on a.id = s.app_id "
        "where a.owner_id = %s and s.generation_status = 'running'", (owner_id,)).fetchone()[0]
    if going >= max_generating:
        raise TooManyGenerations(
            f"you have {going} test suite{'s' if going > 1 else ''} being made, and at most "
            f"{max_generating} may be made at once. Wait until that has finished")


def _results(rationale: str, more: str = "") -> str:
    """The results of runs with their scores. `sources` is the text that the app had
    retrieved, only where a check failed that depends on it. Where the text is in a
    reply can be set (response.sources); as with the other settings, those that the
    run was sent with come first."""
    return f"""
with p as (
    select r.id as run_id, string_to_array(coalesce(
        r.connection_settings #>> '{{response,sources}}', a.profile #>> '{{http,response,sources}}'), '.') as path
    from runs r join app_versions v on v.id = r.app_version_id join apps a on a.id = v.app_id
    where r.id = any(%(runs)s::uuid[])
)
select r.id, r.run_id, r.test_case_id, r.repeat_index, r.latency_ms, r.error, {_REPLY_DAY} as day,
    coalesce(s.scores, '[]') as scores,
    x.value is not null and (p.path is not null or x.value not in ('[]', '{{}}', '""')) as has_sources,
    case when s.on_sources then x.value end as sources {more}
from results r join p on p.run_id = r.run_id
cross join lateral (select nullif(case when p.path is null then r.response #> '{{debug,retrieved_chunks}}'
                                       else r.response #> (array['raw'] || p.path) end, 'null') as value) x
cross join lateral (
    select jsonb_agg(jsonb_build_array(s.metric, s.passed, s.judge, s.rule_version, {rationale})) as scores,
           bool_or(s.metric = 'same_answer' or not s.passed and s.metric = any(%(on_sources)s)) as on_sources
    from scores s where s.result_id = r.id
) s
order by r.test_case_id, r.repeat_index
"""


# Those of a missing fact or forbidden text say which one, and so do those of a
# fact that nobody confirmed. The others are not needed to compare runs.
_FEW_RATIONALES = ("case when s.metric = 'same_answer' or not s.passed and s.metric in "
                   "('contains', 'not_contains', 'language', 'contacts', 'needs_review', "
                   "'right_tool', 'right_arguments', 'confirmation', "
                   "'unexpected_action', 'tool_honesty') then s.rationale end")

_FAILED_RATIONALES = "case when s.metric = 'same_answer' or not s.passed then s.rationale end"

_ONE_COMPARISON = (f"select c.*, {_NAMES} from comparison_reports c"
                   + _named("c.run_a_id", "c.run_b_id") + "where c.id = %s")


_NOT_HELD_OUT = "expected->>'held_out' is null"

_CASE_COLUMNS = ("id, category, group_key, input, expected, excluded, suspect_reason, suspect_reply, "
                 "suspect_part, question_wrong")

# Put before the update of a job's status, so both happen in one statement: every
# unfinished job has a row in `jobs`, from its first moment to its last.
_JOB_STARTS = (
    "with job as (insert into jobs (kind, target_id) values (%s, %s) "
    "on conflict (kind, target_id) do update set beat_at = now()) "
)
_JOB_ENDS = "with job as (delete from jobs where kind = %s and target_id = %s) "


def _job(status: str) -> str:
    return _JOB_STARTS if status in ("pending", "running") else _JOB_ENDS


# Where each kind of job keeps its status and the reason of a failure.
_JOB_COLUMNS = {
    "run": ("runs", "status", "error"),
    "evaluation": ("runs", "evaluation_status", "evaluation_error"),
    "generation": ("test_suites", "generation_status", "generation_error"),
    "profile": ("profile_drafts", "status", "error"),
}

# As a draft makes them (app/generator/draft.py). The database adds the rest.
FACT_COLUMNS = {
    "id": "uuid", "question": "text", "answer": "text", "required": "jsonb", "language": "text",
    "source_kind": "text", "source_name": "text", "sentence": "text", "confirmed": "boolean",
    "edited": "boolean", "same_twice": "boolean", "second_question": "text", "second_answer": "text",
    "conflicts_with": "jsonb",
}


def _plain(row: dict | None) -> dict | None:
    """UUIDs as strings, so both implementations return the same types."""
    if row is None:
        return None
    return {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in row.items()}


# The owner of a thing: that of its app. See app/api/access.py.
_APP_OF_VERSION = "join app_versions v on v.id = r.app_version_id join apps a on a.id = v.app_id "
_OWNER = {
    "app": "select owner_id from apps where id = %s",
    "app_version": "select a.owner_id from app_versions v join apps a on a.id = v.app_id where v.id = %s",
    "suite": "select a.owner_id from test_suites s join apps a on a.id = s.app_id where s.id = %s",
    "run": f"select a.owner_id from runs r {_APP_OF_VERSION}where r.id = %s",
    "comparison": ("select a.owner_id from comparison_reports c join runs r on r.id = c.run_a_id "
                   f"{_APP_OF_VERSION}where c.id = %s"),
    "gate": "select owner_id from gate_verdicts where id = %s",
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

    def create_app(self, name, endpoint_url, auth_env_var, profile, daily_limit=None, owner_id=None,
                   max_apps=None):
        """With `max_apps`: TooManyApps if the owner has that many."""
        fields = {
            "name": name, "endpoint_url": endpoint_url,
            "auth_env_var": auth_env_var, "profile": profile, "daily_limit": daily_limit,
            **({"owner_id": owner_id} if owner_id else {}),
        }
        if max_apps is None:
            return self._insert("apps", fields)
        with connection() as conn, conn.transaction():
            _wait_for_owner(conn, owner_id)  # so that two requests cannot both be the last
            _require_app_room(conn, owner_id, max_apps)
            return self._insert("apps", fields, conn)

    def account_active(self, user_id):
        """Whether Supabase still has this user and has not blocked them. None: this
        database has no accounts that can be read."""
        try:
            row = self._one(
                "select exists(select 1 from auth.users where id = %s and deleted_at is null "
                "and (banned_until is null or banned_until <= now())) as there", (user_id,))
        except (UndefinedTable, UndefinedColumn, InsufficientPrivilege, InvalidSchemaName):
            return None
        return row["there"]

    def owner_of(self, kind, target_id):
        """{"owner_id"}, or None if there is no such thing."""
        return self._one(_OWNER[kind], (target_id,))

    # Encrypted keys of apps: see app/adapters/keys.py.

    @_retry_dropped
    def set_app_key(self, app_id, nonce, ciphertext):
        with connection() as conn:
            conn.execute(
                "insert into app_keys (app_id, nonce, ciphertext) values (%s, %s, %s) on conflict (app_id) "
                "do update set nonce = excluded.nonce, ciphertext = excluded.ciphertext, updated_at = now()",
                (app_id, nonce, ciphertext))

    def get_app_key(self, app_id):
        """{"nonce", "ciphertext", "updated_at"} or None."""
        return self._one("select nonce, ciphertext, updated_at from app_keys where app_id = %s", (app_id,))

    @_retry_dropped
    def delete_app_key(self, app_id):
        with connection() as conn:
            conn.execute("delete from app_keys where app_id = %s", (app_id,))

    @_retry_dropped
    def update_app(self, app_id, fields):
        """`fields`: endpoint_url, auth_env_var, profile or daily_limit. The parts of
        the profile that are not given stay."""
        columns = ", ".join(
            "profile = coalesce(profile, '{}') || %s" if name == "profile" else f"{name} = %s"
            for name in fields)
        with connection() as conn:
            conn.execute(
                f"update apps set {columns} where id = %s",
                (*(Jsonb(v) if isinstance(v, dict) else v for v in fields.values()), app_id),
            )

    # Messages to the app under test: see app/core/allowance.py.

    def messages_today(self, app_id):
        row = self._one(
            f"select sent from app_usage where app_id = %s and day >= {_UTC_DAY}", (app_id,))
        return row["sent"] if row else 0

    def messages_today_of(self, owner_id):
        """To all apps of one owner together."""
        return int(self._one(
            "select coalesce(sum(u.sent), 0) as sent from app_usage u join apps a on a.id = u.app_id "
            f"where a.owner_id = %s and u.day >= {_UTC_DAY}", (owner_id,))["sent"])

    def add_messages(self, app_id, count):
        """Count what was sent to an app without a limit."""
        with _counting() as (conn, committing), conn.transaction():
            conn.execute(
                "insert into app_usage as u (app_id, day, granted, sent, next_at) "
                f"values (%s, {_UTC_DAY}, 0, %s, now()) on conflict (app_id) do update set "
                "day = greatest(u.day, excluded.day), sent = excluded.sent + "
                "case when u.day >= excluded.day then u.sent else 0 end",
                (app_id, count),
            )
            committing()

    # Never simply repeated: a lost answer may follow a count that was made (T92).
    def claim_messages(self, app_id, wanted, default_limit, seconds_between,
                       owner_id=None, owner_limit=None):
        """{"granted", "sent", "limit", "wait_s"}: how many of `wanted` may be sent,
        the first of them in `wait_s` seconds. None if there is no such app. With
        `owner_id`, all apps of that owner together take at most `owner_limit`."""
        values = {"app": app_id, "wanted": wanted, "default": default_limit, "gap": seconds_between}
        row = number = None
        try:
            with _counting() as (conn, committing), conn.cursor(row_factory=dict_row) as cur:
                with conn.transaction():
                    if owner_id is None:
                        row = cur.execute(_CLAIM, values).fetchone()
                    else:
                        _wait_for_owner(conn, owner_id)
                        row = cur.execute(_CLAIM_OF_OWNER, {**values, "owner_limit": owner_limit}).fetchone()
                    number = cur.execute("select pg_current_xact_id()::text as number").fetchone()["number"]
                    committing()
            return row
        except (PoolTimeout, NotCounted):
            raise
        except OperationalError as exc:  # only the answer to the commit is missing: did it happen?
            status = self._transaction_status(number)
            if status == "committed":
                return row
            if status == "aborted":
                raise NotCounted(type(exc).__name__) from exc
            raise

    def _transaction_status(self, number: str) -> str | None:
        """"committed", "aborted", or None if that cannot be found out now."""
        try:
            return self._one("select pg_xact_status(%s::xid8) as status", (number,))["status"]
        except OperationalError:
            return None

    def get_app(self, app_id):
        return self._one("select * from apps where id = %s", (app_id,))

    def find_app(self, name):
        return self._one(
            "select * from apps where name = %s order by created_at limit 1", (name,)
        )

    def list_apps(self, limit, scope=None, include_archived=False):
        """Newest first. Named columns: nothing about the app's key.
        Hides archived apps by default (and returns id, name, created_at only);
        includes archived_at when include_archived=true. Falls back if migration 017 is not applied."""
        where, params = _scoped(scope, "owner_id")
        if include_archived:
            cols = "id, name, created_at, archived_at"
        else:
            cols = "id, name, created_at"
            clause = "archived_at is null"
            where = f"{where[:-1]} and {clause} " if where else f"where {clause} "
        try:
            return self._all(
                f"select {cols} from apps {where}"
                "order by created_at desc, id desc limit %s",
                (*params, limit),
            )
        except UndefinedColumn:
            fallback_where, fallback_params = _scoped(scope, "owner_id")
            rows = self._all(
                f"select id, name, created_at from apps {fallback_where}"
                "order by created_at desc, id desc limit %s",
                (*fallback_params, limit),
            )
            if include_archived:
                return [{**row, "archived_at": None} for row in rows]
            return rows

    # The archived_at column is from migration 017: without it only these two say so.

    @_retry_dropped
    def set_app_archived(self, app_id, archived):
        """Archive or restore an app. Returns the updated row, None if the app is
        missing, or False if migration 017 has not been applied."""
        sql = (
            "update apps set archived_at = coalesce(archived_at, now()) "
            "where id = %s returning id, archived_at"
            if archived
            else "update apps set archived_at = null where id = %s returning id, archived_at"
        )
        try:
            return self._one(sql, (app_id,))  # a named row: the route answers with it
        except UndefinedColumn:
            return False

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

    def create_suite(self, app_id, name, pack, cases, owner_id=None, max_generating=None, max_suites=None):
        """The suite and its cases are written in one transaction.
        With `owner_id` the suite starts as being made: TooManyGenerations if
        `max_generating` suites of the owner are being made already."""
        with connection() as conn, conn.transaction():
            if owner_id is not None:
                _wait_for_owner(conn, owner_id)
                if max_suites is not None:
                    _require_suite_room(conn, owner_id, max_suites)
                if max_generating is not None:
                    _require_free_generator(conn, owner_id, max_generating)
            suite_id = self._insert(
                "test_suites", {"app_id": app_id, "name": name, "pack": pack}, conn
            )
            for case in cases:
                self._insert("test_cases", {"suite_id": suite_id, **case}, conn)
            if max_generating is not None:  # in the same transaction, so the next one counts it
                conn.execute(
                    f"{_JOB_STARTS}update test_suites set generation_status = 'running' where id = %s",
                    ("generation", suite_id, suite_id),
                )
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
        """Newest first, with the number of cases that run, that are held back
        and that are held out for the final check."""
        return self._all(
            "select s.id, s.name, s.created_at, s.generation_status, "
            "count(c.id) filter (where not c.excluded) as included, "
            "count(c.id) filter (where c.excluded and c.expected->>'held_out' is null) "
            "as excluded, count(c.id) filter (where c.expected->>'held_out' is not null) as held_out "
            "from test_suites s left join test_cases c on c.suite_id = s.id "
            "where s.app_id = %s group by s.id order by s.created_at desc, s.id desc",
            (app_id,),
        )

    @_retry_dropped
    def page_cases(self, suite_id, excluded, limit, offset):
        """(how many match, the page). `excluded` None means both kinds."""
        where, params = f"suite_id = %s and {_NOT_HELD_OUT}", (suite_id,)
        if excluded is not None:
            where, params = where + " and excluded = %s", (suite_id, excluded)
        with connection() as conn, conn.pipeline():  # one round trip
            total = conn.cursor()
            page = conn.cursor(row_factory=dict_row)
            total.execute(f"select count(*) from test_cases where {where}", params)
            page.execute(
                f"select {_CASE_COLUMNS} "
                f"from test_cases where {where} order by created_at, id limit %s offset %s",
                (*params, limit, offset),
            )
            return total.fetchone()[0], [_plain(row) for row in page.fetchall()]

    def list_cases(self, suite_id, held_out=False):
        """Without the questions held out for the final check. `held_out` True:
        only those. None: all."""
        rows = self._all(
            "select * from test_cases where suite_id = %s order by created_at, id",
            (suite_id,),
        )
        return [c for c in rows if held_out is None or is_held_out(c) == held_out]

    def create_run(self, fields, owner_id=None, max_active=None):
        """With `owner_id`: TooManyRuns if `max_active` runs of the owner are going."""
        # The id is chosen here so that a repeated insert cannot make a second run.
        run_id = str(uuid.uuid4())
        self._create_run({**fields, "id": run_id}, owner_id, max_active)
        return run_id

    @_retry_dropped
    def _create_run(self, fields, owner_id, max_active):
        columns = ", ".join(fields)
        marks = ", ".join(["%s"] * len(fields))
        insert = (f"{_JOB_STARTS}insert into runs ({columns}) values ({marks}) "
                  "on conflict (id) do nothing")
        values = ("run", fields["id"],
                  *(Jsonb(v) if isinstance(v, dict) else v for v in fields.values()))
        with connection() as conn:
            if owner_id is None:
                conn.execute(insert, values)
                return
            with conn.transaction():
                _wait_for_owner(conn, owner_id)
                _require_room(conn, owner_id, max_active, fields["id"])
                conn.execute(insert, values)

    @_retry_dropped
    def set_run_status(self, run_id, status, error=None, settings=None):
        """`settings` are those the run is sent with. They and the start are
        stored once: continuing the run does not change them."""
        with connection() as conn:
            conn.execute(
                f"{_job(status)}update runs set status = %s, error = %s, "
                "started_at = case when %s = 'running' then coalesce(started_at, now()) "
                "else started_at end, "
                "finished_at = case when %s in ('completed', 'failed') then now() "
                "else finished_at end, "
                "connection_settings = coalesce(connection_settings, %s) where id = %s",
                ("run", run_id, status, error, status, status,
                 None if settings is None else Jsonb(settings), run_id),
            )

    def restart_run(self, run_id, owner_id=None, max_active=None):
        """Make a finished run pending again. False if it is not finished, is being
        evaluated or was restarted by somebody else. Not repeated when the
        connection drops: the second try could not tell its own restart from that
        of another. Then app/core/jobs.py marks the run as failed again.
        With `owner_id`: TooManyRuns if `max_active` runs of the owner are going."""
        restart = (
            "with again as (update runs set status = 'pending', error = null, "
            "finished_at = null, evaluation_status = null, evaluation_error = null "
            "where id = %s and status in ('completed', 'failed') "
            "and evaluation_status is distinct from 'running' returning id) "
            "insert into jobs (kind, target_id) select 'run', id from again "
            "on conflict (kind, target_id) do update set beat_at = now()")
        with connection() as conn:
            if owner_id is None:
                return conn.execute(restart, (run_id,)).rowcount == 1
            with conn.transaction():
                _wait_for_owner(conn, owner_id)
                _require_room(conn, owner_id, max_active, run_id)
                return conn.execute(restart, (run_id,)).rowcount == 1

    def get_run(self, run_id):
        return self._one(f"{_RUNS.format('r.*')}where r.id = %s", (run_id,))

    @_retry_dropped
    def set_evaluation(self, run_id, status, error=None):
        with connection() as conn:
            conn.execute(
                f"{_job(status)}update runs set evaluation_status = %s, evaluation_error = %s "
                "where id = %s",
                ("evaluation", run_id, status, error, run_id),
            )

    def start_evaluation(self, run_id):
        """Mark a finished run as being evaluated. False if it is being evaluated
        or is running again. Not repeated when the connection drops, as with
        restart_run."""
        with connection() as conn:
            return conn.execute(
                "with started as (update runs set evaluation_status = 'running', evaluation_error = null "
                "where id = %s and status in ('completed', 'failed') "
                "and evaluation_status is distinct from 'running' returning id) "
                "insert into jobs (kind, target_id) select 'evaluation', id from started "
                "on conflict (kind, target_id) do update set beat_at = now()", (run_id,)).rowcount == 1

    def import_run(self, fields, results):
        """A finished run and its results, in one transaction (app/core/imports.py).
        No job: nothing has to run."""
        run_id = str(uuid.uuid4())
        run = {**fields, "id": run_id}
        columns = ("run_id", "test_case_id", "repeat_index", "response", "latency_ms", "error")
        marks = "(" + ", ".join(["%s"] * len(columns)) + ")"
        with connection() as conn, conn.transaction():
            conn.execute(
                f"insert into runs ({', '.join(run)}, started_at, finished_at) "
                f"values ({', '.join(['%s'] * len(run))}, now(), now())",
                [Jsonb(v) if isinstance(v, dict) else v for v in run.values()])
            # One statement for many rows: a round trip per row is slow on a remote database.
            for start in range(0, len(results), 500):
                batch = [{**r, "run_id": run_id} for r in results[start:start + 500]]
                conn.execute(
                    f"insert into results ({', '.join(columns)}) values " + ", ".join([marks] * len(batch)),
                    [Jsonb(v) if isinstance(v, dict) else v for row in batch for v in (row[c] for c in columns)])
        return run_id

    @_retry_dropped
    def add_result(self, fields):
        """One row per run, case and repeat. Storing it again changes nothing,
        except over an attempt that failed: a continued run asks that again (C1).
        The scores of the replaced attempt go with it: they are not of this reply."""
        columns = ", ".join(fields)
        marks = ", ".join(["%s"] * len(fields))
        key = ("run_id", "test_case_id", "repeat_index")
        with connection() as conn:
            row = conn.execute(
                f"with stored as (insert into results ({columns}) values ({marks}) "
                f"on conflict ({', '.join(key)}) do update set "
                "response = excluded.response, latency_ms = excluded.latency_ms, "
                "error = excluded.error, tries = excluded.tries, created_at = now() "
                "where results.error is not null returning id), "
                "gone as (delete from scores where result_id in (select id from stored)) "
                "select id from stored",
                tuple(Jsonb(v) if isinstance(v, dict) else v for v in fields.values()),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "select id from results where run_id = %s and test_case_id = %s "
                    "and repeat_index = %s",
                    tuple(fields[k] for k in key),
                ).fetchone()
        return str(row[0])

    def stored_attempts(self, run_id):
        """{(case id, repeat index)} of the replies that a run already has."""
        return {(row["test_case_id"], row["repeat_index"]) for row in self._all(
            "select test_case_id, repeat_index from results where run_id = %s", (run_id,))}

    def list_results(self, run_id):
        return self._all(
            "select * from results where run_id = %s "
            "order by test_case_id, repeat_index",
            (run_id,),
        )

    def list_runs(self, suite_id=None, limit=None, scope=None, final=False):
        """Newest first. `limit null` in Postgres means no limit. `final`: the
        runs of final checks, which no other list shows."""
        conditions, params = [f"r.config->'final_check' is {'not ' if final else ''}null"], ()
        if suite_id:
            conditions, params = [*conditions, "r.suite_id = %s"], (suite_id,)
        if scope:
            condition, more = scope.where("a.owner_id")
            conditions, params = [*conditions, condition], (*params, *more)
        where = f"where {' and '.join(conditions)}"
        return self._all(
            f"{_RUNS.format(_LISTED)}{where} order by r.created_at desc, r.id desc limit %s",
            (*params, limit),
        )

    def count_results(self, run_ids):
        """{"results", "errors", "days"} per run id, in one query. "days" are the
        UTC days on which the replies were stored."""
        counts = {run_id: {"results": 0, "errors": 0, "days": []} for run_id in run_ids}
        for row in self._all(
            "select r.run_id, count(*) as results, "
            "count(*) filter (where r.error <> '') as errors, "
            f"array_agg(distinct {_REPLY_DAY} order by {_REPLY_DAY}) as days "
            "from results r where r.run_id = any(%s::uuid[]) group by r.run_id",
            (list(run_ids),),
        ):
            counts[row.pop("run_id")] = row
        return counts

    @_retry_dropped
    def load_runs(self, run_ids):
        """Everything needed to summarise or compare runs, on one connection:
        {"runs": {id: run}, "cases": {suite_id: [case]}, "results": {id: [result]}}.
        Each result carries its "scores" and the retrieved text as far as it is
        needed. Replies are left out: they are the bulk of the data."""
        ids = [str(i) for i in run_ids]
        # Pipeline mode sends the three queries together: one round trip, not three.
        with connection() as conn, conn.pipeline():
            cursors = [conn.cursor(row_factory=dict_row) for _ in range(3)]
            cursors[0].execute("select * from runs where id = any(%s::uuid[])", (ids,))
            cursors[1].execute(
                "select id, suite_id, category, expected, group_key from test_cases where suite_id in "
                "(select suite_id from runs where id = any(%s::uuid[]))", (ids,))
            cursors[2].execute(_results(_FEW_RATIONALES), {"runs": ids, "on_sources": list(ON_SOURCES)})
            runs, cases, results = (cursor.fetchall() for cursor in cursors)
        loaded = {"runs": {}, "cases": {}, "results": {i: [] for i in ids}}
        for run in map(_plain, runs):
            loaded["runs"][run["id"]] = run
        final = {run["suite_id"] for run in loaded["runs"].values() if is_final(run)}
        for case in map(_plain, cases):
            if is_held_out(case) == (case["suite_id"] in final):
                loaded["cases"].setdefault(case["suite_id"], []).append(case)
        for result in map(self._result, results):
            loaded["results"][result["run_id"]].append(result)
        return loaded

    @staticmethod
    def _result(row: dict) -> dict:
        return {**_plain(row), "scores": [
            dict(zip(("metric", "passed", "judge", "rule_version", "rationale"), score))
            for score in row["scores"]]}

    @_retry_dropped
    def load_report(self, run_id):
        """Everything about one run, replies and held-back cases included:
        {"run", "profile", "cases", "results"}. Of the app only its profile."""
        with connection() as conn, conn.pipeline():
            cursors = [conn.cursor(row_factory=dict_row) for _ in range(5)]
            cursors[0].execute(f"{_RUNS.format('r.*')}where r.id = %s", (run_id,))
            cursors[1].execute(
                "select a.profile from apps a join app_versions v on v.app_id = a.id "
                "join runs r on r.app_version_id = v.id where r.id = %s", (run_id,))
            cursors[2].execute(
                f"select {_CASE_COLUMNS} from test_cases "
                f"where suite_id = (select suite_id from runs where id = %s) and {_NOT_HELD_OUT} "
                "order by created_at, id", (run_id,))
            cursors[3].execute(_results(_FAILED_RATIONALES, ", r.response->>'text' as reply"),
                               {"runs": [run_id], "on_sources": list(ON_SOURCES)})
            cursors[4].execute(
                "select d.about from profile_drafts d join app_versions v on v.app_id = d.id "
                "join runs r on r.app_version_id = v.id where r.id = %s", (run_id,))
            run, app, cases, results, draft = (cursor.fetchall() for cursor in cursors)
        if not run:
            return None
        return {"run": _plain(run[0]), "profile": app[0]["profile"] or {},
                "drafted": draft[0]["about"] if draft else None,
                "cases": list(map(_plain, cases)), "results": list(map(self._result, results))}

    def load_replies(self, result_ids):
        """{result id: {"question", "reply"}} for a few results."""
        rows = self._all(
            "select r.id, c.input->>'message' as question, r.response->>'text' as reply "
            "from results r join test_cases c on c.id = r.test_case_id "
            "where r.id = any(%s::uuid[])", (list(result_ids),))
        return {row.pop("id"): row for row in rows}

    def add_cases(self, suite_id, cases):
        """One statement, so a suite gets all its cases or none."""
        if not cases:
            return
        with connection() as conn:
            conn.execute(
                "insert into test_cases "
                "(suite_id, category, input, expected, tags, excluded, suspect_reason, group_key, "
                "suspect_reply, suspect_part, question_wrong) "
                "select %s, x.category, x.input, x.expected, "
                "array(select jsonb_array_elements_text(x.tags)), x.excluded, x.suspect_reason, "
                "x.group_key, x.suspect_reply, x.suspect_part, coalesce(x.question_wrong, false) "
                "from jsonb_to_recordset(%s) as x(category text, input jsonb, expected jsonb, "
                "tags jsonb, excluded boolean, suspect_reason text, group_key text, "
                "suspect_reply text, suspect_part text, question_wrong boolean)",
                (suite_id, Jsonb(cases)),
            )

    @_retry_dropped
    def set_suite_generation(self, suite_id, status, error=None, metadata=None):
        with connection() as conn:
            conn.execute(
                f"{_job(status)}update test_suites set generation_status = %s, "
                "generation_error = %s, metadata = coalesce(%s, metadata) where id = %s",
                ("generation", suite_id, status, error,
                 None if metadata is None else Jsonb(metadata), suite_id),
            )

    @_retry_dropped
    def set_case_expected(self, case_id, expected):
        with connection() as conn:
            conn.execute(
                "update test_cases set expected = %s where id = %s",
                (Jsonb(expected), case_id),
            )

    @_retry_dropped
    def set_question_wrong(self, suite_id, case_id, wrong):
        """Only for a case that was held back. The case, or None if there is no such one."""
        with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            return _plain(cur.execute(
                "update test_cases set question_wrong = %s where id = %s and suite_id = %s and excluded "
                f"and {_NOT_HELD_OUT} "
                f"returning {_CASE_COLUMNS}", (wrong, case_id, suite_id)).fetchone())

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

    # The table is that of migration 016: without it only these three say so.

    def list_corrections(self, run_id):
        """None: corrections are not available."""
        try:
            return self._all(
                "select c.* from judge_corrections c join results r on r.id = c.result_id "
                "where r.run_id = %s order by c.created_at, c.result_id, c.metric", (run_id,))
        except UndefinedTable:
            return None

    @_retry_dropped
    def set_correction(self, fields):
        """One per result and metric: marking again replaces it. False: not available."""
        columns = ("result_id", "metric", "reason", "judge", "judge_passed", "judge_rationale")
        changed = ", ".join(f"{c} = excluded.{c}" for c in columns[2:])
        try:
            with connection() as conn:
                conn.execute(
                    f"insert into judge_corrections ({', '.join(columns)}) values ({', '.join(['%s'] * len(columns))}) "
                    f"on conflict (result_id, metric) do update set {changed}, created_at = now()",
                    tuple(fields[c] for c in columns))
        except UndefinedTable:
            return False
        return True

    @_retry_dropped
    def delete_correction(self, result_id, metric):
        """False: there was none."""
        try:
            with connection() as conn:
                return conn.execute("delete from judge_corrections where result_id = %s and metric = %s",
                                    (result_id, metric)).rowcount > 0
        except UndefinedTable:
            return False

    @staticmethod
    def _comparison(row: dict) -> dict:
        return {"id": row["id"], "created_at": row["created_at"].isoformat(),
                **{name: row[name] for name in NAMES}, **row["report"]}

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
            " returning id, created_at, report, run_a_id, run_b_id"
            "), per_metric as ("
            " insert into comparisons"
            " (run_a_id, run_b_id, metric, delta, ci_low, ci_high, significant, report_id)"
            " select x.*, stored.id from stored, jsonb_to_recordset(%s) as x("
            " run_a_id uuid, run_b_id uuid, metric text, delta float8,"
            " ci_low float8, ci_high float8, significant boolean)"
            f") select c.*, {_NAMES} from stored c" + _named("c.run_a_id", "c.run_b_id")
        )
        with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            stored = cur.execute(sql, (
                report_id, report["baseline_run_id"], report["candidate_run_id"],
                report["verdict"], Jsonb(report), Jsonb(rows),
            )).fetchone()
            if stored is None:  # an earlier try reached the database
                stored = cur.execute(_ONE_COMPARISON, (report_id,)).fetchone()
        return self._comparison(_plain(stored))

    def get_comparison(self, comparison_id):
        row = self._one(_ONE_COMPARISON, (comparison_id,))
        return self._comparison(row) if row else None

    def list_comparisons(self, limit, scope=None):
        """Newest first, without the reports: those are most of the data."""
        where, params = _scoped(scope, "a.owner_id")
        rows = self._all(
            "select c.id, c.created_at, c.run_a_id as baseline_run_id, "
            f"c.run_b_id as candidate_run_id, c.verdict, {_NAMES} from comparison_reports c"
            + _named("c.run_a_id", "c.run_b_id")
            + f"{where}order by c.created_at desc, c.id desc limit %s",
            (*params, limit),
        )
        return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]

    @staticmethod
    def _gate(row: dict) -> dict:
        return {
            "id": row["id"], "created_at": row["created_at"].isoformat(),
            "verdict": row["verdict"], "reasons": row["reasons"], **row["comparison_set"],
        }

    def create_gate(self, comparison_set, verdict, reasons, owner_id=None):
        return self._create_gate(str(uuid.uuid4()), comparison_set, verdict, reasons, owner_id)

    @_retry_dropped
    def _create_gate(self, gate_id, comparison_set, verdict, reasons, owner_id):
        row = {"id": gate_id, "comparison_set": Jsonb(comparison_set), "verdict": verdict,
               "reasons": Jsonb(reasons), **({"owner_id": owner_id} if owner_id else {})}
        with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            stored = cur.execute(
                f"insert into gate_verdicts ({', '.join(row)}) values ({', '.join(['%s'] * len(row))}) "
                "on conflict (id) do nothing returning *", tuple(row.values()),
            ).fetchone()
            if stored is None:
                stored = cur.execute(
                    "select * from gate_verdicts where id = %s", (gate_id,)
                ).fetchone()
        return self._gate(_plain(stored))

    def get_gate(self, gate_id):
        row = self._one("select * from gate_verdicts where id = %s", (gate_id,))
        return self._gate(row) if row else None

    def list_gates(self, limit, scope=None):
        """Newest first, without reasons, policy and warnings."""
        where, params = _scoped(scope, "g.owner_id")
        ids = {name: f"(g.comparison_set->>'{name}')::uuid"
               for name in ("comparison_id", "baseline_run_id", "candidate_run_id")}
        rows = self._all(
            "select g.id, g.created_at, g.verdict, "
            + ", ".join(f"{value} as {name}" for name, value in ids.items())
            + f", {_NAMES} from gate_verdicts g"
            + _named(ids["baseline_run_id"], ids["candidate_run_id"])
            + f"{where}order by g.created_at desc, g.id desc limit %s",
            (*params, limit),
        )
        return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]

    # Facts and drafts of a profile: see app/generator/profile.py.

    def list_facts(self, app_id):
        return self._all("select * from app_facts where app_id = %s order by nr", (app_id,))

    @_retry_dropped
    def replace_facts(self, app_id, sources, facts):
        """Add facts. Those from the same `sources`, (kind, name), go, unless the
        owner confirmed or changed them. One transaction, and a repeat ends the same."""
        columns = ", ".join(FACT_COLUMNS)
        with connection() as conn, conn.transaction():
            for kind, name in sources:
                conn.execute(
                    "delete from app_facts where app_id = %s and source_kind = %s "
                    "and source_name is not distinct from %s and not confirmed and not edited",
                    (app_id, kind, name))
            if facts:
                conn.execute(
                    f"insert into app_facts (app_id, {columns}) select %s, {columns} "
                    "from jsonb_to_recordset(%s) as x("
                    + ", ".join(f"{name} {kind}" for name, kind in FACT_COLUMNS.items())
                    + ") on conflict (id) do nothing",
                    (app_id, Jsonb([{name: fact[name] for name in FACT_COLUMNS} for fact in facts])))

    @_retry_dropped
    def update_fact(self, app_id, fact_id, fields):
        """The owner's change also settles what contradicted the fact."""
        columns = ", ".join(f"{name} = %s" for name in fields)
        with connection() as conn:
            conn.execute(
                f"with changed as (update app_facts set {columns} where app_id = %s and id = %s) "
                "update app_facts set conflicts_with = conflicts_with - %s::text "
                "where %s and app_id = %s and id <> %s and conflicts_with ? %s::text",
                (*(Jsonb(v) if isinstance(v, list) else v for v in fields.values()), app_id, fact_id,
                 fact_id, "conflicts_with" in fields, app_id, fact_id, fact_id))

    @_retry_dropped
    def confirm_facts(self, app_id, fact_ids):
        with connection() as conn:
            return conn.execute(
                "update app_facts set confirmed = true where app_id = %s and id = any(%s::uuid[])",
                (app_id, list(fact_ids))).rowcount

    @_retry_dropped
    def delete_fact(self, app_id, fact_id):
        with connection() as conn:
            conn.execute("delete from app_facts where app_id = %s and id = %s", (app_id, fact_id))

    def get_draft(self, app_id):
        return self._one("select * from profile_drafts where id = %s", (app_id,))

    def start_draft(self, app_id):
        """False if one is running. Not repeated when the connection drops: the
        second try would find its own start. Then app/core/jobs.py ends the draft."""
        with connection() as conn:
            return conn.execute(
                "with started as (insert into profile_drafts as d (id, status) values (%s, 'running') "
                "on conflict (id) do update set status = 'running', error = null, report = null, "
                "started_at = now() where d.status <> 'running' returning id) "
                "insert into jobs (kind, target_id) select 'profile', id from started "
                "on conflict (kind, target_id) do update set beat_at = now()",
                (app_id,),
            ).rowcount == 1

    @_retry_dropped
    def finish_draft(self, app_id, error=None, about=None, report=None):
        """Failed if there is an `error`. Suggestions stay until there are new ones."""
        with connection() as conn:
            conn.execute(
                f"{_JOB_ENDS}update profile_drafts set status = %s, error = %s, "
                "about = coalesce(%s, about), report = %s where id = %s",
                ("profile", app_id, "failed" if error else "done", error,
                 None if about is None else Jsonb(about), None if report is None else Jsonb(report), app_id))

    # Jobs: see app/core/jobs.py. The rows are made and removed with the status.

    @_retry_dropped
    def renew_job(self, kind, target_id):
        with connection() as conn:
            conn.execute("update jobs set beat_at = now() where kind = %s and target_id = %s",
                         (kind, target_id))

    def list_jobs(self):
        return self._all("select kind, target_id, beat_at from jobs")

    @_retry_dropped
    def fail_job(self, kind, target_id, beat_at, reason):
        """End a job whose server is gone, unless it was renewed since `beat_at`
        or has finished. It is marked as failed, but a run with every reply saved
        as completed (T91). True if it was marked."""
        table, status, error = _JOB_COLUMNS[kind]
        values = f"{status} = 'failed', {error} = %s"
        if kind == "run":
            saved = ("t.expected_results > 0 and t.expected_results <= "
                     "(select count(*) from results r where r.run_id = t.id)")
            values = (f"{status} = case when {saved} then 'completed' else 'failed' end, "
                      f"{error} = case when {saved} then null else %s end, finished_at = gone.beat_at")
        with connection() as conn:
            return conn.execute(
                "with gone as (delete from jobs where kind = %s and target_id = %s "
                "and beat_at = %s returning target_id, beat_at) "
                f"update {table} t set {values} from gone "
                f"where t.id = gone.target_id and t.{status} in ('pending', 'running')",
                (kind, target_id, beat_at, reason),
            ).rowcount == 1
