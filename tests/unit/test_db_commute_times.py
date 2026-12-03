"""Tests for commute_times JSON storage."""

import json
from src.database import ListingDatabase


def test_commute_times_stored_as_json():
    """Listing should store commute_times as JSON dict."""
    db = ListingDatabase(":memory:")

    listing = {
        "listing_id": "test_commute_123",
        "url": "https://example.com/test",
        "address": "123 Test St",
        "city": "San Diego",
        "price": 2000,
        "commute_times": {
            "utc": {"minutes": 15, "miles": 8.5},
            "work": {"minutes": 25, "miles": 12.0},
        },
    }

    db.insert_listing(listing)
    result = db.get_listing_by_id("test_commute_123")

    assert result is not None
    assert "commute_times" in result
    assert isinstance(result["commute_times"], dict)
    assert result["commute_times"]["utc"]["minutes"] == 15


def test_commute_times_none_when_not_set():
    """Listing without commute_times should return None."""
    db = ListingDatabase(":memory:")

    listing = {
        "listing_id": "test_no_commute",
        "url": "https://example.com/no-commute",
        "address": "456 Test Ave",
        "city": "San Diego",
        "price": 1500,
    }

    db.insert_listing(listing)
    result = db.get_listing_by_id("test_no_commute")

    assert result is not None
    assert result.get("commute_times") is None


def test_commute_times_update():
    """Commute times should be updateable."""
    db = ListingDatabase(":memory:")

    listing = {
        "listing_id": "test_update_commute",
        "url": "https://example.com/update",
        "address": "789 Test Blvd",
        "city": "San Diego",
        "price": 1800,
        "commute_times": {"work": {"minutes": 30, "miles": 15.0}},
    }

    db.insert_listing(listing)

    # Update with new commute times
    update = {
        "listing_id": "test_update_commute",
        "commute_times": {
            "work": {"minutes": 25, "miles": 12.0},
            "family": {"minutes": 45, "miles": 30.0},
        },
    }
    db.insert_listing(update)

    result = db.get_listing_by_id("test_update_commute")
    assert result["commute_times"]["work"]["minutes"] == 25
    assert result["commute_times"]["family"]["minutes"] == 45
