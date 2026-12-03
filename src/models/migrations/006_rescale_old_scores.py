"""Migration 006: Rescale old 1-5 scores to 1-100 scale.

When the scoring system changed from 1-5 to 1-100, existing data was not
migrated. This migration converts all scores that are clearly on the old
1-5 scale (value <= 5) to the 1-100 scale by multiplying by 20.

Affected tables/columns:
- listings.aesthetics: 614 rows with values 1-5
- listings.dog_score: 457 rows with values 1-5
- user_analysis.aesthetics_score: 138 rows with values 2-4
- user_analysis.dog_score: 138 rows with values 1-5

Run with: python -m src.models.migrations.006_rescale_old_scores
"""

import sqlite3
import sys


def migrate(db_path: str = "listings.db") -> None:
    """Rescale old 1-5 scores to 1-100 by multiplying by 20."""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()

    # Listings: aesthetics
    cursor.execute(
        "UPDATE listings SET aesthetics = aesthetics * 20 "
        "WHERE aesthetics IS NOT NULL AND aesthetics <= 5"
    )
    print(f"Rescaled {cursor.rowcount} listings.aesthetics values")

    # Listings: dog_score
    cursor.execute(
        "UPDATE listings SET dog_score = dog_score * 20 "
        "WHERE dog_score IS NOT NULL AND dog_score <= 5"
    )
    print(f"Rescaled {cursor.rowcount} listings.dog_score values")

    # User analysis: aesthetics_score
    cursor.execute(
        "UPDATE user_analysis SET aesthetics_score = aesthetics_score * 20 "
        "WHERE aesthetics_score IS NOT NULL AND aesthetics_score <= 5"
    )
    print(f"Rescaled {cursor.rowcount} user_analysis.aesthetics_score values")

    # User analysis: dog_score
    cursor.execute(
        "UPDATE user_analysis SET dog_score = dog_score * 20 "
        "WHERE dog_score IS NOT NULL AND dog_score <= 5"
    )
    print(f"Rescaled {cursor.rowcount} user_analysis.dog_score values")

    conn.commit()
    conn.close()
    print("Migration 006 complete!")


if __name__ == "__main__":
    db_path = sys.argv[1] if len(sys.argv) > 1 else "listings.db"
    migrate(db_path)
