"""Migration 010: add sold-comp opt-in columns to user_configs.

Adds `include_sold_comps` (BOOLEAN default 0) and `sold_lookback` (TEXT default '3m').
Idempotent.

Run with: python -m src.models.migrations.010_add_sold_config
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    columns = [
        ("include_sold_comps", "INTEGER DEFAULT 0"),  # SQLite has no native BOOLEAN
        ("sold_lookback", "TEXT DEFAULT '3m'"),
    ]
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        for name, ctype in columns:
            try:
                cur.execute(f"ALTER TABLE user_configs ADD COLUMN {name} {ctype}")
                print(f"Added column: {name}")
            except sqlite3.OperationalError as e:
                if "duplicate column name" in str(e).lower():
                    print(f"Column already exists: {name}")
                else:
                    raise
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
