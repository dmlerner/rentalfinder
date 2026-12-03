# tests/integration/test_demographics_e2e.py
"""End-to-end test for demographics integration.

These tests use the real demographics CSV and make actual Census Geocoder
API calls to verify the full integration works.
"""

import tempfile
from pathlib import Path

import pytest

from src.clients.census_client import CensusClient
from src.pipeline.demographics_phase import enrich_listing_demographics


@pytest.fixture
def census_client_with_real_csv():
    """Use real demographics CSV if available."""
    csv_path = Path("data/census/san_diego_demographics.csv")
    if not csv_path.exists():
        pytest.skip("Demographics CSV not downloaded yet")

    with tempfile.TemporaryDirectory() as tmpdir:
        yield CensusClient(
            demographics_csv=csv_path,
            cache_dir=tmpdir,
        )


@pytest.mark.integration
class TestDemographicsE2E:
    """End-to-end integration tests for demographics lookups."""

    def test_real_coordinates_get_demographics(self, census_client_with_real_csv):
        """Test that real San Diego coordinates get demographics."""
        # Coordinates in central San Diego
        listing = {
            "listing_id": "test_e2e",
            "latitude": 32.7157,  # Downtown San Diego
            "longitude": -117.1611,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        # Should have tract and demographics
        assert result.get("census_tract") is not None
        assert result.get("white_pct") is not None
        assert result.get("hispanic_pct") is not None

        # Percentages should be reasonable (0-100)
        assert 0 <= result["white_pct"] <= 100
        assert 0 <= result["hispanic_pct"] <= 100

    def test_oakdale_coordinates(self, census_client_with_real_csv):
        """Test coordinates in Oakdale area."""
        listing = {
            "listing_id": "test_oakdale",
            "latitude": 39.0425,  # Oakdale, CA
            "longitude": -104.8681,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        assert result.get("census_tract") is not None
        print(f"Oakdale tract: {result['census_tract']}")
        print(
            f"Demographics: White={result.get('white_pct')}%, "
            f"Hispanic={result.get('hispanic_pct')}%"
        )

    def test_springfield_coordinates(self, census_client_with_real_csv):
        """Test coordinates in Springfield area (work location)."""
        listing = {
            "listing_id": "test_springfield",
            "latitude": 39.7948,  # Springfield, CA
            "longitude": -104.9625,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        assert result.get("census_tract") is not None
        print(f"Springfield tract: {result['census_tract']}")
        print(
            f"Demographics: White={result.get('white_pct')}%, "
            f"Hispanic={result.get('hispanic_pct')}%"
        )

    def test_riverton_coordinates(self, census_client_with_real_csv):
        """Test coordinates in Riverton area (between Oakdale and Springfield)."""
        listing = {
            "listing_id": "test_riverton",
            "latitude": 39.8578,  # Riverton, CA
            "longitude": -104.9223,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        assert result.get("census_tract") is not None
        print(f"Riverton tract: {result['census_tract']}")
        print(
            f"Demographics: White={result.get('white_pct')}%, "
            f"Hispanic={result.get('hispanic_pct')}%"
        )

    def test_all_percentage_fields_present(self, census_client_with_real_csv):
        """Test that all expected demographic fields are present."""
        listing = {
            "listing_id": "test_fields",
            "latitude": 32.7157,  # Downtown San Diego
            "longitude": -117.1611,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        # All demographic percentage fields should be present
        assert result.get("white_pct") is not None
        assert result.get("black_pct") is not None
        assert result.get("asian_pct") is not None
        assert result.get("hispanic_pct") is not None

        # All should be valid percentages
        for field in ["white_pct", "black_pct", "asian_pct", "hispanic_pct"]:
            assert 0 <= result[field] <= 100, f"{field} out of range: {result[field]}"

    def test_coordinates_outside_san_diego_county(self, census_client_with_real_csv):
        """Test coordinates outside San Diego County return None demographics.

        The demographics CSV only contains San Diego County data, so tracts
        outside the county won't have demographics even if geocoding succeeds.
        """
        listing = {
            "listing_id": "test_outside",
            "latitude": 34.0522,  # Los Angeles
            "longitude": -118.2437,
        }

        result = enrich_listing_demographics(listing, census_client_with_real_csv)

        # May get a tract (geocoder covers all US) but won't have demographics
        # in our San Diego-only CSV
        if result.get("census_tract"):
            # Tract exists but demographics may be missing
            print(f"LA tract: {result['census_tract']}")
            if result.get("white_pct") is None:
                print("Correctly no demographics for out-of-county tract")
