"""Real integration tests for HowLoud API."""

import os

import pytest

from src.clients.howloud_client import HowLoudClient


@pytest.fixture
def howloud_api_key():
    """Get HowLoud API key from environment or file."""
    # Try env var first
    api_key = os.environ.get("HOWLOUD_API_KEY")

    if not api_key:
        # Try file
        try:
            with open("howloudapikey.txt") as f:
                api_key = f.read().strip()
        except FileNotFoundError:
            pass

    if not api_key:
        pytest.skip("No HowLoud API key available")

    return api_key


@pytest.mark.integration
@pytest.mark.requires_network
class TestRealHowLoud:
    """Integration tests that hit real HowLoud API."""

    def test_get_score_by_address(self, howloud_api_key):
        """Test getting noise score for a real address."""
        client = HowLoudClient(howloud_api_key)

        # Use a well-known address
        result = client.get_score("1600 Pennsylvania Avenue", "Washington", "DC")

        # May or may not have coverage, but should not error
        if result:
            assert "noise_score" in result
            assert "noise_level" in result
            assert isinstance(result["noise_score"], int)
            assert result["noise_score"] >= 50
            assert result["noise_score"] <= 100
            assert result["noise_level"] in [
                "very quiet",
                "quiet",
                "moderate",
                "noisy",
                "very noisy",
            ]

    def test_get_score_invalid_address(self, howloud_api_key):
        """Test handling of invalid/non-existent address."""
        client = HowLoudClient(howloud_api_key)

        result = client.get_score("123 Nonexistent St", "Fakecity", "XX")

        # Should return None for addresses without coverage
        assert result is None

    def test_get_score_by_coordinates(self, howloud_api_key):
        """Test getting noise score by coordinates."""
        client = HowLoudClient(howloud_api_key)

        # Coordinates for downtown San Diego
        result = client.get_score_by_coordinates(32.7157, -117.1611)

        if result:
            assert "noise_score" in result
            assert "noise_level" in result
            assert isinstance(result["noise_score"], int)

    def test_multiple_addresses(self, howloud_api_key):
        """Test fetching scores for multiple addresses."""
        client = HowLoudClient(howloud_api_key)

        addresses = [
            ("Market St", "San Diego", "CA"),
            ("Broadway", "New York", "NY"),
            ("Main St", "Los Angeles", "CA"),
        ]

        results = []
        for address, city, state in addresses:
            result = client.get_score(address, city, state)
            results.append(result)

        # At least some should have results (or all None if no coverage)
        # This just tests that the API calls complete without error
        assert len(results) == 3
