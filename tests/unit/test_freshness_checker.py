# tests/unit/test_freshness_checker.py
from unittest.mock import Mock, patch

from src.freshness_checker import FreshnessResult, check_craigslist_freshness


class TestFreshnessChecker:
    def test_active_listing_returns_active(self):
        """A 200 response with valid content means listing is active."""
        with patch("src.freshness_checker.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.text = "<html><body>Some listing content</body></html>"
            mock_get.return_value = mock_response

            result = check_craigslist_freshness(
                "https://sandiego.craigslist.org/esd/apa/d/test/123.html"
            )

            assert result == FreshnessResult.ACTIVE

    def test_404_returns_expired(self):
        """A 404 response means listing is expired."""
        with patch("src.freshness_checker.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 404
            mock_get.return_value = mock_response

            result = check_craigslist_freshness(
                "https://sandiego.craigslist.org/esd/apa/d/test/123.html"
            )

            assert result == FreshnessResult.EXPIRED

    def test_deleted_page_content_returns_expired(self):
        """Craigslist 'this posting has been deleted' page returns expired."""
        with patch("src.freshness_checker.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.text = (
                "<html><body>This posting has been deleted by its author</body></html>"
            )
            mock_get.return_value = mock_response

            result = check_craigslist_freshness(
                "https://sandiego.craigslist.org/esd/apa/d/test/123.html"
            )

            assert result == FreshnessResult.EXPIRED

    def test_flagged_page_content_returns_expired(self):
        """Craigslist 'this posting has been flagged' page returns expired."""
        with patch("src.freshness_checker.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.text = (
                "<html><body>This posting has been flagged for removal</body></html>"
            )
            mock_get.return_value = mock_response

            result = check_craigslist_freshness(
                "https://sandiego.craigslist.org/esd/apa/d/test/123.html"
            )

            assert result == FreshnessResult.EXPIRED

    def test_non_craigslist_url_returns_unknown(self):
        """Non-Craigslist URLs return unknown (we can't verify)."""
        result = check_craigslist_freshness("https://apartments.com/listing/123")
        assert result == FreshnessResult.UNKNOWN

    def test_request_error_returns_unknown(self):
        """Network errors return unknown (not expired)."""
        with patch("src.freshness_checker.requests.get") as mock_get:
            mock_get.side_effect = Exception("Network error")

            result = check_craigslist_freshness(
                "https://sandiego.craigslist.org/esd/apa/d/test/123.html"
            )

            assert result == FreshnessResult.UNKNOWN
