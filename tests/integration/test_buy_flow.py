"""Integration test for buy flow.

This test actually calls the Apify API (with strict budget limits).
Run with: pytest tests/integration/test_buy_flow.py -v -m integration

Skipped by default to avoid API costs. Use --run-integration to execute.
"""

import os

import pytest

# Skip by default unless explicitly requested
pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_INTEGRATION_TESTS") != "1",
    reason="Set RUN_INTEGRATION_TESTS=1 to run integration tests (costs money)"
)


class TestBuyFlow:
    """Integration tests for buy mode."""

    @pytest.mark.integration
    def test_scrape_for_sale_listings(self, temp_db):
        """Should scrape for-sale listings with listing_mode='buy'."""
        from src.scrapers.zillow.search import (
            scrape_zillow_by_zip,
            reset_session_spend,
            get_session_spend,
        )

        reset_session_spend()

        # Scrape just 5 listings to minimize cost
        results = scrape_zillow_by_zip(
            zip_code="80001",  # Oakdale
            for_rent=False,
            max_items=5,
            max_spend=0.30,
            use_cache=True,
            force_refresh=True,
            priceMin=400000,
            priceMax=600000,
        )

        # Verify we got results
        assert len(results) > 0, "Should get at least one for-sale listing"

        # Verify listing_mode is set
        for listing in results:
            assert listing.get("listing_mode") == "buy", f"Expected buy mode, got {listing.get('listing_mode')}"

        # Verify price is in expected range (purchase price, not rent)
        for listing in results:
            price = listing.get("price", 0)
            assert price >= 100000, f"Purchase price should be > $100k, got ${price}"

        print(f"Spent ${get_session_spend():.2f}")
