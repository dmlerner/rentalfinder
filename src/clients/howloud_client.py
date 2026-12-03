"""HowLoud API client for fetching noise scores for addresses."""

import logging

import requests

from src.cache.howloud_cache import HowLoudCache
from src.rate_limiter import get_rate_limiter
from src.domain_types import NoiseData, Score
from src.domain_types.result import Err, Ok, Result
from src.utils.retry import retry_with_backoff

logger = logging.getLogger(__name__)

# Rate limiter for HowLoud API (2 requests per second max)
howloud_limiter = get_rate_limiter("howloud", requests_per_second=2.0)


class HowLoudAPIError(Exception):
    """Raised when HowLoud API has persistent failures (e.g., auth issues)."""

    pass


class HowLoudClient:
    """Client for HowLoud API (v2) to get noise and traffic scores."""

    BASE_URL = "https://api.howloud.com"
    MAX_CONSECUTIVE_FAILURES = 5  # Bail after this many 403s in a row

    def __init__(self, api_key: str | None = None, use_cache: bool = True):
        """
        Initialize HowLoud client.

        Args:
            api_key: Optional API key (v2 API doesn't seem to require it)
            use_cache: Whether to use cache (default: True)
        """
        self.api_key = api_key
        self.session = requests.Session()
        if api_key:
            self.session.headers.update({"x-api-key": api_key})

        self.use_cache = use_cache
        self.cache = HowLoudCache() if use_cache else None
        self._consecutive_403s = 0

    @retry_with_backoff(
        max_retries=2, initial_delay=1.0, exceptions=(requests.RequestException,)
    )
    def get_score(
        self, address: str, city: str | None = None, state: str | None = None
    ) -> dict | None:
        """
        Get noise score for an address.

        Args:
            address: Street address
            city: City name (optional)
            state: State abbreviation (optional)

        Returns:
            Dict with noise_score, noise_level, traffic_score, or None if not found

        Note:
            This method currently uses the v1 API which may be deprecated.
            The v2 API requires coordinates. For production use, consider:
            1. Using get_score_by_coordinates() if you have lat/lon
            2. Adding a geocoding step to convert addresses to coordinates first
        """
        # Apply rate limiting
        howloud_limiter.wait_if_needed()

        # Build full address
        full_address = address
        if city:
            full_address += f", {city}"
        if state:
            full_address += f", {state}"

        try:
            # Try v1 API address endpoint (may be deprecated)
            response = self.session.get(
                f"{self.BASE_URL}/address", params={"address": full_address}, timeout=10
            )

            if response.status_code == 200:
                data = response.json()
                # V1 API returns soundscore (50-100, lower is louder)
                soundscore = data.get("soundscore")
                if soundscore:
                    # Convert to noise level description
                    if soundscore >= 90:
                        level = "very quiet"
                    elif soundscore >= 80:
                        level = "quiet"
                    elif soundscore >= 70:
                        level = "moderate"
                    elif soundscore >= 60:
                        level = "noisy"
                    else:
                        level = "very noisy"

                    return {
                        "noise_score": int(soundscore),
                        "noise_level": level,
                        "traffic_score": data.get("traffic"),
                    }
                # No soundscore in response
                return None
            elif response.status_code == 404:
                # Address not found in HowLoud database
                return None
            elif response.status_code == 403:
                # Forbidden - v1 API may be deprecated/require different auth
                logger.warning(
                    "HowLoud API: 403 Forbidden - v1 address endpoint may be deprecated. "
                    "Consider using get_score_by_coordinates() with v2 API instead"
                )
                return None
            else:
                logger.error(f"HowLoud API error: {response.status_code}")
                return None

        except requests.RequestException as e:
            logger.error(f"HowLoud API request failed: {e}")
            return None

    @retry_with_backoff(
        max_retries=2, initial_delay=1.0, exceptions=(requests.RequestException,)
    )
    def get_score_by_coordinates(
        self, latitude: float, longitude: float
    ) -> dict | None:
        """
        Get noise score by coordinates using HowLoud v2 API.

        Args:
            latitude: Latitude
            longitude: Longitude

        Returns:
            Dict with noise_score, noise_level, traffic_score, or None if not found

        Note:
            The v2 API returns scores on a 0-100 scale where higher is quieter.
        """
        # Check cache first
        if self.cache:
            cached = self.cache.get(latitude, longitude)
            if cached:
                return cached

        # Apply rate limiting
        howloud_limiter.wait_if_needed()

        try:
            response = self.session.get(
                f"{self.BASE_URL}/v2/score",
                params={"lat": latitude, "lng": longitude},
                timeout=10,
            )

            if response.status_code == 200:
                self._consecutive_403s = 0  # Reset on success
                data = response.json()
                # V2 API format: {"status": "OK", "result": [{"score": 81, "traffic": 24, ...}]}
                if data.get("status") == "OK" and data.get("result"):
                    result = data["result"][0]
                    score = result.get("score")

                    if score is not None:
                        # V2 API: 0-100 scale where higher is quieter
                        # Convert to descriptive level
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

                        result_dict = {
                            "noise_score": int(score),
                            "noise_level": level,
                            "traffic_score": result.get("traffic"),
                            "scoretext": result.get(
                                "scoretext"
                            ),  # API provides text too
                            "traffictext": result.get("traffictext"),
                        }

                        # Cache the result
                        if self.cache:
                            self.cache.set(latitude, longitude, result_dict)

                        return result_dict
                return None
            elif response.status_code == 403:
                self._consecutive_403s += 1
                if self._consecutive_403s >= self.MAX_CONSECUTIVE_FAILURES:
                    raise HowLoudAPIError(
                        f"HowLoud API returned 403 Forbidden {self._consecutive_403s} times "
                        "in a row. Check API key or API status."
                    )
                logger.error("HowLoud API: 403 Forbidden (check API key if required)")
                return None
            else:
                logger.error(f"HowLoud API error: {response.status_code}")
                return None

        except requests.RequestException as e:
            logger.error(f"HowLoud API request failed: {e}")
            return None

    def get_noise(self, lat: float, lon: float) -> Result[NoiseData, str]:
        """Get noise data for coordinates.

        This method uses the v2 API and returns a Result type for explicit
        error handling instead of returning None.

        Args:
            lat: Latitude
            lon: Longitude

        Returns:
            Ok(NoiseData) on success
            Err(str) with error message on failure
        """
        # Check cache first
        if self.cache:
            cached = self.cache.get(lat, lon)
            if cached:
                return Ok(
                    NoiseData.from_raw(
                        score=cached.get("noise_score"),
                        level=cached.get("noise_level"),
                        traffic_score=cached.get("traffic_score"),
                    )
                )

        # Apply rate limiting
        howloud_limiter.wait_if_needed()

        try:
            response = self.session.get(
                f"{self.BASE_URL}/v2/score",
                params={"lat": lat, "lng": lon},
                timeout=10,
            )

            if response.status_code != 200:
                return Err(f"HowLoud API error: {response.status_code}")

            data = response.json()

            if data.get("status") != "OK":
                return Err(f"HowLoud API status: {data.get('status', 'unknown')}")

            result = data.get("result", [])
            if not result:
                return Err("No noise data available for location")

            first = result[0]
            score = first.get("score")

            noise_data = NoiseData.from_raw(
                score=score,
                level=first.get("scoretext"),
                traffic_score=first.get("traffic"),
            )

            # Cache the result (store as dict for compatibility with existing cache)
            if self.cache and score is not None:
                # Determine level for caching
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

                self.cache.set(
                    lat,
                    lon,
                    {
                        "noise_score": score,
                        "noise_level": level,
                        "traffic_score": first.get("traffic"),
                        "scoretext": first.get("scoretext"),
                        "traffictext": first.get("traffictext"),
                    },
                )

            return Ok(noise_data)

        except requests.RequestException as e:
            return Err(f"HowLoud request failed: {e}")
        except (KeyError, ValueError) as e:
            return Err(f"HowLoud parse error: {e}")
