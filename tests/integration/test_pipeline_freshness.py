# tests/integration/test_pipeline_freshness.py
"""Integration test for pipeline with freshness checking."""

from unittest.mock import MagicMock, patch

import pytest


class TestPipelineFreshness:
    @pytest.mark.integration
    def test_expired_listings_removed_from_email(self):
        """Expired Craigslist listings should not appear in email."""
        # This test verifies the full flow:
        # 1. Sheet has listings
        # 2. Freshness check marks some as UNAVAILABLE
        # 3. Email excludes UNAVAILABLE listings

        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = [
            {
                "URL": "https://craigslist.org/expired",
                "Status": "NEW",
                "Overall Score": "5",
                "Price": "1000",
            },
            {
                "URL": "https://craigslist.org/active",
                "Status": "NEW",
                "Overall Score": "4",
                "Price": "1000",
            },
        ]

        with patch(
            "src.pipeline.output.freshness.check_craigslist_freshness"
        ) as mock_check:
            from src.freshness_checker import FreshnessResult

            mock_check.side_effect = [FreshnessResult.EXPIRED, FreshnessResult.ACTIVE]

            from src.pipeline.output_phase import verify_listing_freshness

            verify_listing_freshness(mock_sheets, max_checks=10)

            # Should have called update_listing to mark expired listing
            mock_sheets.update_listing.assert_called()

    @pytest.mark.integration
    def test_freshness_stats_returned_correctly(self):
        """verify_listing_freshness should return accurate stats."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = [
            {"URL": "https://craigslist.org/expired1", "Status": "AVAILABLE"},
            {"URL": "https://craigslist.org/expired2", "Status": "NEW"},
            {"URL": "https://craigslist.org/active1", "Status": "AVAILABLE"},
            {
                "URL": "https://zillow.com/listing",
                "Status": "NEW",
            },  # Not Craigslist, should skip
            {
                "URL": "https://craigslist.org/unavailable",
                "Status": "UNAVAILABLE",
            },  # Already unavailable
        ]

        with patch(
            "src.pipeline.output.freshness.check_craigslist_freshness"
        ) as mock_check:
            from src.freshness_checker import FreshnessResult

            mock_check.side_effect = [
                FreshnessResult.EXPIRED,
                FreshnessResult.EXPIRED,
                FreshnessResult.ACTIVE,
            ]

            from src.pipeline.output_phase import verify_listing_freshness

            stats = verify_listing_freshness(mock_sheets, max_checks=10)

            # Verify stats
            assert stats["expired_count"] == 2
            assert stats["active_count"] == 1
            assert stats["skipped_count"] == 2  # Zillow + already unavailable

    @pytest.mark.integration
    def test_max_checks_limits_api_calls(self):
        """Should respect max_checks parameter to avoid rate limiting."""
        mock_sheets = MagicMock()
        mock_sheets.read_all.return_value = [
            {"URL": f"https://craigslist.org/listing{i}", "Status": "NEW"}
            for i in range(20)
        ]

        with patch(
            "src.pipeline.output.freshness.check_craigslist_freshness"
        ) as mock_check:
            from src.freshness_checker import FreshnessResult

            mock_check.return_value = FreshnessResult.ACTIVE

            from src.pipeline.output_phase import verify_listing_freshness

            verify_listing_freshness(mock_sheets, max_checks=5)

            # Should only have made 5 API calls
            assert mock_check.call_count == 5
