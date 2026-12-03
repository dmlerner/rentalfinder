# tests/pipeline/test_demographics_phase.py
"""Tests for demographics enrichment phase."""

from unittest.mock import MagicMock


def test_enrich_demographics_updates_listing():
    """Test that demographics enrichment updates listing dict."""
    from src.pipeline.demographics_phase import enrich_listing_demographics

    mock_client = MagicMock()
    mock_client.get_demographics_by_tract.return_value = {
        "white_pct": 45.2,
        "black_pct": 8.1,
        "asian_pct": 15.3,
        "hispanic_pct": 28.4,
    }
    mock_client.get_tract_from_coordinates.return_value = "06073010100"

    listing = {
        "listing_id": "test123",
        "latitude": 32.8,
        "longitude": -117.1,
    }

    result = enrich_listing_demographics(listing, mock_client)

    assert result["census_tract"] == "06073010100"
    assert result["white_pct"] == 45.2
    assert result["black_pct"] == 8.1
    assert result["asian_pct"] == 15.3
    assert result["hispanic_pct"] == 28.4


def test_enrich_demographics_skips_without_coordinates():
    """Test that listings without coordinates are skipped."""
    from src.pipeline.demographics_phase import enrich_listing_demographics

    mock_client = MagicMock()

    listing = {
        "listing_id": "test123",
        # No coordinates
    }

    result = enrich_listing_demographics(listing, mock_client)

    assert "census_tract" not in result
    mock_client.get_tract_from_coordinates.assert_not_called()
    mock_client.get_demographics_by_tract.assert_not_called()
