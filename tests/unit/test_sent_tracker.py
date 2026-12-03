# tests/unit/test_sent_tracker.py
from unittest.mock import patch

from src.sent_tracker import (
    load_seen_urls,
    mark_as_seen,
    mark_as_sent,
    was_featured,
    was_seen,
)


class TestSeenTracking:
    def test_mark_as_seen_adds_url(self, tmp_path):
        """mark_as_seen adds URL to seen set."""
        seen_file = tmp_path / "seen_listings.json"

        with patch("src.sent_tracker.SEEN_FILE", seen_file):
            mark_as_seen(["https://example.com/1", "https://example.com/2"])
            seen = load_seen_urls()

            assert "https://example.com/1" in seen
            assert "https://example.com/2" in seen

    def test_was_seen_returns_true_for_seen_url(self, tmp_path):
        """was_seen returns True for URLs that have been marked seen."""
        seen_file = tmp_path / "seen_listings.json"

        with patch("src.sent_tracker.SEEN_FILE", seen_file):
            mark_as_seen(["https://example.com/1"])

            assert was_seen("https://example.com/1") is True
            assert was_seen("https://example.com/new") is False

    def test_seen_and_featured_are_separate(self, tmp_path):
        """Seen and featured tracking are independent."""
        seen_file = tmp_path / "seen_listings.json"
        sent_file = tmp_path / "sent_listings.json"

        with (
            patch("src.sent_tracker.SEEN_FILE", seen_file),
            patch("src.sent_tracker.SENT_FILE", sent_file),
        ):
            mark_as_seen(["https://example.com/seen-only"])
            mark_as_sent(["https://example.com/featured"])

            # Seen-only should be seen but not featured
            assert was_seen("https://example.com/seen-only") is True
            assert was_featured("https://example.com/seen-only") is False

            # Featured should be both seen and featured
            assert was_featured("https://example.com/featured") is True
