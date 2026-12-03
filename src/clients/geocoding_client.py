"""Geocoding client for converting addresses to coordinates."""

import logging
from functools import lru_cache

import googlemaps

logger = logging.getLogger(__name__)

# Cache geocoding results to avoid repeated API calls
_geocode_cache: dict[str, tuple[float, float] | None] = {}


def geocode_address(address: str, api_key: str) -> tuple[float, float] | None:
    """
    Convert an address to (latitude, longitude) coordinates.

    Args:
        address: Street address string
        api_key: Google Maps API key

    Returns:
        Tuple of (lat, lon) or None if geocoding fails
    """
    # Check cache first
    if address in _geocode_cache:
        return _geocode_cache[address]

    try:
        client = googlemaps.Client(key=api_key)
        results = client.geocode(address)

        if results:
            location = results[0]["geometry"]["location"]
            coords = (location["lat"], location["lng"])
            _geocode_cache[address] = coords
            logger.debug(f"Geocoded '{address}' to {coords}")
            return coords
        else:
            logger.warning(f"No geocoding results for: {address}")
            _geocode_cache[address] = None
            return None

    except Exception as e:
        logger.error(f"Geocoding failed for '{address}': {e}")
        _geocode_cache[address] = None
        return None


def clear_cache():
    """Clear the geocoding cache."""
    _geocode_cache.clear()
