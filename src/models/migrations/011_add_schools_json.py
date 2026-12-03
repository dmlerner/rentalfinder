"""Migration 011: add schools_json TEXT column to listings.

Zillow's Apify payload includes the three zoned schools (ES/MS/HS) with
GreatSchools ratings. Previously the normalizer dropped this field; now
it's preserved as a JSON-encoded string so consumers (Sales tab, school
scorer) can read school data without re-scraping.

Run with: python -m src.models.migrations.011_add_schools_json
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        try:
            cur.execute("ALTER TABLE listings ADD COLUMN schools_json TEXT")
            print("Added column: schools_json")
        except sqlite3.OperationalError as e:
            if "duplicate column name" in str(e).lower():
                print("Column already exists: schools_json")
            else:
                raise
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
