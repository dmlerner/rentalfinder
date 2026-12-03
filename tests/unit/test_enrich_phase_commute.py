# tests/unit/test_enrich_phase_commute.py
"""Tests for per-user commute enrichment."""

from unittest.mock import patch, MagicMock


def test_get_all_commute_destinations_returns_list():
    """get_all_commute_destinations should return list of unique destinations."""
    from src.pipeline.enrich_phase import get_all_commute_destinations

    # Should return unique destinations across all users
    destinations = get_all_commute_destinations()

    assert isinstance(destinations, list)
    # Each destination should have name and address
    for dest in destinations:
        assert "name" in dest
        assert "address" in dest


def test_get_all_commute_destinations_deduplicates():
    """Destinations with the same address should appear only once."""
    from src.pipeline.enrich_phase import get_all_commute_destinations

    destinations = get_all_commute_destinations()

    # Check that addresses are unique
    addresses = [d["address"] for d in destinations]
    assert len(addresses) == len(set(addresses))


def test_calculate_commutes_stores_commute_times_json():
    """_calculate_commutes should store results in commute_times JSON field."""
    from src.pipeline.enrich_phase import _calculate_commutes

    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
    }

    # Mock the commute calculation to return some data
    with patch(
        "src.pipeline.enrich_phase.get_all_commute_destinations"
    ) as mock_get_dests:
        mock_get_dests.return_value = [
            {"name": "work", "address": "Springfield, CA", "coords": (39.8, -104.97)},
        ]
        with patch(
            "src.pipeline.enrich_phase.calculate_commutes_to_destinations"
        ) as mock_calc:
            mock_calc.return_value = {"work": {"minutes": 25, "miles": 15.5}}

            result = _calculate_commutes(listing, "fake_api_key")

    assert result is True
    assert "commute_times" in listing
    assert listing["commute_times"]["work"]["minutes"] == 25


def test_calculate_commutes_populates_legacy_columns():
    """_calculate_commutes should also populate legacy drive_time columns."""
    from src.pipeline.enrich_phase import _calculate_commutes

    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
    }

    with patch(
        "src.pipeline.enrich_phase.get_all_commute_destinations"
    ) as mock_get_dests:
        mock_get_dests.return_value = [
            {"name": "work", "address": "Springfield, CA", "coords": (39.8, -104.97)},
            {"name": "oakdale", "address": "Oakdale, CA", "coords": (39.06, -104.81)},
        ]
        with patch(
            "src.pipeline.enrich_phase.calculate_commutes_to_destinations"
        ) as mock_calc:
            mock_calc.return_value = {
                "work": {"minutes": 25, "miles": 15.5},
                "oakdale": {"minutes": 15, "miles": 10.0},
            }

            _calculate_commutes(listing, "fake_api_key")

    # Legacy columns should be populated for backwards compatibility
    assert listing["drive_time_minutes"] == 25
    assert listing["drive_time_oakdale"] == 15


def test_calculate_commutes_uses_alex_for_pine_hills():
    """_calculate_commutes should map 'alex' destination to pine_hills column."""
    from src.pipeline.enrich_phase import _calculate_commutes

    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
    }

    with patch(
        "src.pipeline.enrich_phase.get_all_commute_destinations"
    ) as mock_get_dests:
        mock_get_dests.return_value = [
            {"name": "alex", "address": "Pine hills, CA", "coords": (39.22, -105.11)},
        ]
        with patch(
            "src.pipeline.enrich_phase.calculate_commutes_to_destinations"
        ) as mock_calc:
            mock_calc.return_value = {
                "alex": {"minutes": 30, "miles": 25.0},
            }

            _calculate_commutes(listing, "fake_api_key")

    # 'alex' should map to drive_time_pine_hills for backwards compat
    assert listing["drive_time_pine_hills"] == 30


def test_needs_commute_calculation_returns_false_when_commute_times_present():
    """_needs_commute_calculation should return False if commute_times is populated."""
    from src.pipeline.enrich_phase import _needs_commute_calculation

    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
        "commute_times": {"work": {"minutes": 25}},
    }

    assert _needs_commute_calculation(listing) is False


def test_needs_commute_calculation_returns_true_when_no_commute_data():
    """_needs_commute_calculation should return True if no commute data exists."""
    from src.pipeline.enrich_phase import _needs_commute_calculation

    listing = {
        "latitude": 33.0,
        "longitude": -117.0,
    }

    assert _needs_commute_calculation(listing) is True
