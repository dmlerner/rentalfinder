# tests/unit/test_commute_calculator.py
from unittest.mock import Mock, patch


def test_calculate_commutes_to_destinations():
    """Should calculate commute times to provided destinations."""
    with patch("src.clients.distance_client.DistanceMatrixClient") as mock_client_class:
        mock_client = Mock()
        mock_client_class.return_value = mock_client

        # Mock get_drive_time to return consistent results
        mock_client.get_drive_time.return_value = {
            "duration": 1800,
            "duration_minutes": 30.0,
            "distance": 25000,
            "distance_miles": 15.5,
        }

        from src.clients.distance_client import calculate_commutes_to_destinations

        origin = (39.8, -104.9)
        destinations = [
            {"name": "work", "coords": (39.81, -104.97)},
            {"name": "family", "coords": (39.06, -104.81)},
        ]
        commutes = calculate_commutes_to_destinations(origin, destinations, "fake-api-key")

        assert "work" in commutes
        assert "family" in commutes
        assert commutes["work"]["minutes"] == 30
        assert commutes["work"]["miles"] == 15.5


def test_calculate_commutes_handles_api_failure():
    """Should handle API failures gracefully."""
    with patch("src.clients.distance_client.DistanceMatrixClient") as mock_client_class:
        mock_client = Mock()
        mock_client_class.return_value = mock_client

        # Mock get_drive_time to return None (API failure)
        mock_client.get_drive_time.return_value = None

        from src.clients.distance_client import calculate_commutes_to_destinations

        origin = (39.8, -104.9)
        destinations = [
            {"name": "work", "coords": (39.81, -104.97)},
        ]
        commutes = calculate_commutes_to_destinations(origin, destinations, "fake-api-key")

        assert "work" in commutes
        assert commutes["work"]["minutes"] is None
        assert commutes["work"]["miles"] is None


def test_calculate_commutes_skips_missing_coords():
    """Destinations without coords should be skipped with None values."""
    with patch("src.clients.distance_client.DistanceMatrixClient") as mock_client_class:
        mock_client = Mock()
        mock_client_class.return_value = mock_client

        from src.clients.distance_client import calculate_commutes_to_destinations

        origin = (39.8, -104.9)
        destinations = [
            {"name": "no_coords"},  # Missing coords
        ]
        commutes = calculate_commutes_to_destinations(origin, destinations, "fake-api-key")

        assert commutes["no_coords"]["minutes"] is None
        # Should not have called the API
        mock_client.get_drive_time.assert_not_called()
