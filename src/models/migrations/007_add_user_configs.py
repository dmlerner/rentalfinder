"""Migration 007: Add user_configs table.

Stores user configuration in the database, replacing YAML files as
the programmatic config store. The Google Sheet Config tab remains
the source of truth; this table is the synced copy.

Run with: python -m src.models.migrations.007_add_user_configs
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db") -> None:
    """Add user_configs table."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check if table already exists
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='user_configs'"
    )
    if cursor.fetchone():
        print("user_configs table already exists, skipping")
        conn.close()
        return

    cursor.execute("""
        CREATE TABLE user_configs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id VARCHAR(50) UNIQUE NOT NULL,
            name VARCHAR(200) NOT NULL,
            email VARCHAR(200) NOT NULL,
            sheet_id VARCHAR(100) NOT NULL,
            sheet_name VARCHAR(100),
            listing_mode VARCHAR(20) NOT NULL DEFAULT 'rent',
            budget_target INTEGER NOT NULL DEFAULT 0,
            budget_max INTEGER NOT NULL DEFAULT 0,
            min_sqft INTEGER NOT NULL DEFAULT 0,
            max_sqft INTEGER NOT NULL DEFAULT 0,
            work_location VARCHAR(200),
            family_location VARCHAR(200),
            search_areas TEXT NOT NULL,
            preferences TEXT NOT NULL,
            scoring_weights TEXT NOT NULL,
            commute_destinations TEXT NOT NULL,
            demographics_weights TEXT NOT NULL,
            sheet_hidden_columns TEXT NOT NULL DEFAULT '[]',
            sheet_custom_columns TEXT NOT NULL DEFAULT '[]',
            description TEXT,
            zip_codes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_configs_user_id ON user_configs(user_id)"
    )

    conn.commit()
    conn.close()
    print("Created user_configs table")


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
