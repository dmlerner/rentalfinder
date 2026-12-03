# tests/unit/test_email_idempotency.py
"""Test email idempotency - prevent duplicate emails for the same run."""

from unittest.mock import MagicMock, patch

from src.pipeline.output.email_sender import send_email
from src.sent_tracker import SentTracker


class TestEmailIdempotency:
    """Test run-level email idempotency tracking."""

    def test_email_not_sent_twice_same_run(self, tmp_path):
        """Email should not be sent twice for the same run_id/user_id combo."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker = SentTracker()
            tracker.mark_sent(run_id="run_123", user_id="dana")

            # Should return True - was already sent
            assert tracker.was_sent(run_id="run_123", user_id="dana") is True

    def test_different_run_ids_are_independent(self, tmp_path):
        """Different run_ids should be tracked independently."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker = SentTracker()
            tracker.mark_sent(run_id="run_123", user_id="dana")

            # Different run should not be marked as sent
            assert tracker.was_sent(run_id="run_456", user_id="dana") is False

    def test_different_user_ids_are_independent(self, tmp_path):
        """Different user_ids should be tracked independently."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker = SentTracker()
            tracker.mark_sent(run_id="run_123", user_id="dana")

            # Different user should not be marked as sent
            assert tracker.was_sent(run_id="run_123", user_id="alex") is False

    def test_fresh_tracker_shows_not_sent(self, tmp_path):
        """Fresh tracker with no prior sends should return False."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker = SentTracker()
            assert tracker.was_sent(run_id="run_new", user_id="dana") is False

    def test_tracker_persists_across_instances(self, tmp_path):
        """Tracker state should persist when a new instance is created."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker1 = SentTracker()
            tracker1.mark_sent(run_id="run_123", user_id="dana")

            # New instance should see the same data
            tracker2 = SentTracker()
            assert tracker2.was_sent(run_id="run_123", user_id="dana") is True


class TestEmailSenderIdempotency:
    """Test email_sender integration with SentTracker."""

    def test_email_sender_skips_if_already_sent(self, tmp_path):
        """send_email should skip sending if tracker shows already sent."""
        email_runs_file = tmp_path / "email_runs.json"

        with patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file):
            tracker = SentTracker()
            tracker.mark_sent(run_id="run_123", user_id="dana")

            # Mock all the required dependencies
            mock_sender = MagicMock()
            mock_sheets = MagicMock()
            mock_sheets.read_all.return_value = []

            result = send_email(
                email_sender=mock_sender,
                sheets_client=mock_sheets,
                sheet_id="test_sheet",
                run_id="run_123",
                user_id="dana",
                tracker=tracker,
            )

            # Should skip sending
            assert result["sent"] is False
            assert result["reason"] == "already_sent"
            mock_sender.send_recommendations.assert_not_called()

    def test_email_sender_sends_if_not_already_sent(self, tmp_path):
        """send_email should send and mark as sent for new runs."""
        email_runs_file = tmp_path / "email_runs.json"
        sent_file = tmp_path / "sent_listings.json"

        with (
            patch("src.sent_tracker.EMAIL_RUNS_FILE", email_runs_file),
            patch("src.sent_tracker.SENT_FILE", sent_file),
            patch(
                "src.pipeline.output.email_sender.load_sent_urls", return_value=set()
            ),
        ):
            tracker = SentTracker()

            # Mock all the required dependencies
            mock_sender = MagicMock()
            mock_sender.send_recommendations.return_value = True
            mock_sheets = MagicMock()
            mock_sheets.read_all.return_value = [
                {
                    "URL": "http://example.com/1",
                    "Status": "ACTIVE",
                    "Score": "4.5",
                    "$": "1500",
                }
            ]

            result = send_email(
                email_sender=mock_sender,
                sheets_client=mock_sheets,
                sheet_id="test_sheet",
                run_id="run_456",
                user_id="dana",
                tracker=tracker,
            )

            # Should send
            assert result["email_sent"] is True
            mock_sender.send_recommendations.assert_called_once()

            # Should be marked as sent now
            assert tracker.was_sent(run_id="run_456", user_id="dana") is True

    def test_email_sender_works_without_tracker(self, tmp_path):
        """send_email should work normally if no tracker is provided."""
        sent_file = tmp_path / "sent_listings.json"

        with (
            patch("src.sent_tracker.SENT_FILE", sent_file),
            patch(
                "src.pipeline.output.email_sender.load_sent_urls", return_value=set()
            ),
        ):
            mock_sender = MagicMock()
            mock_sender.send_recommendations.return_value = True
            mock_sheets = MagicMock()
            mock_sheets.read_all.return_value = [
                {
                    "URL": "http://example.com/1",
                    "Status": "ACTIVE",
                    "Score": "4.5",
                    "$": "1500",
                }
            ]

            # No tracker provided - should still work
            result = send_email(
                email_sender=mock_sender,
                sheets_client=mock_sheets,
                sheet_id="test_sheet",
            )

            assert result["email_sent"] is True
            mock_sender.send_recommendations.assert_called_once()
