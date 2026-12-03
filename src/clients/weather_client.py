"""Weather data client using Open-Meteo API (free, no API key needed)."""

import json
import logging
import time
from datetime import datetime
from pathlib import Path

import requests

logger = logging.getLogger(__name__)


class WeatherClient:
    """
    Weather client using Open-Meteo Archive API for historical climate data.

    Provides average temperature and precipitation by month for a given location.
    """

    def __init__(
        self, cache_dir: str = ".weather_cache", requests_per_second: float = 0.5
    ):
        """
        Initialize weather client with caching and rate limiting.

        Args:
            cache_dir: Directory to cache weather data
            requests_per_second: Rate limit (default 0.5/sec = 1 request per 2 seconds)
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)
        self.base_url = "https://archive-api.open-meteo.com/v1/archive"
        self.min_delay = 1.0 / requests_per_second
        self.last_request_time = 0

    def get_climate_data(
        self, lat: float, lon: float, zip_code: str | None = None
    ) -> dict | None:
        """
        Get monthly climate averages (temperature and precipitation).

        Uses historical data from the past 5 years to calculate averages.

        Returns dict with:
            - monthly_avg_high: List of 12 avg high temps (°F) by month
            - monthly_avg_low: List of 12 avg low temps (°F) by month
            - monthly_precipitation: List of 12 avg rainfall (inches) by month
            - annual_avg_high: Annual average high temp (°F)
            - annual_avg_low: Annual average low temp (°F)
            - annual_precipitation: Annual total precipitation (inches)

        Args:
            lat: Latitude
            lon: Longitude
            zip_code: Optional zip code for cache key

        Returns:
            Dict with climate data or None if failed
        """
        # Check cache first
        cache_key = zip_code if zip_code else f"{lat:.4f},{lon:.4f}"
        cached = self._get_cache(cache_key)
        if cached:
            logger.debug(f"  → Using cached weather for {cache_key}")
            return cached

        # Rate limiting
        elapsed = time.time() - self.last_request_time
        if elapsed < self.min_delay:
            time.sleep(self.min_delay - elapsed)

        try:
            # Get historical data for past 5 years
            current_year = datetime.now().year
            start_date = f"{current_year - 5}-01-01"
            end_date = f"{current_year - 1}-12-31"

            params = {
                "latitude": lat,
                "longitude": lon,
                "start_date": start_date,
                "end_date": end_date,
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                "temperature_unit": "fahrenheit",
                "precipitation_unit": "inch",
                "timezone": "America/Los_Angeles",
            }

            response = requests.get(self.base_url, params=params, timeout=30)
            self.last_request_time = time.time()

            if response.status_code != 200:
                logger.error(f"Weather API error: {response.status_code}")
                return None

            data = response.json()

            if "daily" not in data:
                logger.warning("No daily data in response")
                return None

            # Parse and aggregate by month
            daily = data["daily"]
            dates = daily["time"]
            max_temps = daily["temperature_2m_max"]
            min_temps = daily["temperature_2m_min"]
            precip = daily["precipitation_sum"]

            # Group by month and calculate averages
            monthly_highs = [[] for _ in range(12)]  # 12 months
            monthly_lows = [[] for _ in range(12)]
            monthly_precip = [[] for _ in range(12)]

            # Count rainy days (>0.01 inch threshold)
            rainy_days = 0

            for i, date_str in enumerate(dates):
                # Parse month from date (YYYY-MM-DD)
                month = int(date_str.split("-")[1]) - 1  # 0-indexed

                if max_temps[i] is not None:
                    monthly_highs[month].append(max_temps[i])
                if min_temps[i] is not None:
                    monthly_lows[month].append(min_temps[i])
                if precip[i] is not None:
                    monthly_precip[month].append(precip[i])
                    # Count rainy days
                    if precip[i] > 0.01:
                        rainy_days += 1

            # Calculate monthly averages
            monthly_avg_high = [
                sum(temps) / len(temps) if temps else None for temps in monthly_highs
            ]
            monthly_avg_low = [
                sum(temps) / len(temps) if temps else None for temps in monthly_lows
            ]
            monthly_precipitation = [
                sum(precip) / (len(precip) / 30) if precip else None  # Avg per month
                for precip in monthly_precip
            ]

            # Calculate annual averages
            all_highs = [t for month in monthly_highs for t in month]
            all_lows = [t for month in monthly_lows for t in month]
            all_precip = [p for month in monthly_precip for p in month]

            # Calculate rainy days per year (average over 5 years)
            num_years = 5
            rainy_days_per_year = rainy_days / num_years if rainy_days > 0 else 0

            result = {
                "monthly_avg_high": monthly_avg_high,
                "monthly_avg_low": monthly_avg_low,
                "monthly_precipitation": monthly_precipitation,
                "annual_avg_high": (
                    sum(all_highs) / len(all_highs) if all_highs else None
                ),
                "annual_avg_low": sum(all_lows) / len(all_lows) if all_lows else None,
                "annual_precipitation": sum(all_precip) if all_precip else None,
                "rainy_days_per_year": rainy_days_per_year,
                "data_years": f"{current_year - 5}-{current_year - 1}",
                "zip_code": zip_code,
            }

            # Cache the result
            self._set_cache(cache_key, result)

            logger.debug(
                f"  → Fetched weather: Annual {result['annual_avg_high']:.1f}°F high, "
                f'{result["annual_precipitation"]:.1f}" rain'
            )

            return result

        except requests.exceptions.RequestException as e:
            logger.error(f"Request error: {e}")
            return None
        except (KeyError, ValueError, IndexError) as e:
            logger.error(f"Parse error: {e}")
            return None

    def _get_cache(self, key: str) -> dict | None:
        """Get cached weather data."""
        cache_file = self.cache_dir / f"{key}.json"
        if cache_file.exists():
            try:
                with open(cache_file) as f:
                    return json.load(f)
            except (OSError, json.JSONDecodeError):
                return None
        return None

    def _set_cache(self, key: str, data: dict):
        """Cache weather data."""
        cache_file = self.cache_dir / f"{key}.json"
        try:
            with open(cache_file, "w") as f:
                json.dump(data, f, indent=2)
        except OSError as e:
            logger.warning(f"Cache write error: {e}")
