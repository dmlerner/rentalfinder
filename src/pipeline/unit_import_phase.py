# src/pipeline/unit_import_phase.py
"""Unit import phase: extract apartment units from building cache.

Note: Enrichment (geocoding, noise scores, commutes) is handled by enrich_phase.py
for ALL listings, including units imported here.
"""

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

from .units import (
    ensure_db_columns,
    extract_building_data,
    init_import_stats,
    is_building_listing,
    process_unit,
)

logger = logging.getLogger(__name__)


def _process_building_units(
    listing: dict,
    full_url: str,
    cursor: sqlite3.Cursor,
    max_price: int,
    min_sqft: int,
    stats: dict[str, int],
) -> None:
    """Process all units in a building's floor plans."""
    building = extract_building_data(listing)

    for fp in listing.get("floorPlans", []) or []:
        if not fp:
            continue
        for unit in fp.get("units", []) or []:
            if unit:
                process_unit(
                    unit, fp, building, full_url, cursor, max_price, min_sqft, stats
                )


def import_units_from_cache(
    cache_dir: Path,
    db_path: str = "listings.db",
    target_cities: list[str] | None = None,
    max_price: int = 2500,
    min_sqft: int = 400,
) -> dict[str, Any]:
    """
    Import apartment units from Apify building cache to database.

    Args:
        cache_dir: Path to .apify_cache/listings directory
        db_path: Path to SQLite database
        target_cities: List of cities to include
        max_price: Maximum price filter
        min_sqft: Minimum sqft filter

    Returns:
        Stats dict with import counts
    """
    if target_cities is None:
        target_cities = ["Oakdale", "Riverton", "Fairview", "Springfield", "Lakewood"]

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    ensure_db_columns(cursor, conn)

    stats = init_import_stats()
    seen_buildings = set()
    listing_dir = cache_dir / "listings"

    if not listing_dir.exists():
        logger.warning(f"Cache directory not found: {listing_dir}")
        return stats

    for f in listing_dir.glob("*.json"):
        data = json.loads(f.read_text())
        listing = data.get("listing", {})

        url = listing.get("bdpUrl", "") or listing.get("url", "")
        if not is_building_listing(url):
            continue

        full_url = f"https://www.zillow.com{url}" if url.startswith("/") else url
        if full_url in seen_buildings:
            continue
        seen_buildings.add(full_url)

        city = listing.get("city", "")
        if city not in target_cities:
            stats["skipped_city"] += 1
            continue

        stats["buildings_processed"] += 1
        _process_building_units(listing, full_url, cursor, max_price, min_sqft, stats)

    conn.commit()
    conn.close()

    logger.info(
        f"Unit import: {stats['buildings_processed']} buildings, "
        f"{stats['units_imported']} imported, {stats['units_updated']} updated"
    )

    return stats


def run_unit_import_phase(
    cache_dir: Path | None = None,
    db_path: str = "listings.db",
    target_cities: list[str] | None = None,
    max_price: int = 2500,
    min_sqft: int = 400,
) -> dict[str, Any]:
    """
    Run unit import phase: import units from Apify cache to database.

    Note: Enrichment (geocoding, noise scores, commutes) is handled separately
    by enrich_phase.py for ALL listings including these units.

    Args:
        cache_dir: Path to .apify_cache directory (default: current dir)
        db_path: Path to SQLite database
        target_cities: List of target cities
        max_price: Maximum price filter
        min_sqft: Minimum sqft filter

    Returns:
        Stats dict with import counts
    """
    if cache_dir is None:
        cache_dir = Path(".apify_cache")

    stats = import_units_from_cache(
        cache_dir=cache_dir,
        db_path=db_path,
        target_cities=target_cities,
        max_price=max_price,
        min_sqft=min_sqft,
    )

    # Link units to buildings
    from .units.linker import link_units_to_buildings
    link_stats = link_units_to_buildings(db_path)
    stats["units_linked"] = link_stats["units_linked"]

    return stats
