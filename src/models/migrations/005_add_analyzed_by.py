"""Migration 005: Add analyzed_by column to listings table.

Tracks whether a listing was analyzed by 'claude' or 'heuristic'.
Added as part of fail-fast error handling for Claude analysis phase.

Run with: python -m src.models.migrations.005_add_analyzed_by
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db") -> None:
    """Add analyzed_by column to track claude vs heuristic analysis."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    try:
        cursor.execute(
            "ALTER TABLE listings ADD COLUMN analyzed_by VARCHAR(20)"
        )
        print("Added column: analyzed_by")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e).lower():
            print("Column already exists: analyzed_by")
        else:
            raise

    # Backfill: any listing already marked claude_analyzed=1 was analyzed by 'claude'
    cursor.execute(
        "UPDATE listings SET analyzed_by = 'claude' WHERE claude_analyzed = 1 AND analyzed_by IS NULL"
    )
    updated = cursor.rowcount
    if updated:
        print(f"Backfilled {updated} existing claude-analyzed listings")

    conn.commit()
    conn.close()
    print("Migration 005 complete!")


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
