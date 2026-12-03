"""Sheet update functions."""

import logging
from datetime import date
from typing import Any

from src.data_quality import DataQualityChecker
from src.models.analysis import ListingAnalysis
from src.models.listing import Listing
from src.pipeline.output.freshness import mark_stale_listings, verify_listing_freshness
from src.pipeline.output.link_formatters import format_maps_link
from src.pipeline.output.listing_builder import build_listing_row
from src.sheets import SheetsClient

logger = logging.getLogger(__name__)

# Re-export for backwards compatibility
__all__ = ["update_sheet", "verify_listing_freshness"]


def update_sheet(
    sheets_client: SheetsClient,
    listings_with_analysis: list[tuple[Listing, ListingAnalysis | None]],
    target_cities: list[str],
    max_budget: int,
) -> dict[str, Any]:
    """
    Update Google Sheet with analyzed listings.

    Note: This function is deprecated. Use build_sheet_row_for_user + sheets.update_from_rows instead.
    """
    import warnings

    warnings.warn(
        "update_sheet is deprecated. Use build_sheet_row_for_user + sheets.update_from_rows instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    logger.info("Updating Google Sheet...")

    sheets_client.ensure_headers()

    existing_rows = sheets_client.read_all()
    existing_urls = {r.get("URL", "") for r in existing_rows}
    url_to_status = {r.get("URL", ""): r.get("Status", "") for r in existing_rows}
    today = date.today().isoformat()

    stats = _initialize_stats()

    for listing, analysis in listings_with_analysis:
        result = _process_listing(
            listing,
            analysis,
            sheets_client,
            existing_urls,
            url_to_status,
            target_cities,
            max_budget,
            today,
            stats,
        )
        if result:
            stats = result

    # Mark stale listings
    mark_stale_listings(sheets_client, today)

    # Apply formatting
    _finalize_sheet(sheets_client)

    # Check data quality
    _check_quality(sheets_client, stats)

    logger.info(
        f"Sheet update: {stats['valid_count']} valid listings, "
        f"{stats['new_count']} new, {stats['updated_count']} updated, "
        f"{stats['flagged_over_budget']} flagged over budget, "
        f"{stats['flagged_non_target_city']} flagged non-target city, "
        f"{stats['skipped_55plus']} 55+, "
        f"{stats['flagged_no_pets']} flagged no pets"
    )

    return stats


def _initialize_stats() -> dict[str, Any]:
    """Initialize statistics dictionary."""
    return {
        "valid_count": 0,
        "skipped_55plus": 0,
        "flagged_over_budget": 0,
        "flagged_non_target_city": 0,
        "flagged_no_pets": 0,
        "new_count": 0,
        "updated_count": 0,
    }


def _process_listing(
    listing: Listing,
    analysis: ListingAnalysis | None,
    sheets_client: SheetsClient,
    existing_urls: set,
    url_to_status: dict[str, str],
    target_cities: list[str],
    max_budget: int,
    today: str,
    stats: dict[str, Any],
) -> dict[str, Any] | None:
    """Process a single listing for sheet update."""
    url = listing.url
    if not url or not listing.price:
        return None

    # Skip apartment units
    if listing.listing_type == "unit":
        return None

    # Skip RV spaces, parking, storage
    combined_lower = f"{listing.title or ''} {listing.description or ''}".lower()
    skip_keywords = [
        "rv space",
        "rv parking",
        "parking space",
        "storage unit",
        "boat storage",
        "trailer space",
    ]
    if any(kw in combined_lower for kw in skip_keywords):
        return None

    # Skip listings over budget
    if listing.price > max_budget:
        stats["flagged_over_budget"] += 1
        return None

    # Flag listings outside target cities
    if listing.city and listing.city not in target_cities:
        stats["flagged_non_target_city"] += 1

    # Skip 55+ communities
    if listing.is_55_plus_community():
        stats["skipped_55plus"] += 1
        return None

    stats["valid_count"] += 1

    # Get scores and build row data
    row_data = build_listing_row(
        listing,
        analysis,
        url_to_status.get(url),
        today,
        listing.price > max_budget,
        listing.city not in target_cities if listing.city else False,
    )

    if url in existing_urls:
        sheets_client.update_listing(url, row_data)
        stats["updated_count"] += 1
    else:
        row_data["URL"] = url
        row_data["Address"] = format_maps_link(
            listing.address, listing.city, listing.zip_code
        )
        row_data["First"] = today
        sheets_client.add_listing(row_data)
        stats["new_count"] += 1

    return stats


def _finalize_sheet(sheets_client: SheetsClient, commute_columns: list[str] | None = None):
    """Apply final formatting to the sheet."""
    sheets_client.sort_for_views()
    sheets_client.flush_updates()
    sheets_client.apply_conditional_formatting(commute_columns=commute_columns)
    sheets_client.apply_column_formatting()
    sheets_client.apply_dropdowns()


def _check_quality(sheets_client: SheetsClient, stats: dict[str, Any]):
    """Check and log data quality."""
    all_rows = sheets_client.read_all()
    quality_stats = DataQualityChecker.check(all_rows)
    DataQualityChecker.log_stats(quality_stats)
    stats["data_quality_pct"] = quality_stats["quality_pct"]
    stats["quality_issues"] = quality_stats.get("issues", [])
