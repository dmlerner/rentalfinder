"""Migrate existing Dana-specific analysis from listings table to user_analysis.

This copies dog_score, dog_notes, aesthetics, drive_time_* columns
from listings to user_analysis for user_id='dana'.

Run: python -m src.models.migrations.002_migrate_dana_analysis
"""

import sqlite3


def migrate(db_path: str = "listings.db"):
    """Migrate Dana's analysis data to user_analysis table."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Check if user_analysis table exists
    cursor.execute("""
        SELECT name FROM sqlite_master
        WHERE type='table' AND name='user_analysis'
    """)
    if not cursor.fetchone():
        print(
            "Error: user_analysis table doesn't exist. Run 001_add_user_analysis first."
        )
        conn.close()
        return

    # Count listings with analysis data
    cursor.execute("""
        SELECT COUNT(*) FROM listings
        WHERE dog_score IS NOT NULL OR claude_analyzed = 1
    """)
    count = cursor.fetchone()[0]
    print(f"Found {count} listings with analysis data to migrate")

    if count == 0:
        print("Nothing to migrate")
        conn.close()
        return

    # Migrate data
    cursor.execute("""
        INSERT OR REPLACE INTO user_analysis (
            user_id, listing_id,
            dog_score, dog_notes, aesthetics_score,
            commute_work_minutes, commute_family_minutes,
            analyzed_at
        )
        SELECT
            'dana',
            id,
            dog_score,
            dog_notes,
            aesthetics,
            drive_time_minutes,
            drive_time_oakdale,
            COALESCE(updated_at, CURRENT_TIMESTAMP)
        FROM listings
        WHERE dog_score IS NOT NULL OR claude_analyzed = 1
    """)

    migrated = cursor.rowcount
    conn.commit()
    conn.close()

    print(f"Migrated {migrated} analyses to user_analysis table for user='dana'")


if __name__ == "__main__":
    migrate()
