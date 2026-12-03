"""Migration 003: Add listing_mode, building_id, and purchase fields.

Run with: python -m src.models.migrations.003_add_listing_mode
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db") -> None:
    """Add new columns for buy mode and building relationships."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    columns = [
        ("listing_mode", "TEXT DEFAULT 'rent'"),
        ("building_id", "INTEGER"),
        ("hoa_fees", "REAL"),
        ("property_tax", "REAL"),
        ("year_built", "INTEGER"),
        ("lot_size_sqft", "INTEGER"),
    ]

    for col_name, col_type in columns:
        try:
            cursor.execute(f"ALTER TABLE listings ADD COLUMN {col_name} {col_type}")
            print(f"Added column: {col_name}")
        except sqlite3.OperationalError as e:
            if "duplicate column name" in str(e).lower():
                print(f"Column already exists: {col_name}")
            else:
                raise

    # Create index on building_id for faster unit lookups
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_listings_building_id ON listings(building_id)"
        )
        print("Created index: idx_listings_building_id")
    except sqlite3.OperationalError:
        print("Index already exists: idx_listings_building_id")

    # Create index on listing_mode for filtering
    try:
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_listings_listing_mode ON listings(listing_mode)"
        )
        print("Created index: idx_listings_listing_mode")
    except sqlite3.OperationalError:
        print("Index already exists: idx_listings_listing_mode")

    conn.commit()
    conn.close()
    print("Migration 003 complete!")


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
