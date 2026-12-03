# src/pipeline/demographics_phase.py
"""Demographics enrichment phase: census tract lookup and demographics.

Adds race/ethnicity percentages to listings using Census Bureau data.
Uses cached coordinate -> tract lookups and pre-downloaded ACS data.
"""

import logging
from typing import TYPE_CHECKING, Any

from src.clients.census_client import CensusClient

if TYPE_CHECKING:
    from src.pipeline.phase_tracker import PhaseTracker

logger = logging.getLogger(__name__)


def enrich_listing_demographics(
    listing: dict[str, Any],
    census_client: CensusClient,
) -> dict[str, Any]:
    """Enrich a single listing with demographics data.

    Args:
        listing: Listing dict to update in place
        census_client: CensusClient instance for demographics lookups

    Returns:
        The listing dict (updated in place if demographics found)
    """
    lat = listing.get("latitude")
    lon = listing.get("longitude")

    if not lat or not lon:
        logger.debug("Skipping demographics for listing without coords")
        return listing

    tract_geoid = census_client.get_tract_from_coordinates(lat, lon)
    if tract_geoid:
        listing["census_tract"] = tract_geoid

        demographics = census_client.get_demographics_by_tract(tract_geoid)
        if demographics:
            listing["white_pct"] = demographics["white_pct"]
            listing["black_pct"] = demographics["black_pct"]
            listing["asian_pct"] = demographics["asian_pct"]
            listing["hispanic_pct"] = demographics["hispanic_pct"]

    return listing


def enrich_demographics(
    db,
    tracker: "PhaseTracker | None" = None,
    listing_mode: str | None = None,
) -> dict[str, int]:
    """Enrich all listings with demographics data.

    Args:
        db: ListingDatabase instance
        tracker: Optional PhaseTracker for skipping already-enriched listings
        listing_mode: If set, only enrich listings of this mode. None = all
            modes (demographics is useful for sold-comp comparisons too).

    Returns:
        Dict with stats: {'enriched': int, 'skipped': int, 'errors': int}
    """
    census_client = CensusClient()
    stats = {"enriched": 0, "skipped": 0, "errors": 0}

    listings = db.get_listings(listing_mode=listing_mode)

    to_enrich = [
        l
        for l in listings
        if l.get("latitude")
        and l.get("longitude")
        and not l.get("census_tract")
    ]

    logger.info(f"Enriching demographics for {len(to_enrich)} listings...")

    for listing in to_enrich:
        listing_id = listing.get("listing_id")

        if tracker and listing_id and tracker.is_complete(listing_id, "demographics"):
            stats["skipped"] += 1
            continue

        try:
            enriched = enrich_listing_demographics(listing, census_client)

            if enriched.get("census_tract"):
                db.insert_listing(enriched)
                stats["enriched"] += 1

                if tracker and listing_id:
                    tracker.mark_complete(listing_id, "demographics")
            else:
                stats["errors"] += 1

        except Exception as e:
            logger.warning(f"Demographics error for {listing_id}: {e}")
            stats["errors"] += 1

    logger.info(
        f"Demographics: {stats['enriched']} enriched, {stats['skipped']} skipped"
    )
    return stats
