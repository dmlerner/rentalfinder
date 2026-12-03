"""Tests for Census client."""

import csv

import pytest

from src.clients.census_client import CensusClient


@pytest.fixture
def sample_demographics_csv(tmp_path):
    """Create a sample demographics CSV for testing."""
    csv_path = tmp_path / "san_diego_demographics.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "geoid", "name", "total_pop",
            "white_pct", "black_pct", "asian_pct", "hispanic_pct"
        ])
        writer.writerow([
            "06073010100", "Census Tract 101, San Diego", "5000",
            "45.2", "8.1", "15.3", "28.4"
        ])
        writer.writerow([
            "06073010200", "Census Tract 102, San Diego", "3500",
            "62.1", "5.2", "10.8", "19.5"
        ])
    return csv_path


@pytest.mark.unit
class TestCensusClient:
    """Unit tests for CensusClient class."""

    def test_load_demographics(self, sample_demographics_csv, tmp_path):
        """Test loading demographics CSV."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=sample_demographics_csv,
            cache_dir=cache_dir,
        )
        assert "06073010100" in client._demographics
        assert client._demographics["06073010100"]["white_pct"] == 45.2

    def test_get_demographics_by_tract(self, sample_demographics_csv, tmp_path):
        """Test looking up demographics by tract GEOID."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=sample_demographics_csv,
            cache_dir=cache_dir,
        )
        result = client.get_demographics_by_tract("06073010100")
        assert result is not None
        assert result["white_pct"] == 45.2
        assert result["black_pct"] == 8.1
        assert result["asian_pct"] == 15.3
        assert result["hispanic_pct"] == 28.4

    def test_get_demographics_unknown_tract(self, sample_demographics_csv, tmp_path):
        """Test looking up unknown tract returns None."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=sample_demographics_csv,
            cache_dir=cache_dir,
        )
        result = client.get_demographics_by_tract("99999999999")
        assert result is None

    def test_get_demographics_total_pop(self, sample_demographics_csv, tmp_path):
        """Test that total_pop is correctly parsed as integer."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=sample_demographics_csv,
            cache_dir=cache_dir,
        )
        result = client.get_demographics_by_tract("06073010100")
        assert result is not None
        assert result["total_pop"] == 5000
        assert isinstance(result["total_pop"], int)

    def test_load_multiple_tracts(self, sample_demographics_csv, tmp_path):
        """Test that all tracts from CSV are loaded."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=sample_demographics_csv,
            cache_dir=cache_dir,
        )
        assert len(client._demographics) == 2
        assert "06073010100" in client._demographics
        assert "06073010200" in client._demographics

    def test_missing_csv_file(self, tmp_path):
        """Test graceful handling of missing demographics CSV."""
        cache_dir = tmp_path / "cache"
        client = CensusClient(
            demographics_csv=tmp_path / "nonexistent.csv",
            cache_dir=cache_dir,
        )
        # Should not raise, just have empty demographics
        assert len(client._demographics) == 0
