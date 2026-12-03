"""Migration 012: add raw_json TEXT column to listings.

Policy: never drop fetched data. The normalizer keeps the strongly-typed
columns it knows about, but every external-API response is also preserved
verbatim as a JSON-encoded string so we can extract additional fields later
without re-scraping.

Run with: python -m src.models.migrations.012_add_raw_json
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        try:
            cur.execute("ALTER TABLE listings ADD COLUMN raw_json TEXT")
            print("Added column: raw_json")
        except sqlite3.OperationalError as e:
            if "duplicate column name" in str(e).lower():
                print("Column already exists: raw_json")
            else:
                raise
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
