# tests/unit/test_scraper_phase.py
"""Unit tests for the scraper phase module."""

from unittest.mock import patch


class TestScrapeAllSources:
    """Tests for scrape_all_sources function.

    Note: scrape_all_sources now only uses Zillow (via Apify).
    """

    def test_scrape_all_sources_dedupes_by_url(self):
        """Should dedupe listings with same URL."""
        from src.pipeline.scraper_phase import scrape_all_sources

        with patch("src.pipeline.scraper_phase._scrape_zillow") as mock_zil:
            # Return two listings with same URL
            mock_zil.return_value = (
                [
                    {
                        "listing_id": "1",
                        "source": "zillow",
                        "url": "http://same.com",
                        "title": "T1",
                        "price": 1500,
                    },
                    {
                        "listing_id": "2",
                        "source": "zillow",
                        "url": "http://same.com",
                        "title": "T2",
                        "price": 1600,
                    },
                ],
                [],
            )

            listings, errors = scrape_all_sources(["Oakdale"], 2500, zip_codes=["80001"])

            assert len(listings) == 1  # Deduped by URL

    def test_scrape_all_sources_keeps_unique_urls(self):
        """Should keep listings with different URLs."""
        from src.pipeline.scraper_phase import scrape_all_sources

        with patch("src.pipeline.scraper_phase._scrape_zillow") as mock_zil:
            mock_zil.return_value = (
                [
                    {
                        "listing_id": "1",
                        "source": "zillow",
                        "url": "http://zillow.com/1",
                        "title": "T1",
                        "price": 1500,
                    },
                    {
                        "listing_id": "2",
                        "source": "zillow",
                        "url": "http://zillow.com/2",
                        "title": "T2",
                        "price": 1600,
                    },
                ],
                [],
            )

            listings, errors = scrape_all_sources(["Oakdale"], 2500, zip_codes=["80001"])

            assert len(listings) == 2  # Both kept (unique URLs)

    def test_scrape_all_sources_handles_zillow_error(self):
        """Should capture error if Zillow fails."""
        from src.pipeline.scraper_phase import scrape_all_sources

        with patch("src.pipeline.scraper_phase._scrape_zillow") as mock_zil:
            mock_zil.return_value = (
                [],
                ["Zillow Apify error for 80001: Scraping failed"],
            )

            listings, errors = scrape_all_sources(["Oakdale"], 2500, zip_codes=["80001"])

            assert len(listings) == 0
            assert len(errors) == 1
            assert "80001" in errors[0]

    def test_scrape_all_sources_filters_null_urls(self):
        """Should skip listings without URLs."""
        from src.pipeline.scraper_phase import scrape_all_sources

        with patch("src.pipeline.scraper_phase._scrape_zillow") as mock_zil:
            mock_zil.return_value = (
                [
                    {
                        "listing_id": "1",
                        "url": "http://valid.com",
                        "title": "Valid",
                        "price": 1500,
                    },
                    {"listing_id": "2", "url": None, "title": "No URL", "price": 1600},
                    {"listing_id": "3", "title": "Missing URL field", "price": 1700},
                ],
                [],
            )

            listings, errors = scrape_all_sources(["Oakdale"], 2500, zip_codes=["80001"])

            # Should only keep listing with valid URL
            assert len(listings) == 1
            assert listings[0]["url"] == "http://valid.com"

    def test_scrape_all_sources_fails_fast_when_zip_codes_missing(self):
        """Hard-fail policy: missing zip_codes raises ValueError, no silent default."""
        import pytest
        from src.pipeline.scraper_phase import scrape_all_sources

        with pytest.raises(ValueError, match="zip_codes"):
            scrape_all_sources(["Oakdale"], 2500)

    def test_scrape_all_sources_fails_fast_when_zip_codes_empty_list(self):
        import pytest
        from src.pipeline.scraper_phase import scrape_all_sources

        with pytest.raises(ValueError, match="zip_codes"):
            scrape_all_sources(["Oakdale"], 2500, zip_codes=[])

    def test_scrape_all_sources_uses_custom_zip_codes(self):
        """Should use provided zip_codes when given."""
        from src.pipeline.scraper_phase import scrape_all_sources

        with patch("src.pipeline.scraper_phase._scrape_zillow") as mock_zil:
            mock_zil.return_value = ([], [])

            custom_zips = ["80001", "80002"]
            listings, errors = scrape_all_sources(
                ["Oakdale"], 2500, zip_codes=custom_zips
            )

            # Should call _scrape_zillow with custom zip codes
            mock_zil.assert_called_once()
            call_args = mock_zil.call_args[0]
            assert call_args[0] == custom_zips


def test_scrape_zillow_uses_apify():
    """Should scrape Zillow via Apify by zip code."""
    from unittest.mock import patch

    from src.pipeline.scraper_phase import _scrape_zillow

    with (
        patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_apify,
        patch("src.scrapers.zillow.details.scrape_zillow_details", side_effect=lambda listings, **kw: listings),
    ):
        mock_apify.return_value = [
            {
                "zpid": "12345",
                "address": {"streetAddress": "456 Main St", "city": "Oakdale"},
                "price": 1900,
                "bedrooms": 2,
                "bathrooms": 1,
                "detailUrl": "https://zillow.com/12345_zpid/",
            }
        ]

        listings, errors = _scrape_zillow(["80001"], 2500)

        assert mock_apify.called
        assert len(listings) == 1
        assert listings[0]["source"] == "zillow"


def test_scrape_zillow_handles_multiple_zip_codes():
    """Should scrape all provided zip codes."""
    from unittest.mock import patch

    from src.pipeline.scraper_phase import _scrape_zillow

    with (
        patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_apify,
        patch("src.scrapers.zillow.details.scrape_zillow_details", side_effect=lambda listings, **kw: listings),
    ):
        # Return different listings for each call
        mock_apify.side_effect = [
            [{"zpid": "111", "detailUrl": "http://z.com/1", "price": 1800}],
            [{"zpid": "222", "detailUrl": "http://z.com/2", "price": 1900}],
        ]

        listings, errors = _scrape_zillow(["80001", "80002"], 2500)

        assert mock_apify.call_count == 2
        assert len(listings) == 2


def test_scrape_zillow_handles_apify_error():
    """Should capture error and continue if one zip code fails."""
    from unittest.mock import patch

    from src.pipeline.scraper_phase import _scrape_zillow

    with (
        patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_apify,
        patch("src.scrapers.zillow.details.scrape_zillow_details", side_effect=lambda listings, **kw: listings),
    ):
        # First call succeeds, second fails
        mock_apify.side_effect = [
            [{"zpid": "111", "detailUrl": "http://z.com/1", "price": 1800}],
            Exception("Apify API error"),
        ]

        listings, errors = _scrape_zillow(["80001", "80002"], 2500)

        assert len(listings) == 1
        assert len(errors) == 1
        assert "80002" in errors[0]


def test_scrape_zillow_normalizes_listings():
    """Should normalize Zillow listings to standard format."""
    from unittest.mock import patch

    from src.pipeline.scraper_phase import _scrape_zillow

    with (
        patch("src.pipeline.scraper_phase.scrape_zillow_by_zip") as mock_apify,
        patch("src.scrapers.zillow.details.scrape_zillow_details", side_effect=lambda listings, **kw: listings),
    ):
        mock_apify.return_value = [
            {
                "zpid": "12345",
                "streetAddress": "456 Main St",
                "city": "Oakdale",
                "state": "CA",
                "zipcode": "80001",
                "price": 1900,
                "bedrooms": 2,
                "bathrooms": 1,
                "detailUrl": "/homedetails/456-main-st/12345_zpid/",
            }
        ]

        listings, errors = _scrape_zillow(["80001"], 2500)

        assert len(listings) == 1
        listing = listings[0]
        assert listing["source"] == "zillow"
        assert listing["listing_id"] == "zillow_12345"
        assert listing["price"] == 1900
        # URL should be made absolute
        assert listing["url"].startswith("https://www.zillow.com")
