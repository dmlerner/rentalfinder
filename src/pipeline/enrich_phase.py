# src/pipeline/enrich_phase.py
"""Data enrichment phase: geocoding, noise scores, and commute calculations.

Supports both batch and streaming modes:
- Batch mode: enrich_listings() processes all listings from DB
- Streaming mode: enrich_listing_stream() processes listings as they arrive

Note: Enrichment processes listings for ALL users' target cities (union),
not just the current user's cities. This ensures all listings that any
user might see in their sheet have commute data available.
"""

import logging
from collections.abc import Generator, Iterable
from typing import TYPE_CHECKING, Any, Optional

from config import get_config
from src.clients.distance_client import calculate_commutes_to_destinations
from src.clients.geocoding_client import geocode_address
from src.clients.howloud_client import HowLoudClient
from src.geocoder import GoogleMapsGeocoder
from src.user_config import get_all_target_cities, list_users, load_user_config

if TYPE_CHECKING:
    from src.pipeline.phase_tracker import PhaseTracker

logger = logging.getLogger(__name__)


def get_all_commute_destinations(api_key: str | None = None) -> list[dict]:
    """
    Get union of all users' commute destinations with geocoded coords.

    Args:
        api_key: Google Maps API key for geocoding (optional if coords cached)

    Returns:
        List of unique destinations with name, address, coords
    """
    seen = set()
    destinations = []

    for user_id in list_users():
        try:
            config = load_user_config(user_id)
            for dest in config.commute_destinations:
                # Use address as unique key
                key = dest["address"]
                if key not in seen:
                    seen.add(key)

                    # Geocode if we have API key and no cached coords
                    coords = dest.get("coords")
                    if not coords and api_key:
                        coords = geocode_address(dest["address"], api_key)

                    destinations.append({
                        "name": dest["name"],
                        "address": dest["address"],
                        "coords": coords,
                    })
        except Exception as e:
            logger.warning(f"Could not load commute destinations for {user_id}: {e}")

    return destinations


def enrich_listings(
    db,
    target_cities: list[str],
    maps_api_key: str,
    tracker: Optional["PhaseTracker"] = None,
) -> tuple[int, int, int, list[str], dict[str, int]]:
    """Enrich listings with geocoding, noise scores, and commute data.

    Args:
        db: ListingDatabase instance
        target_cities: List of target city names (ignored - uses all users' cities)
        maps_api_key: Google Maps API key
        tracker: Optional PhaseTracker for skipping already-enriched listings

    Returns:
        Tuple of (geocoded_count, noise_count, commute_count, errors, stats)
        where stats is {'enriched': int, 'skipped': int}
    """
    geocoder = GoogleMapsGeocoder(maps_api_key, requests_per_second=10)
    howloud = HowLoudClient(api_key=get_config().howloud_api_key)
    destinations = get_all_commute_destinations(maps_api_key)
    geocoded_count = 0
    noise_count = 0
    commute_count = 0
    errors = []
    stats = {"enriched": 0, "skipped": 0}

    # Get union of ALL users' target cities - we enrich for everyone
    all_target_cities = get_all_target_cities()
    logger.info(f"Enriching for all users' cities: {all_target_cities}")

    listings = db.get_listings()
    # Filter to listings in any user's target cities that need enrichment
    to_enrich = [
        l
        for l in listings
        if l.get("city") in all_target_cities
        and (
            not l.get("latitude")
            or not l.get("drive_time_minutes")
            or not l.get("noise_score")
            or not l.get("commute_times")  # Need commute_times for dynamic destinations
        )
    ]

    logger.info(f"Enriching {len(to_enrich)} listings...")

    for i, listing in enumerate(to_enrich):
        listing_id = listing.get("listing_id")

        # Skip if already enriched (per tracker)
        if tracker and listing_id and tracker.is_complete(listing_id, "enrich"):
            stats["skipped"] += 1
            logger.debug(f"Skipping already-enriched listing: {listing_id}")
            continue

        try:
            updated = False

            # Geocode if missing coordinates
            if not listing.get("latitude") or not listing.get("longitude"):
                geocoded = _geocode_listing(listing, geocoder)
                if geocoded:
                    updated = True
                    geocoded_count += 1

            # Fetch noise score if we have coordinates and missing noise_score
            if _needs_noise_score(listing):
                noise_updated = _fetch_noise_score(listing, howloud)
                if noise_updated:
                    updated = True
                    noise_count += 1

            # Calculate commutes if we have coordinates and missing any commute
            if _needs_commute_calculation(listing, destinations):
                commute_updated = _calculate_commutes(listing, maps_api_key)
                if commute_updated:
                    updated = True
                    commute_count += 1

            # Save if anything was updated
            if updated:
                db.insert_listing(listing)

            # Mark as complete after successful enrichment
            if tracker and listing_id:
                tracker.mark_complete(listing_id, "enrich")
            stats["enriched"] += 1

            # Progress logging
            if (i + 1) % 100 == 0:
                logger.info(f"  Enriched {i + 1}/{len(to_enrich)} listings...")

        except Exception as e:
            errors.append(f"Enrich error for {listing.get('url')}: {e}")

    logger.info(
        f"Enriched: {geocoded_count} geocoded, {noise_count} noise scores, "
        f"{commute_count} commutes calculated"
    )
    logger.info(f"Stats: {stats['enriched']} enriched, {stats['skipped']} skipped")
    return geocoded_count, noise_count, commute_count, errors, stats


def _geocode_listing(listing: dict[str, Any], geocoder: GoogleMapsGeocoder) -> bool:
    """Geocode a listing if it has address and city.

    Args:
        listing: Listing dict to update in place
        geocoder: GoogleMapsGeocoder instance

    Returns:
        True if geocoding succeeded, False otherwise
    """
    address = listing.get("address", "")
    city = listing.get("city", "")

    if not address or not city:
        return False

    result = geocoder.geocode(address, city, "CA")
    if result:
        listing["latitude"] = result.latitude
        listing["longitude"] = result.longitude
        return True
    return False


def _needs_commute_calculation(
    listing: dict[str, Any],
    all_destinations: list[dict] | None = None,
) -> bool:
    """Check if listing needs commute calculation.

    Args:
        listing: Listing dict
        all_destinations: Optional list of destination dicts with 'name' key.
            If provided, checks whether all destinations are present in
            existing commute_times.

    Returns:
        True if commute calculation is needed
    """
    coords = (listing.get("latitude"), listing.get("longitude"))
    if not all(coords):
        return False

    existing = listing.get("commute_times")
    if not existing:
        return True

    # If we know the destinations, check if any are missing
    if all_destinations:
        existing_names = set(existing.keys()) if isinstance(existing, dict) else set()
        needed_names = {d["name"] for d in all_destinations if d.get("coords")}
        if needed_names - existing_names:
            return True

    return False


def _calculate_commutes(
    listing: dict[str, Any],
    maps_api_key: str,
    destinations: list[dict] | None = None,
) -> bool:
    """
    Calculate commute times for a listing to all destinations.

    Args:
        listing: Listing dict with latitude/longitude
        maps_api_key: Google Maps API key
        destinations: List of destination dicts with name, coords

    Returns:
        True if any commute was calculated
    """
    lat = listing.get("latitude")
    lon = listing.get("longitude")
    if lat is None or lon is None:
        return False

    # Use provided destinations or get all users' destinations
    if destinations is None:
        destinations = get_all_commute_destinations(maps_api_key)

    # Filter to destinations that have coords
    valid_dests = [d for d in destinations if d.get("coords")]
    if not valid_dests:
        return False

    commutes = calculate_commutes_to_destinations((lat, lon), valid_dests, maps_api_key)

    # Store in new JSON format
    listing["commute_times"] = commutes

    # Also update legacy columns for backwards compatibility
    if commutes.get("work", {}).get("minutes"):
        listing["drive_time_minutes"] = commutes["work"]["minutes"]
    if commutes.get("oakdale", {}).get("minutes"):
        listing["drive_time_oakdale"] = commutes["oakdale"]["minutes"]
    if commutes.get("pine_hills", {}).get("minutes") or commutes.get("alex", {}).get("minutes"):
        listing["drive_time_pine_hills"] = (
            commutes.get("pine_hills", {}).get("minutes") or
            commutes.get("alex", {}).get("minutes")
        )

    return bool(commutes)


def _needs_noise_score(listing: dict[str, Any]) -> bool:
    """Check if listing needs noise score fetch.

    Args:
        listing: Listing dict

    Returns:
        True if noise score fetch is needed (has coords, no noise_score)
    """
    coords = (listing.get("latitude"), listing.get("longitude"))
    if not all(coords):
        return False
    return listing.get("noise_score") is None


def _fetch_noise_score(listing: dict[str, Any], howloud: HowLoudClient) -> bool:
    """Fetch noise score from HowLoud API.

    Args:
        listing: Listing dict to update in place
        howloud: HowLoudClient instance

    Returns:
        True if noise score was fetched successfully
    """
    lat = listing.get("latitude")
    lon = listing.get("longitude")
    if lat is None or lon is None:
        return False

    result = howloud.get_score_by_coordinates(lat, lon)
    if result and result.get("noise_score") is not None:
        listing["noise_score"] = result["noise_score"]
        listing["noise_level"] = result.get("noise_level")
        listing["traffic_score"] = result.get("traffic_score")
        return True
    return False


def enrich_listing_stream(
    listing_stream: Iterable[dict[str, Any]],
    maps_api_key: str,
    db=None,
    tracker: Optional["PhaseTracker"] = None,
) -> Generator[dict[str, Any], None, dict[str, int]]:
    """Streaming version: enrich listings as they arrive from scraper.

    This allows Claude analysis to start immediately on enriched listings
    instead of waiting for all enrichment to complete.

    Args:
        listing_stream: Iterable of listing dicts (e.g., from scraper generator)
        maps_api_key: Google Maps API key
        db: Optional ListingDatabase to persist enriched listings
        tracker: Optional PhaseTracker for skipping already-enriched listings

    Yields:
        Enriched listing dicts as they complete

    Returns:
        Dict with stats: {'geocoded': int, 'noise': int, 'commutes': int, 'enriched': int, 'skipped': int}
    """
    geocoder = GoogleMapsGeocoder(maps_api_key, requests_per_second=10)
    howloud = HowLoudClient(api_key=get_config().howloud_api_key)
    destinations = get_all_commute_destinations(maps_api_key)
    stats = {
        "geocoded": 0,
        "noise": 0,
        "commutes": 0,
        "enriched": 0,
        "skipped": 0,
        "not_in_target": 0,
    }

    # Get union of ALL users' target cities
    all_target_cities = get_all_target_cities()

    for listing in listing_stream:
        # Skip enrichment (but still yield) for cities not in any user's target list
        if listing.get("city") not in all_target_cities:
            stats["not_in_target"] += 1
            yield listing
            continue

        listing_id = listing.get("listing_id")

        # Skip if already enriched (per tracker)
        if tracker and listing_id and tracker.is_complete(listing_id, "enrich"):
            stats["skipped"] += 1
            logger.debug(f"Skipping already-enriched listing: {listing_id}")
            yield listing
            continue

        try:
            updated = False

            # Geocode if missing coordinates
            if not listing.get("latitude") or not listing.get("longitude"):
                if _geocode_listing(listing, geocoder):
                    stats["geocoded"] += 1
                    updated = True
                    # Save immediately so geocoded data isn't lost if later steps fail
                    if db:
                        db.insert_listing(listing)

            # Fetch noise score if we have coordinates
            if _needs_noise_score(listing):
                if _fetch_noise_score(listing, howloud):
                    stats["noise"] += 1
                    updated = True
                    if db:
                        db.insert_listing(listing)

            # Calculate commutes if we have coordinates
            if _needs_commute_calculation(listing, destinations):
                if _calculate_commutes(listing, maps_api_key):
                    stats["commutes"] += 1
                    updated = True
                    if db:
                        db.insert_listing(listing)

            # Mark as complete
            if tracker and listing_id:
                tracker.mark_complete(listing_id, "enrich")
            stats["enriched"] += 1

        except Exception as e:
            # Save whatever partial enrichment we have
            if db and (listing.get("latitude") or listing.get("noise_score")):
                try:
                    db.insert_listing(listing)
                except Exception:
                    pass
            logger.warning(f"Enrich error for {listing.get('url')}: {e}")

        yield listing

    logger.info(
        f"Stream enriched: {stats['geocoded']} geocoded, {stats['noise']} noise, "
        f"{stats['commutes']} commutes"
    )
    return stats
