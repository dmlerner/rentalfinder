# src/pipeline/listing_helpers.py
"""Helper functions for listing data processing."""

import hashlib
import re
from typing import Any


def get_listing_folder_name(listing: dict[str, Any]) -> str:
    """Generate a unique folder name for a listing based on its URL.

    For Craigslist: extracts the posting ID (e.g., 7908580706)
    For other URLs: uses a hash of the URL
    Falls back to address if no URL.

    Args:
        listing: Listing dict with 'url' and/or 'address' keys

    Returns:
        Folder name string
    """
    url = listing.get("url", "")

    if not url:
        # Fall back to address
        address = listing.get("address", "unknown")
        return address.replace("/", "_")

    # Extract Craigslist posting ID
    if "craigslist.org" in url:
        # URL format: .../d/title/7908580706.html
        match = re.search(r"/(\d{8,})\.html", url)
        if match:
            return f"cl_{match.group(1)}"

    # For other URLs, use hash
    url_hash = hashlib.md5(url.encode()).hexdigest()[:12]
    return f"listing_{url_hash}"


def is_listing_eligible(
    listing: dict[str, Any],
    target_cities: list[str] | None = None,
    max_budget: int | None = None,
    min_sqft: int | None = None,
    needs_dog_space: bool = False,
    target_zip_codes: list[str] | None = None,
    sfh_only: bool = False,
) -> bool:
    """Check if a single listing passes eligibility filters.

    Args:
        listing: Listing dict
        target_cities: List of target city names to filter by. Neighborhood
            names like 'Carmel Valley' won't match Zillow's city field which
            uses the parent city ('San Diego'). For neighborhood-level
            targeting, pass target_zip_codes instead.
        max_budget: Maximum monthly rent (listings over this are excluded)
        min_sqft: Minimum square footage (listings below this are excluded, but unknown sqft passes)
        needs_dog_space: If True, exclude apartment units (no yards)
        target_zip_codes: List of zip codes that count as in-scope.
            When provided, takes precedence over target_cities — a
            listing is in-scope if its zip_code is in this list, regardless
            of how Zillow names the city.

    Returns:
        True if the listing is eligible
    """
    if target_zip_codes:
        if str(listing.get("zip_code") or "") not in target_zip_codes:
            return False
    elif target_cities and listing.get("city") not in target_cities:
        return False

    # SFH-only filter: drops CONDO / TOWNHOUSE / LOT / MANUFACTURED / APARTMENT
    # / MULTI_FAMILY. The 'title' field is set from Apify's homeType.
    if sfh_only:
        home_type = (listing.get("title") or "").upper()
        if home_type != "SINGLE_FAMILY":
            return False

    # Always drop vacant lots — they can't be evaluated like a home.
    # Identified by homeType=='LOT' OR sqft explicitly 0 (Apify sets 0 sqft
    # for land). Missing sqft (None) is treated as 'unknown' and passes.
    if (listing.get("title") or "").upper() == "LOT":
        return False
    if listing.get("sqft") == 0:
        return False

    price = listing.get("price")
    if not price:
        return False

    if max_budget and price > max_budget:
        return False

    sqft = listing.get("sqft")
    if min_sqft and sqft and sqft < min_sqft:
        return False

    if listing.get("listing_mode", "rent") == "rent" and price > 15000:
        return False

    if needs_dog_space and listing.get("listing_type") == "unit":
        return False

    combined = " ".join(
        filter(
            None,
            [
                listing.get("title", ""),
                listing.get("description", ""),
                listing.get("amenities", ""),
            ],
        )
    ).lower()

    if listing.get("listing_mode", "rent") == "rent":
        skip_keywords = [
            "rv space",
            "rv parking",
            "parking space",
            "storage unit",
            "boat storage",
            "trailer space",
        ]
        if any(kw in combined for kw in skip_keywords):
            return False

    senior_keywords = [
        "55+",
        "55 +",
        "senior living",
        "seniors only",
        "age restricted",
        "age-restricted",
        "55 and older",
        "active adult",
    ]
    if any(x in combined for x in senior_keywords):
        return False

    return True


def filter_eligible_listings(
    listings: list[dict[str, Any]],
    target_cities: list[str] | None = None,
    max_budget: int | None = None,
    min_sqft: int | None = None,
    needs_dog_space: bool = False,
    target_zip_codes: list[str] | None = None,
    sfh_only: bool = False,
) -> list[dict[str, Any]]:
    """Filter listings to eligible ones for sheet display.

    Only includes listings in the user's target cities and within budget.

    Args:
        listings: List of listing dicts
        target_cities: List of target city names to filter by
        max_budget: Maximum monthly rent (listings over this are excluded)
        min_sqft: Minimum square footage (listings below this are excluded, but unknown sqft passes)
        needs_dog_space: If True, exclude apartment units (no yards)

    Returns:
        List of eligible listing dicts
    """
    return [
        listing for listing in listings
        if is_listing_eligible(
            listing,
            target_cities=target_cities,
            max_budget=max_budget,
            min_sqft=min_sqft,
            needs_dog_space=needs_dog_space,
            target_zip_codes=target_zip_codes,
            sfh_only=sfh_only,
        )
    ]
