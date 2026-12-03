"""Migration 015: introduce 'claude_image' / 'claude_text' alongside legacy 'claude'.

Background: the streaming pipeline runs Claude BEFORE download_images, so
EVERY listing analyzed via the streaming code path was actually text-only
(description prompt, no vision, no yard inspection). Until now both
image-mode and text-mode were tagged 'claude' indistinguishably, so the
skip check considered a degraded text-only analysis complete and never
re-ran it once images became available.

What this migration does (intentionally narrow):
- Schema-wise, it does NOT change the table — just documents the new
  meaning of analyzed_by values.
- It does NOT retag legacy 'claude' rows. Doing that across the full
  multi-user DB would queue thousands of other users' listings for
  re-analysis on their next pipeline run and waste shared Claude quota.
- Legacy 'claude' is preserved AS-IS and is treated as "complete" by the
  new skip check (see _COMPLETE_TAGS in claude_analysis_phase). It
  effectively means "tagged claude pre-split; quality unknown but we
  don't want to disturb it".

New values written going forward:
- 'claude_image' — full vision-based analysis (preferred quality)
- 'claude_text' — description-only fallback (degraded; eligible for
   auto-retry on next run with images)

To opt-in a specific subset of legacy 'claude' rows for re-analysis,
update them manually:
    UPDATE listings SET analyzed_by = 'claude_text'
    WHERE analyzed_by = 'claude' AND <your scope predicate>;

Run with: python -m src.models.migrations.015_split_claude_analyzed_mode
"""

import sqlite3


def migrate(db_path: str = "listings.db") -> None:
    """No-op migration — documents the analyzed_by split without retagging.

    Kept as a numbered migration so the sequence stays continuous and the
    docstring above remains discoverable as a historical artifact.
    """
    # Connect+close just to validate the DB is reachable and the column
    # we're documenting actually exists. Don't mutate anything.
    conn = sqlite3.connect(db_path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(listings)").fetchall()}
        if "analyzed_by" not in cols:
            raise RuntimeError("listings.analyzed_by missing — earlier migrations not run?")
        n_legacy = conn.execute(
            "SELECT COUNT(*) FROM listings WHERE analyzed_by = 'claude'"
        ).fetchone()[0]
        print(
            f"Migration 015 is documentation-only. {n_legacy} legacy 'claude' rows "
            "remain in place; the new code path treats them as complete."
        )
    finally:
        conn.close()


if __name__ == "__main__":
    migrate()
