"""Mocked integration tests for HowLoud API."""

import pytest
import responses

from src.clients.howloud_client import HowLoudClient


@pytest.mark.integration_mocked
class TestMockedHowLoud:
    """Mocked integration tests for HowLoud API."""

    @responses.activate
    def test_get_score_success(self):
        """Test successful noise score retrieval with mocked API."""
        # Mock API response
        responses.add(
            responses.GET,
            "https://api.howloud.com/address",
            json={"soundscore": 75, "traffic": 60},
            status=200,
        )

        client = HowLoudClient("test-api-key")
        result = client.get_score("123 Test St", "San Diego", "CA")

        assert result is not None
        assert result["noise_score"] == 75
        assert result["noise_level"] == "moderate"
        assert result["traffic_score"] == 60

    @responses.activate
    def test_get_score_not_found(self):
        """Test handling of address not found (404)."""
        responses.add(responses.GET, "https://api.howloud.com/address", status=404)

        client = HowLoudClient("test-api-key")
        result = client.get_score("Nonexistent Address", "Nowhere", "XX")

        assert result is None

    @responses.activate
    def test_get_score_forbidden(self):
        """Test handling of invalid API key (403)."""
        responses.add(responses.GET, "https://api.howloud.com/address", status=403)

        client = HowLoudClient("invalid-key")
        result = client.get_score("123 Test St", "City", "ST")

        assert result is None

    @responses.activate
    def test_get_score_by_coordinates(self):
        """Test coordinate-based lookup with mocked v2 API."""
        responses.add(
            responses.GET,
            "https://api.howloud.com/v2/score",
            json={
                "status": "OK",
                "result": [
                    {
                        "score": 82,
                        "traffic": 45,
                        "scoretext": "Quiet",
                        "traffictext": "Active",
                    }
                ],
            },
            status=200,
        )

        client = HowLoudClient("test-api-key", use_cache=False)
        result = client.get_score_by_coordinates(32.7157, -117.1611)

        assert result is not None
        assert result["noise_score"] == 82
        assert result["noise_level"] == "quiet"
        assert result["traffic_score"] == 45

    @responses.activate
    def test_noise_level_boundaries(self):
        """Test noise level classification at boundaries."""
        test_cases = [
            (95, "very quiet"),
            (90, "very quiet"),
            (89, "quiet"),
            (80, "quiet"),
            (79, "moderate"),
            (70, "moderate"),
            (69, "noisy"),
            (60, "noisy"),
            (59, "very noisy"),
            (50, "very noisy"),
        ]

        for score, expected_level in test_cases:
            responses.add(
                responses.GET,
                "https://api.howloud.com/address",
                json={"soundscore": score},
                status=200,
            )

        client = HowLoudClient("test-api-key")

        for score, expected_level in test_cases:
            result = client.get_score("Test", "Test", "CA")
            assert result["noise_level"] == expected_level, (
                f"Score {score} should be {expected_level}"
            )

    @responses.activate
    def test_api_error_handling(self):
        """Test handling of API errors."""
        # Simulate server error
        responses.add(responses.GET, "https://api.howloud.com/address", status=500)

        client = HowLoudClient("test-api-key")
        result = client.get_score("123 Test St", "City", "ST")

        # Should handle gracefully and return None
        assert result is None

    @responses.activate
    def test_api_key_in_header(self):
        """Test that API key is sent in correct header."""
        responses.add(
            responses.GET,
            "https://api.howloud.com/address",
            json={"soundscore": 75},
            status=200,
        )

        client = HowLoudClient("my-special-key")
        client.get_score("Test St", "City", "ST")

        # Verify the request had the correct header
        assert len(responses.calls) == 1
        assert responses.calls[0].request.headers["x-api-key"] == "my-special-key"

    @responses.activate
    def test_empty_response_handling(self):
        """Test handling of empty/invalid response."""
        # Response without soundscore field
        responses.add(
            responses.GET, "https://api.howloud.com/address", json={}, status=200
        )

        client = HowLoudClient("test-api-key")
        result = client.get_score("Test", "Test", "CA")

        assert result is None
