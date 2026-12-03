"""Row fetching and filtering for sheet rebuilds.

This module contains functions for filtering listings and building row data
for sheet rebuilds.
"""

import logging
from typing import Any

from src.pipeline.output.row_builder import build_sheet_row_for_user

logger = logging.getLogger(__name__)


def _should_include_listing(
    listing: dict[str, Any],
    target_cities: list[str],
    max_budget: int,
) -> bool:
    """Check if a listing should be included in the sheet.

    Args:
        listing: Listing dict
        target_cities: List of target cities
        max_budget: Maximum budget

    Returns:
        True if listing should be included
    """
    # Filter by city
    city = listing.get("city")
    if city and city not in target_cities:
        return False

    # Filter by price
    price = listing.get("price")
    if price and price > max_budget:
        return False

    # Skip 55+ communities
    combined = " ".join(
        filter(
            None,
            [
                listing.get("title") or "",
                listing.get("description") or "",
                listing.get("amenities") or "",
            ],
        )
    ).lower()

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


def _build_rows_for_sheet(
    listings: list[dict[str, Any]],
    target_cities: list[str],
    max_budget: int,
    user_id: str,
) -> list[tuple]:
    """Build rows for sheet from listings.

    Args:
        listings: List of listing dicts
        target_cities: List of target cities
        max_budget: Maximum budget
        user_id: User ID for user-specific formatting

    Returns:
        List of (score, row_dict) tuples
    """
    rows_data = []

    for listing in listings:
        # Apply filters
        if not _should_include_listing(listing, target_cities, max_budget):
            continue

        # Build row using existing row builder
        row = build_sheet_row_for_user(
            listing=listing,
            user_analysis=None,  # No user analysis in rebuild
            user_id=user_id,
            max_budget=max_budget,
            target_budget=int(max_budget * 0.7),  # Estimate target as 70% of max
            target_cities=target_cities,
            existing_status=None,
            scoring_weights=None,
        )

        # Extract score for sorting
        try:
            score = float(row.get("Score", 0) or 0)
        except (ValueError, TypeError):
            score = 0

        rows_data.append((score, row))

    return rows_data
