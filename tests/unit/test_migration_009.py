"""Tests for migration 009 (sold-listing columns)."""

import importlib
import sqlite3


MODULE = "src.models.migrations.009_add_sold_fields"


def _fresh_listings_db(tmp_path) -> str:
    """Create a minimal listings.db that resembles a pre-009 schema."""
    path = str(tmp_path / "listings.db")
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE listings ("
        "  id INTEGER PRIMARY KEY, "
        "  listing_mode TEXT DEFAULT 'rent'"
        ")"
    )
    conn.commit()
    conn.close()
    return path


def _columns(db_path: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        return {row[1] for row in conn.execute("PRAGMA table_info(listings)").fetchall()}
    finally:
        conn.close()


def _indexes(db_path: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        return {row[1] for row in conn.execute("PRAGMA index_list(listings)").fetchall()}
    finally:
        conn.close()


def test_migration_adds_all_sold_columns(tmp_path):
    db = _fresh_listings_db(tmp_path)
    mod = importlib.import_module(MODULE)
    mod.migrate(db)
    cols = _columns(db)
    assert {"sold_date", "sold_price", "days_on_market", "original_list_price"} <= cols


def test_migration_creates_sold_date_index(tmp_path):
    db = _fresh_listings_db(tmp_path)
    mod = importlib.import_module(MODULE)
    mod.migrate(db)
    assert "idx_listings_sold_date" in _indexes(db)


def test_migration_is_idempotent(tmp_path):
    db = _fresh_listings_db(tmp_path)
    mod = importlib.import_module(MODULE)
    mod.migrate(db)
    mod.migrate(db)  # second run must not raise
    cols = _columns(db)
    assert "sold_date" in cols
