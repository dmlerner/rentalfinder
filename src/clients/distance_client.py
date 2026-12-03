"""Google Maps Routes API client with caching."""

import logging
import time

import requests

from src.cache.distance_cache import DistanceCache

logger = logging.getLogger(__name__)


class DistanceMatrixClient:
    """Google Maps Routes API client with rate limiting and caching."""

    def __init__(self, api_key: str, requests_per_second: float = 50):
        """
        Initialize Routes API client.

        Args:
            api_key: Google Maps API key
            requests_per_second: Rate limit (default 50/sec)
        """
        self.api_key = api_key
        self.min_delay = 1.0 / requests_per_second
        self.last_request_time = 0
        self.cache = DistanceCache()
        self.base_url = "https://routes.googleapis.com/directions/v2:computeRoutes"

    def get_drive_time(
        self, origin_lat: float, origin_lon: float, dest_lat: float, dest_lon: float
    ) -> dict | None:
        """
        Get 0-traffic drive time between two points.

        Returns dict with:
            - duration: Drive time in seconds
            - duration_minutes: Drive time in minutes (float)
            - distance: Distance in meters
            - distance_miles: Distance in miles (float)

        Args:
            origin_lat: Origin latitude
            origin_lon: Origin longitude
            dest_lat: Destination latitude
            dest_lon: Destination longitude

        Returns:
            Dict with distance and duration or None if failed
        """
        # Check cache first
        cached = self.cache.get(origin_lat, origin_lon, dest_lat, dest_lon)
        if cached:
            logger.debug(f"  → Cache hit: {cached['duration_minutes']:.1f} min drive")
            return cached

        # Rate limiting
        elapsed = time.time() - self.last_request_time
        if elapsed < self.min_delay:
            time.sleep(self.min_delay - elapsed)

        # Make API request using Routes API v2
        try:
            headers = {
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self.api_key,
                "X-Goog-FieldMask": "routes.duration,routes.distanceMeters",
            }

            body = {
                "origin": {
                    "location": {
                        "latLng": {"latitude": origin_lat, "longitude": origin_lon}
                    }
                },
                "destination": {
                    "location": {
                        "latLng": {"latitude": dest_lat, "longitude": dest_lon}
                    }
                },
                "travelMode": "DRIVE",
                "routingPreference": "TRAFFIC_UNAWARE",  # 0-traffic baseline
                "computeAlternativeRoutes": False,
                "languageCode": "en-US",
                "units": "METRIC",
            }

            response = requests.post(
                self.base_url, headers=headers, json=body, timeout=10
            )
            self.last_request_time = time.time()

            if response.status_code != 200:
                logger.error(
                    f"Routes API error: {response.status_code} - {response.text}"
                )
                return None

            data = response.json()

            if "routes" not in data or len(data["routes"]) == 0:
                logger.warning("No routes found")
                return None

            # Parse result
            route = data["routes"][0]
            duration_seconds = int(route["duration"].rstrip("s"))  # Remove 's' suffix
            distance_meters = route["distanceMeters"]

            result = {
                "duration": duration_seconds,
                "duration_minutes": duration_seconds / 60.0,
                "distance": distance_meters,
                "distance_miles": distance_meters / 1609.34,
            }

            # Cache the result
            self.cache.set(origin_lat, origin_lon, dest_lat, dest_lon, result)

            logger.debug(
                f"  → API call: {result['duration_minutes']:.1f} min, "
                f"{result['distance_miles']:.1f} mi"
            )

            return result

        except requests.exceptions.RequestException as e:
            logger.error(f"Request error: {e}")
            return None
        except (KeyError, ValueError) as e:
            logger.error(f"Parse error: {e}")
            logger.error(f"Response data: {data if 'data' in locals() else 'N/A'}")
            return None

    def get_cache_stats(self) -> dict:
        """Get cache statistics."""
        return self.cache.get_stats()


def calculate_commutes_to_destinations(
    origin_coords: tuple[float, float],
    destinations: list[dict],
    api_key: str,
) -> dict[str, dict]:
    """
    Calculate commute times from origin to a list of custom destinations.

    Args:
        origin_coords: (latitude, longitude) of the listing
        destinations: List of dicts with 'name', 'coords' (and optionally 'address')
                      e.g., [{"name": "utc", "coords": (32.87, -117.21)}]
        api_key: Google Maps API key

    Returns:
        Dict keyed by destination name:
        {
            "utc": {"minutes": 20, "miles": 10.5},
            "beach": {"minutes": 15, "miles": 8.0},
        }
    """
    client = DistanceMatrixClient(api_key)
    results = {}

    for dest in destinations:
        name = dest["name"]
        coords = dest.get("coords")

        if not coords:
            logger.warning(f"Destination '{name}' has no coords, skipping")
            results[name] = {"minutes": None, "miles": None}
            continue

        try:
            result = client.get_drive_time(
                origin_coords[0],
                origin_coords[1],
                coords[0],
                coords[1],
            )
            if result:
                results[name] = {
                    "minutes": round(result["duration_minutes"]),
                    "miles": round(result["distance_miles"], 1),
                }
            else:
                results[name] = {"minutes": None, "miles": None}
        except Exception as e:
            logger.warning(f"Failed to calculate commute to {name}: {e}")
            results[name] = {"minutes": None, "miles": None}

    return results
