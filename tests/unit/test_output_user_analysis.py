# tests/test_output_user_analysis.py
"""Tests for output phase reading user-specific analysis."""

from src.pipeline.output_phase import build_sheet_row_for_user


def test_build_row_uses_user_analysis():
    """Row data comes from user_analysis table, not listings table."""
    listing = {
        "address": "123 Main St",
        "price": 1500,
        "dog_score": 1,  # Old listing table value
    }

    user_analysis = {
        "dog_score": 5,  # User-specific value
        "overall_score": 4.5,
    }

    row = build_sheet_row_for_user(listing, user_analysis, user_id="dana")

    # Should use user_analysis value, not listing value
    # Scores are integers (0-100 scale), converted to string
    assert row["Dog"] == "5"


def test_build_row_handles_missing_analysis():
    """Handles listing without user analysis gracefully."""
    listing = {
        "address": "456 Oak Ave",
        "price": 1800,
    }

    row = build_sheet_row_for_user(listing, user_analysis=None, user_id="dana")

    # Address is now a hyperlink formula containing the address
    assert "456 Oak Ave" in row["Address"]
    # Default dog score is 50 (neutral on 0-100 scale) or empty
    assert row.get("Dog") in ("50", "")
