"""Migration 014: add sfh_only column to user_configs.

Mirrors the new UserConfig.sfh_only field — when True, only SINGLE_FAMILY
listings pass eligibility (drops CONDO/TOWNHOUSE/LOT/MANUFACTURED/
APARTMENT/MULTI_FAMILY). Stored alongside include_sold_comps.

Run with: python -m src.models.migrations.014_add_sfh_only
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        cols = {row[1] for row in cur.execute("PRAGMA table_info(user_configs)").fetchall()}
        if "sfh_only" in cols:
            print("Column already present: sfh_only")
            return
        cur.execute(
            "ALTER TABLE user_configs ADD COLUMN sfh_only BOOLEAN NOT NULL DEFAULT 0"
        )
        conn.commit()
        print("Added column: sfh_only")
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
