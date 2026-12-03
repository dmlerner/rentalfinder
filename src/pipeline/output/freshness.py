"""Freshness verification functions for listings."""

import logging
from datetime import datetime
from typing import Any

from src.cache.freshness_cache import FreshnessCache
from src.freshness_checker import FreshnessResult, check_craigslist_freshness
from src.sheets import SheetsClient

logger = logging.getLogger(__name__)


def verify_listing_freshness(
    sheets_client: SheetsClient,
    max_checks: int = 50,
    cache: FreshnessCache | None = None,
) -> dict[str, Any]:
    """
    Verify Craigslist listings are still active by checking their URLs.

    Args:
        sheets_client: SheetsClient instance
        max_checks: Maximum number of URLs to check (rate limiting)
        cache: Optional FreshnessCache to avoid repeated HTTP requests

    Returns:
        Dict with verification statistics
    """
    logger.info("Verifying listing freshness...")

    stats = {
        "expired_count": 0,
        "active_count": 0,
        "unknown_count": 0,
        "skipped_count": 0,
        "cached_count": 0,
    }

    all_rows = sheets_client.read_all()
    checked = 0

    for i, row in enumerate(all_rows):
        url = row.get("URL", "")
        status = row.get("Status", "")

        # Skip already unavailable or non-Craigslist
        if status == "UNAVAILABLE" or "craigslist.org" not in url:
            stats["skipped_count"] += 1
            continue

        if checked >= max_checks:
            break

        # Check cache first
        if cache and not cache.needs_check(url):
            cached_result = cache.get(url)
            stats["cached_count"] += 1
            if cached_result is False:
                stats["expired_count"] += 1
                sheets_client.update_listing(url, {"Status": "UNAVAILABLE"})
                logger.info(f"Marked expired (cached): {url[:60]}...")
            else:
                stats["active_count"] += 1
            continue

        result = check_craigslist_freshness(url)
        checked += 1

        # Cache the result
        if cache:
            is_fresh = result == FreshnessResult.ACTIVE
            if result != FreshnessResult.UNKNOWN:
                cache.set(url, is_fresh)

        if result == FreshnessResult.EXPIRED:
            stats["expired_count"] += 1
            sheets_client.update_listing(url, {"Status": "UNAVAILABLE"})
            logger.info(f"Marked expired: {url[:60]}...")
        elif result == FreshnessResult.ACTIVE:
            stats["active_count"] += 1
        else:
            stats["unknown_count"] += 1

    logger.info(
        f"Freshness check: {stats['expired_count']} expired, {stats['active_count']} active, {stats['skipped_count']} skipped, {stats['cached_count']} cached"
    )

    if stats["expired_count"] > 0:
        sheets_client.flush_updates()

    return stats


def mark_stale_listings(sheets_client: SheetsClient, today: str) -> None:
    """Mark listings not seen recently as stale.

    Args:
        sheets_client: SheetsClient instance
        today: Today's date in ISO format (YYYY-MM-DD)
    """
    all_rows = sheets_client.read_all()
    today_dt = datetime.fromisoformat(today)

    for row in all_rows:
        last_seen = row.get("Last Seen", "")
        if not last_seen:
            continue

        try:
            last_seen_dt = datetime.fromisoformat(last_seen)
            days_missing = (today_dt - last_seen_dt).days

            if days_missing >= 14:
                sheets_client.update_listing(row["URL"], {"Status": "UNAVAILABLE"})
            elif days_missing >= 7:
                sheets_client.update_listing(row["URL"], {"Status": "POSSIBLY STALE"})
        except ValueError:
            pass
