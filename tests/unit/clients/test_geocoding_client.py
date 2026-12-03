"""Tests for geocoding client."""

from unittest.mock import patch, MagicMock
from src.clients.geocoding_client import geocode_address


def test_geocode_address_returns_coords():
    """geocode_address should return (lat, lon) tuple."""
    with patch("src.clients.geocoding_client.googlemaps.Client") as mock_client:
        mock_client.return_value.geocode.return_value = [{
            "geometry": {
                "location": {"lat": 32.8716, "lng": -117.2125}
            }
        }]

        result = geocode_address("4545 La Jolla Village Dr, San Diego, CA", "fake_api_key")

        assert result is not None
        lat, lon = result
        assert 32.0 < lat < 34.0
        assert -118.0 < lon < -104.0


def test_geocode_address_returns_none_on_failure():
    """geocode_address should return None if geocoding fails."""
    with patch("src.clients.geocoding_client.googlemaps.Client") as mock_client:
        mock_client.return_value.geocode.return_value = []

        result = geocode_address("Invalid Address XYZ", "fake_api_key")

        assert result is None
