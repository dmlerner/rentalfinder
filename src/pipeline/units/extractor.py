# src/pipeline/units/extractor.py
"""Unit extraction logic: extracting unit data from building listings."""

from typing import Any


def calculate_dog_score_from_pets(pets: list[str]) -> tuple[int, str]:
    """Calculate dog score from pet policy.

    Returns:
        Tuple of (score, notes)
    """
    if not pets:
        return 3, "Pet policy unknown - ask"

    if "Large dogs" in pets:
        return 5, "Large dogs allowed"
    elif "Small dogs" in pets:
        return 4, "Small dogs allowed (may negotiate for larger)"
    elif "Cats" in pets:
        return 2, "Cats only listed - ask about dogs"
    else:
        return 3, f"Pets: {', '.join(pets)}"


def extract_building_data(listing: dict) -> dict[str, Any]:
    """Extract building-level data from listing dict."""
    amenity_details = listing.get("amenityDetails", {}) or {}
    pets = amenity_details.get("pets", []) or []
    dog_score, dog_notes = calculate_dog_score_from_pets(pets)

    common_amenities = listing.get("commonUnitAmenities", []) or []
    amenities_str = ", ".join(common_amenities) if common_amenities else ""
    if pets:
        amenities_str += f" | Pets: {', '.join(pets)}"

    return {
        "building_name": listing.get("buildingName", "")
        or listing.get("streetAddress", ""),
        "phone": listing.get("buildingPhoneNumber", ""),
        "address": listing.get("streetAddress", ""),
        "city": listing.get("city", ""),
        "zipcode": listing.get("zipcode", ""),
        "lat": listing.get("latitude"),
        "lon": listing.get("longitude"),
        "description": listing.get("description", ""),
        "amenities_str": amenities_str,
        "dog_score": dog_score,
        "dog_notes": dog_notes,
    }


def is_building_listing(url: str) -> bool:
    """Check if URL is a building (multi-unit) listing."""
    return "/apartments/" in str(url) or "/b/" in str(url)


def init_import_stats() -> dict[str, int]:
    """Initialize statistics dictionary for unit import."""
    return {
        "buildings_processed": 0,
        "units_imported": 0,
        "units_updated": 0,
        "skipped_price": 0,
        "skipped_sqft": 0,
        "skipped_city": 0,
    }
