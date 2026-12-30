"""A mistyped database address must not put its password in a log or on screen (T86).

libpq quotes what it cannot read, and the pool logs libpq's message. All
addresses here are made up.
"""

import importlib.util
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app import db

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "apply_migration.py"
spec = importlib.util.spec_from_file_location("apply_migration", SCRIPT)
apply_migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply_migration)

# Characters that had to be percent-encoded.
BAD = ["Zq7@Xw9", "Zq7%Xw9", "Zq7 Xw9", "Zq7/Xw9", "Zq7\nXw9"]
GOOD = ["Zq7Xw9", "Zq7%40Xw9", "Zq7:Xw9", "Zq7#Xw9", "Zq7?Xw9", "Zq7[Xw9]"]


def address(password):
    return f"postgresql://someone.ref:{password}@localhost:1/db?sslmode=require"


def settings(password):
    return SimpleNamespace(database_url=SecretStr(address(password)))


def shown(text):
    return [part for part in ("Zq7", "Xw9", "someone") if part in text]


@pytest.mark.parametrize("password", BAD)
def test_a_mistyped_address_is_not_opened_and_not_quoted(monkeypatch, caplog, password):
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setattr(db, "get_settings", lambda: settings(password))
    caplog.set_level(logging.DEBUG)

    assert db.open_pool() is None
    assert "percent" in caplog.text and not shown(caplog.text)


@pytest.mark.parametrize("password", GOOD)
def test_an_address_that_can_be_read_is_taken(password):
    assert db.url_problem(address(password)) is None


@pytest.mark.parametrize("password", BAD)
def test_the_migration_script_says_why_without_quoting_it(monkeypatch, capsys, password):
    monkeypatch.setattr(apply_migration, "get_settings", lambda: settings(password))
    monkeypatch.setattr(apply_migration.psycopg, "connect", lambda *a, **k: pytest.fail("connected"))

    assert apply_migration.main() == 1
    said = "".join(capsys.readouterr())
    assert "percent" in said and not shown(said)
