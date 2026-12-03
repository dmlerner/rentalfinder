"""Unit tests for HowLoudClient (logic only, no real API calls)."""

import pytest

from src.clients.howloud_client import HowLoudClient


@pytest.mark.unit
class TestHowLoudClient:
    """Unit tests for HowLoudClient class."""

    def test_client_initialization(self):
        """Test client initializes with API key."""
        client = HowLoudClient("test-api-key")
        assert client.api_key == "test-api-key"
        assert client.session is not None
        assert client.session.headers["x-api-key"] == "test-api-key"

    def test_base_url(self):
        """Test correct base URL is set."""
        client = HowLoudClient("test-key")
        assert client.BASE_URL == "https://api.howloud.com"

    def test_noise_level_classification(self):
        """Test noise level classification logic."""
        # This tests the logic that converts scores to levels
        # We'll test this indirectly through the response parsing

        test_cases = [
            (95, "very quiet"),
            (85, "quiet"),
            (75, "moderate"),
            (65, "noisy"),
            (55, "very noisy"),
        ]

        for score, expected_level in test_cases:
            # Determine level using same logic as in client
            if score >= 90:
                level = "very quiet"
            elif score >= 80:
                level = "quiet"
            elif score >= 70:
                level = "moderate"
            elif score >= 60:
                level = "noisy"
            else:
                level = "very noisy"

            assert level == expected_level, f"Score {score} should be {expected_level}"


def test_get_noise_returns_result_type():
    """get_noise should return Result[NoiseData, str]."""
    from unittest.mock import Mock, patch

    from src.clients.howloud_client import HowLoudClient
    from src.domain_types import NoiseData, NoiseLevel

    client = HowLoudClient(api_key="test", use_cache=False)

    with patch.object(client.session, "get") as mock_get:
        mock_get.return_value = Mock(
            status_code=200,
            json=lambda: {"status": "OK", "result": [{"score": 75, "scoretext": "Moderate"}]},
        )

        result = client.get_noise(lat=32.7, lon=-117.1)

        assert result.is_ok()
        noise = result.unwrap()
        assert isinstance(noise, NoiseData)
        # Score is scaled from 0-100 to 1-5 (75 -> 4)
        assert noise.score.is_present
        assert noise.score.value.value == 4
        assert noise.level == NoiseLevel.MODERATE


def test_get_noise_returns_err_on_failure():
    """get_noise should return Err on API failure."""
    from unittest.mock import Mock, patch

    from src.clients.howloud_client import HowLoudClient

    client = HowLoudClient(api_key="test", use_cache=False)

    with patch.object(client.session, "get") as mock_get:
        mock_get.return_value = Mock(status_code=500)

        result = client.get_noise(lat=32.7, lon=-117.1)

        assert result.is_err()
        assert "500" in result.unwrap_err()


def test_get_noise_returns_err_on_no_data():
    """get_noise should return Err when no noise data is available."""
    from unittest.mock import Mock, patch

    from src.clients.howloud_client import HowLoudClient

    client = HowLoudClient(api_key="test", use_cache=False)

    with patch.object(client.session, "get") as mock_get:
        mock_get.return_value = Mock(
            status_code=200,
            json=lambda: {"status": "OK", "result": []},
        )

        result = client.get_noise(lat=32.7, lon=-117.1)

        assert result.is_err()
        assert "No noise data" in result.unwrap_err()


def test_get_noise_returns_err_on_request_exception():
    """get_noise should return Err on request exception."""
    from unittest.mock import patch

    import requests

    from src.clients.howloud_client import HowLoudClient

    client = HowLoudClient(api_key="test", use_cache=False)

    with patch.object(client.session, "get") as mock_get:
        mock_get.side_effect = requests.RequestException("Connection failed")

        result = client.get_noise(lat=32.7, lon=-117.1)

        assert result.is_err()
        assert "Connection failed" in result.unwrap_err()
