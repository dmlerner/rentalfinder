# src/cache/image_cache.py
"""ImageCache - Track downloaded images to avoid re-downloading."""

import sqlite3
from pathlib import Path

# How long writers wait for the DB lock before raising OperationalError.
# Image downloads run with high concurrency (10+ threads), each opening its
# own connection. Without a busy_timeout, two concurrent INSERTs collide
# instantly and one raises. 30s is far longer than any legitimate single
# write needs.
_BUSY_TIMEOUT_MS = 30_000


def _open(db_path: Path) -> sqlite3.Connection:
    """Open a connection configured for safe concurrent use.

    WAL mode lets readers run alongside a single writer instead of blocking
    on a shared lock. Combined with busy_timeout (which makes writers wait
    rather than error out), this prevents the "database is locked"
    OperationalError that downloader threads were tripping.
    """
    conn = sqlite3.connect(db_path, timeout=_BUSY_TIMEOUT_MS / 1000)
    conn.execute(f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")  # WAL + NORMAL is durable enough
    return conn


class ImageCache:
    """Track downloaded images to avoid re-downloading.

    Uses SQLite for efficient persistence and querying.
    Keys by (listing_id, url) tuple to track per-listing, per-image status.
    """

    def __init__(self, cache_dir: str | Path = ".image_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.cache_dir / "downloads.db"
        self._init_db()

    def _init_db(self):
        """Initialize the SQLite database."""
        with _open(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS downloads (
                    listing_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    local_path TEXT NOT NULL,
                    downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (listing_id, url)
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_listing_id ON downloads(listing_id)"
            )
            conn.commit()

    def mark_downloaded(self, listing_id: str, url: str, local_path: str) -> None:
        """Record that an image was downloaded.

        Args:
            listing_id: Unique identifier for the listing
            url: The URL the image was downloaded from
            local_path: Local filesystem path where image is stored
        """
        with _open(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO downloads (listing_id, url, local_path)
                VALUES (?, ?, ?)
            """,
                (listing_id, url, local_path),
            )
            conn.commit()

    def is_downloaded(self, listing_id: str, url: str) -> bool:
        """Check if image was already downloaded.

        Args:
            listing_id: Unique identifier for the listing
            url: The URL to check

        Returns:
            True if the image was previously downloaded
        """
        with _open(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT 1 FROM downloads WHERE listing_id = ? AND url = ?",
                (listing_id, url),
            )
            return cursor.fetchone() is not None

    def get_local_path(self, listing_id: str, url: str) -> str | None:
        """Get local path for a downloaded image.

        Args:
            listing_id: Unique identifier for the listing
            url: The URL to look up

        Returns:
            Local filesystem path if found, None otherwise
        """
        with _open(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT local_path FROM downloads WHERE listing_id = ? AND url = ?",
                (listing_id, url),
            )
            row = cursor.fetchone()
            return row[0] if row else None

    def get_all_for_listing(self, listing_id: str) -> list[tuple[str, str]]:
        """Get all downloaded images for a listing.

        Args:
            listing_id: Unique identifier for the listing

        Returns:
            List of (url, local_path) tuples
        """
        with _open(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT url, local_path FROM downloads WHERE listing_id = ?",
                (listing_id,),
            )
            return cursor.fetchall()

    def clear_listing(self, listing_id: str) -> None:
        """Clear all downloaded image records for a listing.

        Args:
            listing_id: Unique identifier for the listing to clear
        """
        with _open(self.db_path) as conn:
            conn.execute("DELETE FROM downloads WHERE listing_id = ?", (listing_id,))
            conn.commit()

    def clear_all(self) -> None:
        """Clear all downloaded image records."""
        with _open(self.db_path) as conn:
            conn.execute("DELETE FROM downloads")
            conn.commit()

    def get_stats(self) -> dict:
        """Get cache statistics.

        Returns:
            Dict with total_entries and unique_listings count
        """
        with _open(self.db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) FROM downloads")
            total_entries = cursor.fetchone()[0]

            cursor = conn.execute("SELECT COUNT(DISTINCT listing_id) FROM downloads")
            unique_listings = cursor.fetchone()[0]

        return {
            "total_entries": total_entries,
            "unique_listings": unique_listings,
            "cache_dir": str(self.cache_dir),
        }
