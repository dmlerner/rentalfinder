"""Migration 004: Add commute_times JSON column to listings table.

Run with: python -m src.models.migrations.004_add_commute_times_json
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db") -> None:
    """Add commute_times column for flexible per-user commute storage.

    Stores JSON dict like: {"utc": {"minutes": 15, "miles": 8.5}, "work": {"minutes": 25}}
    """
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute("ALTER TABLE listings ADD COLUMN commute_times TEXT")
        print("Added column: commute_times")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e).lower():
            print("Column already exists: commute_times")
        else:
            raise

    conn.commit()
    conn.close()
    print("Migration 004 complete!")


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
