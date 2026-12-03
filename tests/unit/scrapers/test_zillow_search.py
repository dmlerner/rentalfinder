"""Tests for Zillow search functions."""

import pytest

# Import scraper_phase first to avoid circular import issues
# The zillow module has a circular import that only works if
# certain modules are imported in the right order
import src.pipeline.scraper_phase  # noqa: F401


class TestBuildZillowSearchUrl:
    """Tests for build_zillow_search_url."""

    def test_rental_url_has_for_rent_true(self):
        """Rental search should have isForRent=true."""
        from src.scrapers.zillow.search import build_zillow_search_url

        url = build_zillow_search_url("Oakdale, CA", for_rent=True)
        assert "isForRent" in url
        assert "true" in url.lower()

    def test_sale_url_has_for_rent_false(self):
        """Sale search should have isForRent=false."""
        from src.scrapers.zillow.search import build_zillow_search_url

        url = build_zillow_search_url("Oakdale, CA", for_rent=False)
        assert "isForRent" in url
        assert "false" in url.lower()

    def test_url_contains_location(self):
        """URL should contain the city."""
        from src.scrapers.zillow.search import build_zillow_search_url

        url = build_zillow_search_url("Oakdale, CA")
        assert "oakdale" in url.lower()

    def test_listing_mode_sold_uses_sold_path_and_flag(self):
        """Sold search should use the /sold/ path and set isRecentlySold."""
        from src.scrapers.zillow.search import build_zillow_search_url

        url = build_zillow_search_url("Oakdale, CA", listing_mode="sold")
        assert "/sold/" in url
        assert "isRecentlySold" in url
        assert "isForRent" not in url

    def test_listing_mode_rent_matches_for_rent_true(self):
        """listing_mode='rent' must produce the same URL as the legacy for_rent=True kwarg."""
        from src.scrapers.zillow.search import build_zillow_search_url

        assert build_zillow_search_url("Oakdale, CA", listing_mode="rent") == \
            build_zillow_search_url("Oakdale, CA", for_rent=True)

    def test_listing_mode_buy_matches_for_rent_false(self):
        """listing_mode='buy' must produce the same URL as the legacy for_rent=False kwarg."""
        from src.scrapers.zillow.search import build_zillow_search_url

        assert build_zillow_search_url("Oakdale, CA", listing_mode="buy") == \
            build_zillow_search_url("Oakdale, CA", for_rent=False)

    def test_invalid_listing_mode_rejected(self):
        from src.scrapers.zillow.search import build_zillow_search_url

        with pytest.raises(ValueError, match="invalid listing_mode"):
            build_zillow_search_url("Oakdale, CA", listing_mode="lease")

    def test_conflicting_listing_mode_and_for_rent_rejected(self):
        from src.scrapers.zillow.search import build_zillow_search_url

        with pytest.raises(ValueError, match="conflict"):
            build_zillow_search_url("Oakdale, CA", listing_mode="rent", for_rent=False)
