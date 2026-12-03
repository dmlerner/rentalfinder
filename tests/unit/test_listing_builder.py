# tests/unit/test_listing_builder.py
"""Tests for listing_builder to ensure all expected columns are output."""

import pytest

from src.models.listing import Listing
from src.pipeline.output.listing_builder import build_listing_row
from src.sheets.client import DEFAULT_COLUMN_ORDER


class TestBuildListingRow:
    """Tests for build_listing_row function."""

    @pytest.fixture
    def sample_listing(self):
        """Create a sample listing with all fields populated."""
        return Listing(
            url="http://example.com/test",
            address="123 Test St",
            city="Springfield",
            zip_code="80004",
            price=1500,
            bedrooms=2,
            bathrooms=1,
            sqft=800,
            noise_score=75,
            drive_time_minutes=20,
            drive_time_oakdale=30,
            drive_time_pine_hills=40,
            dog_score=4,
            aesthetics=3,
        )

    def test_all_managed_columns_present(self, sample_listing):
        """build_listing_row should output all managed columns from DEFAULT_COLUMN_ORDER."""
        row = build_listing_row(
            listing=sample_listing,
            analysis=None,
            existing_status=None,
            today="2024-01-01",
            over_budget=False,
            non_target_city=False,
        )

        # These columns are NOT output by build_listing_row (handled elsewhere):
        # - Address: Added by sheet_updater with format_maps_link
        # - URL: Added by sheet_updater
        # - Rating: User-only column (not managed)
        # - State: User-only column (not managed)
        # - First: Added by sheet_updater for new listings
        # - Dana Notes: User column
        excluded = {"Address", "URL", "Rating", "State", "First"}

        expected_cols = [c for c in DEFAULT_COLUMN_ORDER if c not in excluded]

        missing = [col for col in expected_cols if col not in row]
        assert not missing, f"Missing columns in build_listing_row output: {missing}"

    def test_demographic_columns_present(self, sample_listing):
        """Demographic columns must be in the output."""
        row = build_listing_row(
            listing=sample_listing,
            analysis=None,
            existing_status=None,
            today="2024-01-01",
            over_budget=False,
            non_target_city=False,
        )

        demo_cols = ["Demo", "White%", "Black%", "Asian%", "Hisp%"]
        missing = [col for col in demo_cols if col not in row]
        assert not missing, f"Missing demographic columns: {missing}"

    def test_score_columns_present(self, sample_listing):
        """All score columns must be in the output."""
        row = build_listing_row(
            listing=sample_listing,
            analysis=None,
            existing_status=None,
            today="2024-01-01",
            over_budget=False,
            non_target_city=False,
        )

        score_cols = ["Dog", "Look", "Value", "Size", "Cmte", "Quiet", "Demo", "Score"]
        missing = [col for col in score_cols if col not in row]
        assert not missing, f"Missing score columns: {missing}"
