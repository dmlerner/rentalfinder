"""Integration tests for database with realistic data."""

import os
import tempfile

import pytest

from src.database import ListingDatabase


@pytest.fixture
def db_with_realistic_data():
    """Create a database with realistic listing data."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = ListingDatabase(path)

    # Insert realistic test data
    listings = [
        {
            "listing_id": "real1",
            "source": "apartments.com",
            "title": "Luxury Downtown Loft",
            "address": "123 Broadway",
            "city": "San Diego",
            "state": "CA",
            "zip_code": "92101",
            "price": 3500.0,
            "bedrooms": 2.0,
            "bathrooms": 2.0,
            "sqft": 1200,
            "url": "https://example.com/1",
            "noise_score": 65,
            "noise_level": "noisy",
        },
        {
            "listing_id": "real2",
            "source": "apartments.com",
            "title": "Quiet Suburban Home",
            "address": "456 Elm St",
            "city": "San Diego",
            "state": "CA",
            "price": 2800.0,
            "bedrooms": 3.0,
            "bathrooms": 2.5,
            "sqft": 1800,
            "url": "https://example.com/2",
            "noise_score": 85,
            "noise_level": "quiet",
        },
        {
            "listing_id": "real3",
            "source": "apartments.com",
            "title": "Studio Apartment",
            "address": "789 Market St",
            "city": "San Diego",
            "state": "CA",
            "price": 1500.0,
            "bedrooms": 0.0,  # Studio
            "bathrooms": 1.0,
            "sqft": 600,
            "url": "https://example.com/3",
        },
    ]

    for listing in listings:
        db.insert_listing(listing)

    yield db

    db.close()
    os.unlink(path)


@pytest.mark.integration
class TestDatabaseIntegration:
    """Integration tests for database with realistic scenarios."""

    def test_query_by_price_range(self, db_with_realistic_data):
        """Test querying listings within price range."""
        listings = db_with_realistic_data.get_listings(min_price=2000, max_price=3000)

        assert len(listings) == 1
        assert listings[0]["title"] == "Quiet Suburban Home"

    def test_query_by_city(self, db_with_realistic_data):
        """Test querying listings by city."""
        listings = db_with_realistic_data.get_listings(city="San Diego")

        assert len(listings) == 3
        for listing in listings:
            assert listing["city"] == "San Diego"

    def test_statistics_calculation(self, db_with_realistic_data):
        """Test database statistics calculation."""
        stats = db_with_realistic_data.get_stats()

        assert stats["total"] == 3
        assert stats["avg_price"] == pytest.approx(2600.0, rel=0.01)
        assert stats["min_price"] == 1500.0
        assert stats["max_price"] == 3500.0

    def test_update_workflow(self, db_with_realistic_data):
        """Test realistic update workflow (re-scraping)."""
        # Simulate re-scraping the same listing with updated price
        updated_listing = {
            "listing_id": "real1",
            "source": "apartments.com",
            "title": "Luxury Downtown Loft",
            "price": 3600.0,  # Price increased
        }

        is_new = db_with_realistic_data.insert_listing(updated_listing)

        assert is_new is False  # Should be an update

        listings = db_with_realistic_data.get_listings()
        updated = [l for l in listings if l["listing_id"] == "real1"][0]
        assert updated["price"] == 3600.0

    def test_mixed_data_types(self, db_with_realistic_data):
        """Test handling of listings with missing data."""
        listings = db_with_realistic_data.get_listings()

        # real3 has no noise score
        real3 = [l for l in listings if l["listing_id"] == "real3"][0]
        assert real3["noise_score"] is None
        assert real3["noise_level"] is None
