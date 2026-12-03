"""Migration 008: Backfill analyzed_by from claude_analyzed and fix contradictions.

Fixes data integrity issues:
- claude_analyzed=1, analyzed_by=NULL -> set analyzed_by='claude'
- claude_analyzed=0, analyzed_by='claude' -> contradictory, set analyzed_by=NULL (needs re-analysis)
- analyzed_by='heuristic' -> reset to NULL so Claude retries them

Run with: python -m src.models.migrations.008_backfill_analyzed_by
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db"):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # 1. Backfill: claude_analyzed=1 but no analyzed_by
    cur.execute(
        "UPDATE listings SET analyzed_by = 'claude' "
        "WHERE claude_analyzed = 1 AND analyzed_by IS NULL"
    )
    print(f"Backfilled {cur.rowcount} rows: claude_analyzed=1 -> analyzed_by='claude'")

    # 2. Fix contradiction: claude_analyzed=0 but analyzed_by='claude'
    # These got clobbered by the COALESCE upsert bug. Reset so they get re-analyzed.
    cur.execute(
        "UPDATE listings SET analyzed_by = NULL "
        "WHERE claude_analyzed = 0 AND analyzed_by = 'claude'"
    )
    print(f"Reset {cur.rowcount} contradictory rows: claude_analyzed=0, analyzed_by='claude' -> NULL")

    # 3. Reset heuristic fallbacks so they get retried with Claude
    cur.execute(
        "UPDATE listings SET analyzed_by = NULL "
        "WHERE analyzed_by = 'heuristic'"
    )
    print(f"Reset {cur.rowcount} heuristic rows for Claude retry")

    conn.commit()

    # Verify
    cur.execute(
        "SELECT analyzed_by, COUNT(*) FROM listings GROUP BY analyzed_by"
    )
    print("\nPost-migration state:")
    for row in cur.fetchall():
        print(f"  analyzed_by={row[0]}: {row[1]}")

    conn.close()


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
