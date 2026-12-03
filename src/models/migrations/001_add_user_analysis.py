"""Add user_analysis table for multi-user support.

Run: python -m src.models.migrations.001_add_user_analysis
"""

import sqlite3


def migrate(db_path: str = "listings.db"):
    """Add user_analysis table if it doesn't exist."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check if table exists
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='user_analysis'
    """)

    if cursor.fetchone():
        print("user_analysis table already exists")
        conn.close()
        return

    # Create the table
    cursor.execute("""
        CREATE TABLE user_analysis (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            listing_id INTEGER NOT NULL,
            commute_work_minutes REAL,
            commute_family_minutes REAL,
            dog_score INTEGER,
            dog_notes TEXT,
            aesthetics_score INTEGER,
            value_score INTEGER,
            quiet_score INTEGER,
            overall_score REAL,
            custom_scores TEXT,
            analyzed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, listing_id)
        )
    """)

    # Create indexes
    cursor.execute("CREATE INDEX idx_user_analysis_user ON user_analysis(user_id)")
    cursor.execute(
        "CREATE INDEX idx_user_analysis_listing ON user_analysis(listing_id)"
    )

    conn.commit()
    conn.close()
    print("Created user_analysis table")


if __name__ == "__main__":
    migrate()
