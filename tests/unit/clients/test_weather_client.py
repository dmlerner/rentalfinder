"""Unit tests for WeatherClient."""

import json
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from src.clients.weather_client import WeatherClient


class TestWeatherClient:
    """Test WeatherClient functionality."""

    @pytest.fixture
    def temp_cache_dir(self):
        """Create a temporary cache directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            yield tmpdir

    @pytest.fixture
    def client(self, temp_cache_dir):
        """Create a WeatherClient with temporary cache."""
        return WeatherClient(cache_dir=temp_cache_dir, requests_per_second=10)

    def test_initialization(self, temp_cache_dir):
        """Test client initialization."""
        client = WeatherClient(cache_dir=temp_cache_dir, requests_per_second=2)

        assert client.cache_dir == Path(temp_cache_dir)
        assert client.cache_dir.exists()
        assert client.base_url == "https://archive-api.open-meteo.com/v1/archive"
        assert client.min_delay == 0.5  # 1/2 = 0.5
        assert client.last_request_time == 0

    def test_cache_dir_creation(self):
        """Test that cache directory is created if it doesn't exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / "cache"
            client = WeatherClient(cache_dir=str(cache_path))
            assert cache_path.exists()

    @patch("src.clients.weather_client.requests.get")
    def test_successful_api_call(self, mock_get, client):
        """Test successful weather data retrieval."""
        # Mock API response
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "daily": {
                "time": ["2020-01-15", "2020-02-15", "2020-03-15"],
                "temperature_2m_max": [70.0, 75.0, 80.0],
                "temperature_2m_min": [50.0, 55.0, 60.0],
                "precipitation_sum": [0.5, 0.02, 0.0],
            }
        }
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611, zip_code="92101")

        # Verify API was called with correct parameters
        mock_get.assert_called_once()
        call_kwargs = mock_get.call_args[1]
        assert call_kwargs["params"]["latitude"] == 32.7157
        assert call_kwargs["params"]["longitude"] == -117.1611
        assert call_kwargs["params"]["temperature_unit"] == "fahrenheit"
        assert call_kwargs["params"]["precipitation_unit"] == "inch"
        assert call_kwargs["timeout"] == 30

        # Verify result structure
        assert result is not None
        assert "monthly_avg_high" in result
        assert "monthly_avg_low" in result
        assert "monthly_precipitation" in result
        assert "annual_avg_high" in result
        assert "annual_avg_low" in result
        assert "annual_precipitation" in result
        assert "rainy_days_per_year" in result
        assert "zip_code" in result
        assert result["zip_code"] == "92101"

        # Verify monthly arrays have 12 elements
        assert len(result["monthly_avg_high"]) == 12
        assert len(result["monthly_avg_low"]) == 12
        assert len(result["monthly_precipitation"]) == 12

    @patch("src.clients.weather_client.requests.get")
    def test_api_error_response(self, mock_get, client):
        """Test handling of API error responses."""
        mock_response = Mock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611)

        assert result is None

    @patch("src.clients.weather_client.requests.get")
    def test_missing_daily_data(self, mock_get, client):
        """Test handling of response without daily data."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"error": "No data"}
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611)

        assert result is None

    @patch("src.clients.weather_client.requests.get")
    def test_request_exception(self, mock_get, client):
        """Test handling of request exceptions."""
        import requests

        mock_get.side_effect = requests.exceptions.RequestException("Network error")

        result = client.get_climate_data(lat=32.7157, lon=-117.1611)

        assert result is None

    def test_cache_hit(self, client, temp_cache_dir):
        """Test that cached data is returned without API call."""
        # Create cached data
        cache_key = "92101"
        cached_data = {
            "monthly_avg_high": [70.0] * 12,
            "monthly_avg_low": [50.0] * 12,
            "monthly_precipitation": [1.0] * 12,
            "annual_avg_high": 70.0,
            "annual_avg_low": 50.0,
            "annual_precipitation": 12.0,
            "rainy_days_per_year": 50,
            "zip_code": "92101",
        }

        cache_file = Path(temp_cache_dir) / f"{cache_key}.json"
        with open(cache_file, "w") as f:
            json.dump(cached_data, f)

        # Mock should not be called due to cache hit
        with patch("src.clients.weather_client.requests.get") as mock_get:
            result = client.get_climate_data(
                lat=32.7157, lon=-117.1611, zip_code="92101"
            )

            mock_get.assert_not_called()
            assert result == cached_data

    @patch("src.clients.weather_client.requests.get")
    def test_cache_write(self, mock_get, client, temp_cache_dir):
        """Test that fetched data is written to cache."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "daily": {
                "time": ["2020-01-15"],
                "temperature_2m_max": [70.0],
                "temperature_2m_min": [50.0],
                "precipitation_sum": [0.5],
            }
        }
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611, zip_code="92101")

        # Verify cache file was created
        cache_file = Path(temp_cache_dir) / "92101.json"
        assert cache_file.exists()

        # Verify cached data matches result
        with open(cache_file) as f:
            cached = json.load(f)
        assert cached == result

    def test_cache_key_with_zip(self, client):
        """Test cache key generation with zip code."""
        # Just test the cache key logic by checking what gets written
        with patch("src.clients.weather_client.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "daily": {
                    "time": ["2020-01-15"],
                    "temperature_2m_max": [70.0],
                    "temperature_2m_min": [50.0],
                    "precipitation_sum": [0.0],
                }
            }
            mock_get.return_value = mock_response

            client.get_climate_data(lat=32.7157, lon=-117.1611, zip_code="92101")

            # Cache file should use zip code as key
            cache_file = client.cache_dir / "92101.json"
            assert cache_file.exists()

    def test_cache_key_without_zip(self, client):
        """Test cache key generation without zip code."""
        with patch("src.clients.weather_client.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "daily": {
                    "time": ["2020-01-15"],
                    "temperature_2m_max": [70.0],
                    "temperature_2m_min": [50.0],
                    "precipitation_sum": [0.0],
                }
            }
            mock_get.return_value = mock_response

            client.get_climate_data(lat=32.7157, lon=-117.1611)

            # Cache file should use lat,lon as key
            cache_file = client.cache_dir / "32.7157,-117.1611.json"
            assert cache_file.exists()

    @patch("src.clients.weather_client.requests.get")
    def test_rainy_days_calculation(self, mock_get, client):
        """Test rainy days counting (>0.01 inch threshold)."""
        mock_response = Mock()
        mock_response.status_code = 200
        # 5 years * 365 days, with 100 rainy days total
        dates = [f"2020-01-{i:02d}" for i in range(1, 21)]  # 20 days for simplicity
        precip = [0.02] * 10 + [0.0] * 10  # 10 rainy days

        mock_response.json.return_value = {
            "daily": {
                "time": dates,
                "temperature_2m_max": [70.0] * 20,
                "temperature_2m_min": [50.0] * 20,
                "precipitation_sum": precip,
            }
        }
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611)

        # 10 rainy days over 5 years = 2 per year
        assert result["rainy_days_per_year"] == 2.0

    @patch("src.clients.weather_client.requests.get")
    def test_rate_limiting(self, mock_get, client):
        """Test rate limiting between requests."""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "daily": {
                "time": ["2020-01-15"],
                "temperature_2m_max": [70.0],
                "temperature_2m_min": [50.0],
                "precipitation_sum": [0.0],
            }
        }
        mock_get.return_value = mock_response

        # Set a custom rate limit for testing
        import time

        client.requests_per_second = 10  # 10 requests per second
        client.min_delay = 0.1

        start_time = time.time()
        client.get_climate_data(lat=32.7157, lon=-117.1611, zip_code="92101")
        client.get_climate_data(lat=32.8157, lon=-117.2611, zip_code="92102")
        elapsed = time.time() - start_time

        # Second request should be delayed by min_delay
        assert elapsed >= 0.1

    def test_corrupted_cache_file(self, client, temp_cache_dir):
        """Test handling of corrupted cache files."""
        # Create corrupted cache file
        cache_file = Path(temp_cache_dir) / "92101.json"
        with open(cache_file, "w") as f:
            f.write("corrupted json{{{")

        with patch("src.clients.weather_client.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "daily": {
                    "time": ["2020-01-15"],
                    "temperature_2m_max": [70.0],
                    "temperature_2m_min": [50.0],
                    "precipitation_sum": [0.0],
                }
            }
            mock_get.return_value = mock_response

            # Should fall back to API call
            result = client.get_climate_data(
                lat=32.7157, lon=-117.1611, zip_code="92101"
            )

            assert result is not None
            mock_get.assert_called_once()

    @patch("src.clients.weather_client.requests.get")
    def test_monthly_aggregation(self, mock_get, client):
        """Test that data is properly aggregated by month."""
        mock_response = Mock()
        mock_response.status_code = 200
        # Create data for January and February
        mock_response.json.return_value = {
            "daily": {
                "time": ["2020-01-15", "2020-01-16", "2020-02-15"],
                "temperature_2m_max": [70.0, 72.0, 75.0],  # Jan avg: 71, Feb: 75
                "temperature_2m_min": [50.0, 52.0, 55.0],  # Jan avg: 51, Feb: 55
                "precipitation_sum": [1.0, 0.5, 2.0],
            }
        }
        mock_get.return_value = mock_response

        result = client.get_climate_data(lat=32.7157, lon=-117.1611)

        # Check January averages (index 0)
        assert result["monthly_avg_high"][0] == 71.0  # (70 + 72) / 2
        assert result["monthly_avg_low"][0] == 51.0  # (50 + 52) / 2

        # Check February averages (index 1)
        assert result["monthly_avg_high"][1] == 75.0
        assert result["monthly_avg_low"][1] == 55.0
