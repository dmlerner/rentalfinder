"""Migration 009: add sold-listing columns.

Adds sold_date, sold_price, days_on_market, original_list_price to the
listings table, plus an index on sold_date for recency queries. Idempotent.

Run with: python -m src.models.migrations.009_add_sold_fields
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    columns = [
        ("sold_date", "TEXT"),
        ("sold_price", "REAL"),
        ("days_on_market", "INTEGER"),
        ("original_list_price", "REAL"),
    ]
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        for name, ctype in columns:
            try:
                cur.execute(f"ALTER TABLE listings ADD COLUMN {name} {ctype}")
                print(f"Added column: {name}")
            except sqlite3.OperationalError as e:
                if "duplicate column name" in str(e).lower():
                    print(f"Column already exists: {name}")
                else:
                    raise
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_listings_sold_date ON listings(sold_date)"
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
