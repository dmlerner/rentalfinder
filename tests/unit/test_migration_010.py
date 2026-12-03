"""Tests for migration 010 (sold-comp opt-in columns on user_configs)."""

import importlib
import sqlite3


MODULE = "src.models.migrations.010_add_sold_config"


def _fresh_user_configs_db(tmp_path) -> str:
    path = str(tmp_path / "listings.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE user_configs ("
        "  id INTEGER PRIMARY KEY, user_id TEXT, name TEXT"
        ")"
    )
    conn.commit()
    conn.close()
    return path


def _columns(db_path: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        return {row[1] for row in conn.execute("PRAGMA table_info(user_configs)").fetchall()}
    finally:
        conn.close()


def test_migration_adds_sold_comp_columns(tmp_path):
    db = _fresh_user_configs_db(tmp_path)
    mod = importlib.import_module(MODULE)
    mod.migrate(db)
    cols = _columns(db)
    assert {"include_sold_comps", "sold_lookback"} <= cols


def test_migration_is_idempotent(tmp_path):
    db = _fresh_user_configs_db(tmp_path)
    mod = importlib.import_module(MODULE)
    mod.migrate(db)
    mod.migrate(db)
