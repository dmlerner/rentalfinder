"""Unit tests for DistanceMatrixClient."""

import tempfile
from unittest.mock import MagicMock, Mock, patch

import pytest

from src.clients.distance_client import DistanceMatrixClient


class TestDistanceMatrixClient:
    """Test DistanceMatrixClient functionality."""

    @pytest.fixture
    def temp_cache_dir(self):
        """Create a temporary cache directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield tmpdir

    @pytest.fixture
    def client(self, temp_cache_dir):
        """Create a DistanceMatrixClient with temporary cache."""
        with patch("src.clients.distance_client.DistanceCache") as mock_cache_class:
            mock_cache = MagicMock()
            mock_cache_class.return_value = mock_cache
            client = DistanceMatrixClient(
                api_key="test_api_key", requests_per_second=10
            )
            client.cache = mock_cache
            return client

    def test_initialization(self):
        """Test client initialization."""
        with patch("src.clients.distance_client.DistanceCache"):
            client = DistanceMatrixClient(api_key="test_key", requests_per_second=50)

            assert client.api_key == "test_key"
            assert client.min_delay == 0.02  # 1/50 = 0.02
            assert client.last_request_time == 0
            assert (
                client.base_url
                == "https://routes.googleapis.com/directions/v2:computeRoutes"
            )

    @patch("src.clients.distance_client.requests.post")
    def test_successful_api_call(self, mock_post, client):
        """Test successful distance/duration retrieval."""
        # Mock cache miss
        client.cache.get.return_value = None

        # Mock API response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "routes": [
                {
                    "duration": "1200s",  # 20 minutes
                    "distanceMeters": 32186,  # ~20 miles
                }
            ]
        }
        mock_post.return_value = mock_response

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        # Verify API was called with correct parameters
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args[1]
        assert (
            call_kwargs["json"]["origin"]["location"]["latLng"]["latitude"] == 32.7157
        )
        assert (
            call_kwargs["json"]["destination"]["location"]["latLng"]["latitude"]
            == 32.8157
        )
        assert call_kwargs["json"]["travelMode"] == "DRIVE"
        assert call_kwargs["json"]["routingPreference"] == "TRAFFIC_UNAWARE"
        assert call_kwargs["headers"]["X-Goog-Api-Key"] == "test_api_key"
        assert call_kwargs["timeout"] == 10

        # Verify result structure
        assert result is not None
        assert result["duration"] == 1200
        assert result["duration_minutes"] == 20.0
        assert result["distance"] == 32186
        assert abs(result["distance_miles"] - 20.0) < 0.1

        # Verify cache was set
        client.cache.set.assert_called_once()

    @patch("src.clients.distance_client.requests.post")
    def test_cache_hit(self, mock_post, client):
        """Test that cached data is returned without API call."""
        # Mock cache hit
        cached_data = {
            "duration": 1200,
            "duration_minutes": 20.0,
            "distance": 32186,
            "distance_miles": 20.0,
        }
        client.cache.get.return_value = cached_data

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        # API should not be called
        mock_post.assert_not_called()
        assert result == cached_data

    @patch("src.clients.distance_client.requests.post")
    def test_api_error_response(self, mock_post, client):
        """Test handling of API error responses."""
        client.cache.get.return_value = None

        mock_response = Mock()
        mock_response.status_code = 400
        mock_response.text = "Bad request"
        mock_post.return_value = mock_response

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        assert result is None

    @patch("src.clients.distance_client.requests.post")
    def test_no_routes_found(self, mock_post, client):
        """Test handling of response with no routes."""
        client.cache.get.return_value = None

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"routes": []}
        mock_post.return_value = mock_response

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        assert result is None

    @patch("src.clients.distance_client.requests.post")
    def test_request_exception(self, mock_post, client):
        """Test handling of request exceptions."""
        import requests

        client.cache.get.return_value = None
        mock_post.side_effect = requests.exceptions.RequestException("Network error")

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        assert result is None

    @patch("src.clients.distance_client.requests.post")
    def test_parse_error(self, mock_post, client):
        """Test handling of malformed API responses."""
        client.cache.get.return_value = None

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "routes": [
                {
                    # Missing duration field
                    "distanceMeters": 32186
                }
            ]
        }
        mock_post.return_value = mock_response

        result = client.get_drive_time(
            origin_lat=32.7157,
            origin_lon=-117.1611,
            dest_lat=32.8157,
            dest_lon=-117.2611,
        )

        assert result is None

    @patch("src.clients.distance_client.requests.post")
    def test_rate_limiting(self, mock_post, client):
        """Test rate limiting between requests."""
        import time

        client.cache.get.return_value = None
        client.requests_per_second = 10
        client.min_delay = 0.1

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "routes": [{"duration": "1200s", "distanceMeters": 32186}]
        }
        mock_post.return_value = mock_response

        start_time = time.time()
        client.get_drive_time(32.7157, -117.1611, 32.8157, -117.2611)
        client.get_drive_time(32.7157, -117.1611, 32.9157, -117.3611)
        elapsed = time.time() - start_time

        # Second request should be delayed
        assert elapsed >= 0.1

    def test_get_cache_stats(self, client):
        """Test getting cache statistics."""
        client.cache.get_stats.return_value = {"hits": 10, "misses": 5}

        stats = client.get_cache_stats()

        assert stats == {"hits": 10, "misses": 5}
        client.cache.get_stats.assert_called_once()

    @patch("src.clients.distance_client.requests.post")
    def test_duration_parsing(self, mock_post, client):
        """Test parsing of duration string with 's' suffix."""
        client.cache.get.return_value = None

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "routes": [
                {"duration": "3600s", "distanceMeters": 80467}  # 1 hour  # ~50 miles
            ]
        }
        mock_post.return_value = mock_response

        result = client.get_drive_time(32.7157, -117.1611, 33.1157, -117.5611)

        assert result["duration"] == 3600
        assert result["duration_minutes"] == 60.0

    @patch("src.clients.distance_client.requests.post")
    def test_distance_conversion(self, mock_post, client):
        """Test meters to miles conversion."""
        client.cache.get.return_value = None

        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "routes": [{"duration": "1200s", "distanceMeters": 1609}]  # ~1 mile
        }
        mock_post.return_value = mock_response

        result = client.get_drive_time(32.7157, -117.1611, 32.7257, -117.1711)

        # 1609 meters should be approximately 1 mile (1609.34 meters per mile)
        assert abs(result["distance_miles"] - 1.0) < 0.01
