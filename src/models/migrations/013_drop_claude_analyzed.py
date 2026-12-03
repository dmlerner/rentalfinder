"""Migration 013: drop the vestigial claude_analyzed column.

The canonical 'has this been analyzed?' marker is `analyzed_by` (set to
'claude' or 'heuristic' by analyze_single_listing). Migration 008 already
backfilled analyzed_by from claude_analyzed and reconciled contradictions;
nothing in the live code path writes to claude_analyzed anymore.

Run with: python -m src.models.migrations.013_drop_claude_analyzed
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    try:
        cols = {row[1] for row in cur.execute("PRAGMA table_info(listings)").fetchall()}
        if "claude_analyzed" not in cols:
            print("Column already dropped: claude_analyzed")
            return
        # Requires SQLite >= 3.35 (March 2021). Python 3.12 typically bundles a
        # newer SQLite; check defensively.
        major, minor, patch = (int(p) for p in sqlite3.sqlite_version.split("."))
        if (major, minor) < (3, 35):
            raise RuntimeError(
                f"SQLite {sqlite3.sqlite_version} too old to DROP COLUMN; "
                "need >= 3.35"
            )
        cur.execute("ALTER TABLE listings DROP COLUMN claude_analyzed")
        conn.commit()
        print("Dropped column: claude_analyzed")
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
