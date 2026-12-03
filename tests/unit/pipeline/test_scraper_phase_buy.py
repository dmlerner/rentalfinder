"""Test scraper_phase supports buy/sold mode."""
from unittest.mock import patch

from src.pipeline.scraper_phase import scrape_all_sources


def test_scrape_all_sources_passes_for_rent_false_as_buy_mode():
    """Legacy for_rent=False kwarg must propagate as listing_mode='buy' and drop the rental priceMin."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["San Diego"],
            max_price=800000,
            zip_codes=["92101"],
            for_rent=False,
        )
        call_kwargs = mock_scrape.call_args[1]
        assert call_kwargs["listing_mode"] == "buy"
        assert call_kwargs.get("priceMin", 0) != 800


def test_scrape_all_sources_defaults_to_rent():
    """Default (no for_rent / listing_mode) must result in listing_mode='rent'."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["Oakdale"],
            max_price=2500,
            zip_codes=["80001"],
        )
        call_kwargs = mock_scrape.call_args[1]
        assert call_kwargs["listing_mode"] == "rent"


def test_scrape_all_sources_passes_listing_mode_sold():
    """Passing listing_mode='sold' must flow to the inner scraper with priceMin=0."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["Carmel Valley"],
            max_price=3000000,
            zip_codes=["92130"],
            listing_mode="sold",
        )
        call_kwargs = mock_scrape.call_args[1]
        assert call_kwargs["listing_mode"] == "sold"
        # Sold should NOT carry the $800 rent floor.
        assert call_kwargs.get("priceMin", 0) != 800


def test_sold_pass_threads_max_sold_date_through_default_3m():
    """Sold mode without an explicit sold_lookback defaults to maxSoldDate='3m'."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["Carmel Valley"],
            max_price=3000000,
            zip_codes=["92130"],
            listing_mode="sold",
        )
        call_kwargs = mock_scrape.call_args[1]
        assert call_kwargs["maxSoldDate"] == "3m"


def test_sold_pass_honors_explicit_sold_lookback():
    """When sold_lookback is provided, it's passed as maxSoldDate."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["Carmel Valley"],
            max_price=3000000,
            zip_codes=["92130"],
            listing_mode="sold",
            sold_lookback="6m",
        )
        call_kwargs = mock_scrape.call_args[1]
        assert call_kwargs["maxSoldDate"] == "6m"


def test_buy_mode_never_passes_max_sold_date():
    """Non-sold modes must NOT include maxSoldDate (the backend would reject it)."""
    with patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_scrape:
        mock_scrape.return_value = []
        scrape_all_sources(
            target_cities=["Oakdale"],
            max_price=2500,
            zip_codes=["80001"],
            listing_mode="rent",
            sold_lookback="6m",  # provided but irrelevant
        )
        call_kwargs = mock_scrape.call_args[1]
        assert "maxSoldDate" not in call_kwargs
