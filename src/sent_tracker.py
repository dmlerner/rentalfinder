# src/sent_tracker.py
"""Track which listings have been featured in emails and seen in scrapes."""

import json
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent.parent / "data"
SENT_LOG_PATH = DATA_DIR / "sent_listings.json"
SENT_FILE = SENT_LOG_PATH  # Alias for patching in tests
SEEN_FILE = DATA_DIR / "seen_listings.json"
EMAIL_RUNS_FILE = DATA_DIR / "email_runs.json"


class SentTracker:
    """Track run-level email idempotency to prevent duplicate sends on replay.

    This class tracks which (run_id, user_id) combinations have already had
    emails sent, preventing duplicate emails when replaying the pipeline.
    """

    def __init__(self):
        """Initialize the tracker."""
        _ensure_data_dir()

    def _load_runs(self) -> dict:
        """Load the email runs data from file."""
        if not EMAIL_RUNS_FILE.exists():
            return {"sent_runs": []}

        try:
            with open(EMAIL_RUNS_FILE) as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"Could not load email runs from {EMAIL_RUNS_FILE}: {e}")
            return {"sent_runs": []}

    def _save_runs(self, data: dict) -> None:
        """Save the email runs data to file."""
        data["last_updated"] = datetime.now().isoformat()
        with open(EMAIL_RUNS_FILE, "w") as f:
            json.dump(data, f, indent=2)

    def _make_key(self, run_id: str, user_id: str) -> str:
        """Create a unique key for the run_id/user_id combination."""
        return f"{run_id}:{user_id}"

    def mark_sent(self, run_id: str, user_id: str) -> None:
        """Mark that an email was sent for this run_id/user_id combination.

        Args:
            run_id: The pipeline run identifier
            user_id: The user identifier (e.g., 'dana')
        """
        data = self._load_runs()
        key = self._make_key(run_id, user_id)

        if key not in data["sent_runs"]:
            data["sent_runs"].append(key)
            self._save_runs(data)
            logger.info(f"Marked email as sent for run={run_id}, user={user_id}")

    def was_sent(self, run_id: str, user_id: str) -> bool:
        """Check if an email was already sent for this run_id/user_id combination.

        Args:
            run_id: The pipeline run identifier
            user_id: The user identifier (e.g., 'dana')

        Returns:
            True if email was already sent, False otherwise
        """
        data = self._load_runs()
        key = self._make_key(run_id, user_id)
        return key in data["sent_runs"]


def _ensure_data_dir():
    """Ensure the data directory exists."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_sent_urls() -> set[str]:
    """Load set of URLs that have been featured in emails."""
    _ensure_data_dir()
    if not SENT_FILE.exists():
        return set()

    try:
        with open(SENT_FILE) as f:
            data = json.load(f)
            return set(data.get("featured_urls", []))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Could not load sent URLs from {SENT_FILE}: {e}")
        return set()


def mark_as_sent(urls: list[str]) -> None:
    """Mark URLs as having been featured in an email."""
    _ensure_data_dir()

    existing = load_sent_urls()
    new_count = len([u for u in urls if u not in existing])
    existing.update(urls)

    data = {"featured_urls": list(existing), "last_updated": datetime.now().isoformat()}

    with open(SENT_FILE, "w") as f:
        json.dump(data, f, indent=2)

    if new_count > 0:
        logger.info(f"Marked {new_count} new URLs as featured, total: {len(existing)}")


def was_featured(url: str) -> bool:
    """Check if a listing was previously featured."""
    return url in load_sent_urls()


# === SEEN (appeared in any scrape) tracking ===


def load_seen_urls() -> set[str]:
    """Load the set of URLs that have ever been seen in a scrape."""
    _ensure_data_dir()
    if not SEEN_FILE.exists():
        return set()

    try:
        with open(SEEN_FILE) as f:
            data = json.load(f)
            return set(data.get("seen_urls", []))
    except (OSError, json.JSONDecodeError) as e:
        logger.warning(f"Error loading seen tracker: {e}")
        return set()


def mark_as_seen(urls: list[str]) -> None:
    """Mark URLs as having been seen in a scrape."""
    _ensure_data_dir()
    current = load_seen_urls()
    new_count = len([u for u in urls if u not in current])
    current.update(urls)

    data = {
        "seen_urls": list(current),
        "last_updated": datetime.now().isoformat(),
    }

    with open(SEEN_FILE, "w") as f:
        json.dump(data, f, indent=2)

    if new_count > 0:
        logger.info(f"Marked {new_count} new URLs as seen, total: {len(current)}")


def was_seen(url: str) -> bool:
    """Check if a URL has ever been seen in a scrape."""
    return url in load_seen_urls()
