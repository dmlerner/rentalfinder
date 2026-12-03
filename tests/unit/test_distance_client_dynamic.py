"""Tests for dynamic destination commute calculation."""

from unittest.mock import patch, MagicMock
from src.clients.distance_client import calculate_commutes_to_destinations


def test_calculate_commutes_to_custom_destinations():
    """Should calculate commute to user-defined destinations."""
    destinations = [
        {"name": "utc", "address": "4545 La Jolla Village Dr", "coords": (32.8716, -117.2125)},
        {"name": "beach", "address": "La Jolla Shores", "coords": (32.8567, -117.2572)},
    ]
    origin = (32.7157, -117.1611)  # Downtown SD

    with patch("src.clients.distance_client.DistanceMatrixClient") as mock_client:
        mock_instance = MagicMock()
        mock_instance.get_drive_time.return_value = {
            "duration_minutes": 20,
            "distance_miles": 10.5,
        }
        mock_client.return_value = mock_instance

        result = calculate_commutes_to_destinations(origin, destinations, "fake_key")

        assert "utc" in result
        assert "beach" in result
        assert result["utc"]["minutes"] == 20
        assert result["beach"]["miles"] == 10.5
