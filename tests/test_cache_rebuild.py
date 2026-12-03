"""Tests for cache rebuild functionality."""

from datetime import date, datetime
from unittest.mock import MagicMock

from src.cache.rebuild import (
    _prepare_listing_for_cache,
    rebuild_cache_from_db,
    verify_cache_integrity,
)


class TestPrepareListingForCache:
    """Tests for _prepare_listing_for_cache."""

    def test_converts_date_to_isoformat(self):
        listing = {"first_seen_date": date(2024, 1, 15)}
        result = _prepare_listing_for_cache(listing)
        assert result["first_seen_date"] == "2024-01-15"

    def test_converts_datetime_to_isoformat(self):
        listing = {"updated_at": datetime(2024, 1, 15, 10, 30, 0)}
        result = _prepare_listing_for_cache(listing)
        assert result["updated_at"] == "2024-01-15T10:30:00"

    def test_preserves_strings(self):
        listing = {"address": "123 Main St", "city": "San Diego"}
        result = _prepare_listing_for_cache(listing)
        assert result["address"] == "123 Main St"
        assert result["city"] == "San Diego"

    def test_preserves_numbers(self):
        listing = {"price": 1500, "sqft": 800.5}
        result = _prepare_listing_for_cache(listing)
        assert result["price"] == 1500
        assert result["sqft"] == 800.5

    def test_preserves_none(self):
        listing = {"description": None}
        result = _prepare_listing_for_cache(listing)
        assert result["description"] is None


class TestRebuildCacheFromDb:
    """Tests for rebuild_cache_from_db."""

    def test_caches_listing_with_description(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "description": "Nice place"}
        ]
        mock_cache = MagicMock()

        stats = rebuild_cache_from_db(db=mock_db, cache=mock_cache, verbose=False)

        assert stats["cached"] == 1
        assert stats["skipped"] == 0
        mock_cache.set_listing.assert_called_once()

    def test_caches_listing_with_gallery(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "image_urls": "url1,url2,url3"}
        ]
        mock_cache = MagicMock()

        stats = rebuild_cache_from_db(db=mock_db, cache=mock_cache, verbose=False)

        assert stats["cached"] == 1
        assert stats["skipped"] == 0

    def test_skips_listing_without_details_when_only_detailed(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "image_urls": "single_url"}
        ]
        mock_cache = MagicMock()

        stats = rebuild_cache_from_db(
            db=mock_db, cache=mock_cache, only_detailed=True, verbose=False
        )

        assert stats["cached"] == 0
        assert stats["skipped"] == 1
        mock_cache.set_listing.assert_not_called()

    def test_caches_all_when_only_detailed_false(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "image_urls": "single_url"}
        ]
        mock_cache = MagicMock()

        stats = rebuild_cache_from_db(
            db=mock_db, cache=mock_cache, only_detailed=False, verbose=False
        )

        assert stats["cached"] == 1
        assert stats["skipped"] == 0

    def test_handles_date_fields(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {
                "address": "123 Main",
                "city": "San Diego",
                "description": "Nice",
                "first_seen_date": date(2024, 1, 15),
            }
        ]
        mock_cache = MagicMock()

        stats = rebuild_cache_from_db(db=mock_db, cache=mock_cache, verbose=False)

        assert stats["cached"] == 1
        # Verify the date was converted
        call_args = mock_cache.set_listing.call_args[0][0]
        assert call_args["first_seen_date"] == "2024-01-15"


class TestVerifyCacheIntegrity:
    """Tests for verify_cache_integrity."""

    def test_ok_when_cache_matches_db(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "description": "Nice"}
        ]
        mock_cache = MagicMock()
        mock_cache.get_all_listings.return_value = [
            {"address": "123 Main", "city": "San Diego", "description": "Nice"}
        ]

        results = verify_cache_integrity(db=mock_db, cache=mock_cache)

        assert results["ok"] is True
        assert results["db_detailed"] == 1
        assert results["cache_total"] == 1
        assert len(results["missing_from_cache"]) == 0

    def test_not_ok_when_detailed_missing_from_cache(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {
                "address": "123 Main",
                "city": "San Diego",
                "description": "Nice",
                "url": "http://test",
            }
        ]
        mock_cache = MagicMock()
        mock_cache.get_all_listings.return_value = []

        results = verify_cache_integrity(db=mock_db, cache=mock_cache)

        assert results["ok"] is False
        assert len(results["missing_from_cache"]) == 1

    def test_ignores_non_detailed_listings(self):
        mock_db = MagicMock()
        mock_db.get_listings.return_value = [
            {
                "address": "123 Main",
                "city": "San Diego",
                "image_urls": "single",
            }  # Not detailed
        ]
        mock_cache = MagicMock()
        mock_cache.get_all_listings.return_value = []

        results = verify_cache_integrity(db=mock_db, cache=mock_cache)

        assert results["ok"] is True  # OK because no detailed listings missing
        assert results["db_detailed"] == 0
