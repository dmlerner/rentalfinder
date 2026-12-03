# src/geocoder.py
"""Google Maps Geocoding client for address to coordinates conversion."""

import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger(__name__)


# Pattern to match unit designators like "#B", "Unit 1", "Apt 2", "Suite 100", etc.
# Matches at end of address string, optionally preceded by comma or space
_UNIT_PATTERN = re.compile(
    r"[,\s]+(?:#\s*\w+|"  # #B, # 1, #1A
    r"(?:apt|apartment|unit|ste|suite|bldg|building|fl|floor|rm|room)\s*\.?\s*\w+)$",
    re.IGNORECASE,
)


def normalize_address_for_geocoding(address: str) -> str:
    """Strip unit designators from address for geocoding.

    Unit numbers like "#B", "Apt 2", "Unit 1" confuse geocoders and can
    result in wrong coordinates. The building location is the same regardless
    of unit number.

    Args:
        address: Street address possibly including unit number

    Returns:
        Address with unit designator stripped
    """
    if not address:
        return address
    normalized = _UNIT_PATTERN.sub("", address).strip()
    if normalized != address:
        logger.debug(f"Normalized address: '{address}' -> '{normalized}'")
    return normalized


CACHE_DIR = Path(".geocode_cache")


@dataclass(frozen=True)
class GeoResult:
    """Result of geocoding an address."""

    latitude: float
    longitude: float
    formatted_address: str | None = None


class GoogleMapsGeocoder:
    """Geocode addresses to coordinates using Google Maps API with persistent caching."""

    def __init__(self, api_key: str, requests_per_second: float = 10):
        """
        Initialize geocoder.

        Args:
            api_key: Google Maps API key
            requests_per_second: Rate limit (Google allows up to 50)
        """
        self.api_key = api_key
        self.min_delay = 1.0 / requests_per_second
        self.last_request_time = 0
        self.base_url = "https://maps.googleapis.com/maps/api/geocode/json"
        self._memory_cache: dict = {}
        CACHE_DIR.mkdir(exist_ok=True)

    def _cache_key(self, full_address: str) -> str:
        """Generate cache key from address."""
        return hashlib.md5(full_address.lower().encode()).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return CACHE_DIR / f"{key}.json"

    def _load_from_disk(self, key: str) -> GeoResult | None:
        """Load result from disk cache."""
        path = self._cache_path(key)
        if path.exists():
            try:
                with open(path) as f:
                    data = json.load(f)
                return GeoResult(**data)
            except (json.JSONDecodeError, KeyError, TypeError):
                pass
        return None

    def _save_to_disk(self, key: str, result: GeoResult):
        """Save result to disk cache."""
        with open(self._cache_path(key), "w") as f:
            json.dump(
                {
                    "latitude": result.latitude,
                    "longitude": result.longitude,
                    "formatted_address": result.formatted_address,
                },
                f,
            )

    def geocode(
        self, address: str, city: str | None = None, state: str = "CA"
    ) -> GeoResult | None:
        """
        Geocode an address to coordinates.

        Args:
            address: Street address or location description
            city: City name (optional)
            state: State abbreviation (default CA)

        Returns:
            GeoResult with lat/lon or None if failed
        """
        # Normalize address to strip unit designators (e.g., "#B", "Apt 2")
        # This improves geocoding accuracy - all units in a building share coordinates
        normalized_address = normalize_address_for_geocoding(address)

        # Build full address using normalized version
        parts = [p for p in [normalized_address, city, state, "USA"] if p]
        full_address = ", ".join(parts)
        cache_key = self._cache_key(full_address)

        # Check memory cache first
        if full_address in self._memory_cache:
            return self._memory_cache[full_address]

        # Check disk cache
        cached = self._load_from_disk(cache_key)
        if cached:
            self._memory_cache[full_address] = cached
            return cached

        # Rate limiting
        elapsed = time.time() - self.last_request_time
        if elapsed < self.min_delay:
            time.sleep(self.min_delay - elapsed)

        try:
            response = requests.get(
                self.base_url,
                params={
                    "address": full_address,
                    "key": self.api_key,
                },
                timeout=10,
            )
            self.last_request_time = time.time()

            if response.status_code != 200:
                logger.warning(f"Geocoding API error: {response.status_code}")
                return None

            data = response.json()

            if data["status"] != "OK":
                if data["status"] == "ZERO_RESULTS":
                    logger.debug(f"No geocoding results for: {full_address}")
                else:
                    logger.warning(f"Geocoding failed: {data['status']}")
                return None

            location = data["results"][0]["geometry"]["location"]
            result = GeoResult(
                latitude=location["lat"],
                longitude=location["lng"],
                formatted_address=data["results"][0].get("formatted_address"),
            )

            # Cache result in memory and on disk
            self._memory_cache[full_address] = result
            self._save_to_disk(cache_key, result)
            return result

        except requests.RequestException as e:
            logger.error(f"Geocoding request failed: {e}")
            return None
        except (KeyError, IndexError, ValueError) as e:
            logger.error(f"Error parsing geocoding response: {e}")
            return None
