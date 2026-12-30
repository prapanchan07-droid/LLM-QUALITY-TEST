import importlib.util
import re
from contextlib import nullcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SQL = (ROOT / "backend" / "migrations" / "001_init.sql").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location(
    "apply_migration", ROOT / "scripts" / "apply_migration.py"
)
apply_migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_migration)

TABLES = {
    "apps", "app_versions", "test_suites", "test_cases", "runs",
    "results", "scores", "comparisons", "gate_verdicts",
}


def test_002_adds_reproducibility_columns():
    sql = (ROOT / "backend" / "migrations" / "002_run_reproducibility.sql").read_text(
        encoding="utf-8"
    )
    runs = sql.split("alter table runs")[1].split(";")[0]
    added = dict(re.findall(r"add column (\w+)\s+([\w ]+?)\s*(?:,|$)", runs))
    assert added == {
        "model": "text",
        "prompt_version": "text",
        "dataset_version": "text",
        "seed": "bigint",
        "temperature": "double precision",
        "config": "jsonb",
    }
    assert re.search(
        r"alter table results\s+add column repeat_index integer not null default 0;", sql
    )


def test_003_adds_comparison_reports_with_rls():
    sql = (ROOT / "backend" / "migrations" / "003_comparison_reports.sql").read_text(
        encoding="utf-8"
    )
    assert "create table comparison_reports (" in sql
    assert "add column report_id uuid references comparison_reports" in sql
    assert "alter table comparison_reports enable row level security;" in sql


class FakeConn:
    def __init__(self, done=()):
        self.done = [(name,) for name in done]
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        return self.done if sql.startswith("select filename") else []

    def transaction(self):
        return nullcontext()


def test_schema_has_all_tables_with_rls():
    assert set(re.findall(r"create table (\w+)", SQL)) == TABLES
    assert set(re.findall(r"alter table (\w+)\s+enable row level", SQL)) == TABLES


def test_apps_stores_variable_name_not_key():
    apps = SQL.split("create table apps (")[1].split(");")[0]
    assert "auth_env_var" in apps
    assert not re.search(r"^\s*(test_key|auth_key|api_key|token)\b", apps, re.M)


def test_applies_in_order_and_skips_applied(tmp_path):
    for name in ("002_b.sql", "001_a.sql", "003_c.sql"):
        (tmp_path / name).write_text(f"-- {name}")

    conn = FakeConn(done=["001_a.sql"])

    assert apply_migration.apply_migrations(conn, tmp_path) == ["002_b.sql", "003_c.sql"]


def test_004_adds_evaluation_status_and_expected_results():
    sql = (Path(__file__).resolve().parents[1] / "migrations" / "004_run_reliability.sql").read_text(encoding="utf-8")
    for column in ("evaluation_status", "evaluation_error", "expected_results"):
        assert f"add column if not exists {column}" in sql


def test_suite_generation_columns_are_added_idempotently():
    sql = (ROOT / "backend" / "migrations" / "006_suite_generation.sql").read_text(encoding="utf-8").lower()
    assert sql.count("add column if not exists") == 5
    assert "excluded boolean not null default false" in sql
    assert "drop " not in sql


def test_case_groups_are_added_and_backfilled_for_generated_suites_only():
    sql = (ROOT / "backend" / "migrations" / "007_case_groups.sql").read_text(encoding="utf-8").lower()
    assert "add column if not exists group_key text" in sql
    assert sql.count("s.pack = 'generated' and c.group_key is null") == 2
    assert "alter table" in sql and "delete " not in sql


def test_011_adds_one_column_and_changes_no_run():
    sql = (ROOT / "backend" / "migrations" / "011_run_settings.sql").read_text(encoding="utf-8").lower()
    assert "alter table runs add column if not exists connection_settings jsonb;" in sql
    assert not re.search(r"\b(drop|delete from|update|insert)\b", sql)


def test_010_adds_the_daily_limit_and_changes_no_app():
    sql = (ROOT / "backend" / "migrations" / "010_real_apps.sql").read_text(encoding="utf-8").lower()
    assert "add column if not exists daily_limit integer check (daily_limit >= 0)" in sql
    assert "create table if not exists app_usage" in sql
    assert "alter table app_usage enable row level security" in sql
    assert not re.search(r"\b(drop|delete from|update|insert)\b", sql)


def test_012_adds_facts_and_drafts_and_changes_no_app():
    sql = (ROOT / "backend" / "migrations" / "012_app_profiles.sql").read_text(encoding="utf-8").lower()
    for table in ("app_facts", "profile_drafts"):
        assert f"create table if not exists {table}" in sql and f"alter table {table} enable row level security" in sql
    # The older kinds of jobs stay allowed.
    assert "check (kind in ('run', 'evaluation', 'generation', 'profile'))" in sql
    assert not re.search(r"\b(drop table|delete from|update|insert)\b", sql)


def test_016_adds_judge_corrections_and_changes_nothing_else():
    sql = (ROOT / "backend" / "migrations" / "016_judge_corrections.sql").read_text(encoding="utf-8").lower()
    assert "create table if not exists judge_corrections" in sql
    assert "alter table judge_corrections enable row level security" in sql
    code = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    assert not re.search(r"\b(drop|delete from|update|insert)\b", code)


def test_017_adds_archived_at_and_deletes_nothing():
    sql = (ROOT / "backend" / "migrations" / "017_archive_apps.sql").read_text(encoding="utf-8").lower()
    assert "alter table apps add column if not exists archived_at timestamptz" in sql
    assert "create index if not exists apps_archived_at on apps (archived_at)" in sql
    code = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    assert not re.search(r"\b(drop|delete from|update|insert)\b", code)

