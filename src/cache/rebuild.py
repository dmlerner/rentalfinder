"""Rebuild listing cache from database.

Use this to recover cache after accidental deletion or corruption.
"""

from datetime import date, datetime
from typing import Any

from src.cache.listing_cache import ListingCache
from src.database import ListingDatabase


def _serialize_for_json(obj: Any) -> Any:
    """Convert non-JSON-serializable objects to strings."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _prepare_listing_for_cache(listing: dict[str, Any]) -> dict[str, Any]:
    """Convert a database listing to cache-compatible format.

    Handles date objects and other non-JSON-serializable types.
    """
    result = {}
    for key, value in listing.items():
        if isinstance(value, (date, datetime)):
            result[key] = value.isoformat()
        else:
            result[key] = value
    return result


def rebuild_cache_from_db(
    db: ListingDatabase | None = None,
    cache: ListingCache | None = None,
    only_detailed: bool = True,
    verbose: bool = True,
) -> dict[str, int]:
    """Rebuild the listing cache from the database.

    Args:
        db: Database instance (creates new one if None)
        cache: Cache instance (creates new one if None)
        only_detailed: If True, only cache listings with description or gallery
        verbose: If True, print progress

    Returns:
        Dict with stats: {'total': N, 'cached': M, 'skipped': K}
    """
    if db is None:
        db = ListingDatabase()
    if cache is None:
        cache = ListingCache()

    db_listings = db.get_listings()

    if verbose:
        print(f"Rebuilding cache from {len(db_listings)} database listings...")

    stats = {"total": len(db_listings), "cached": 0, "skipped": 0}

    for listing in db_listings:
        # Check if listing has details
        has_desc = bool(listing.get("description"))
        img_urls = listing.get("image_urls", "")
        has_gallery = len(img_urls.split(",")) > 1 if img_urls else False

        if only_detailed and not (has_desc or has_gallery):
            stats["skipped"] += 1
            continue

        # Prepare for JSON serialization
        cache_listing = _prepare_listing_for_cache(listing)

        # Cache it
        cache.set_listing(cache_listing)
        stats["cached"] += 1

    if verbose:
        print(f"Cached {stats['cached']} listings, skipped {stats['skipped']}")

    return stats


def verify_cache_integrity(
    db: ListingDatabase | None = None,
    cache: ListingCache | None = None,
) -> dict[str, Any]:
    """Verify cache matches database for detailed listings.

    Returns:
        Dict with verification results
    """
    if db is None:
        db = ListingDatabase()
    if cache is None:
        cache = ListingCache()

    db_listings = db.get_listings()

    results = {
        "db_total": len(db_listings),
        "db_detailed": 0,
        "cache_total": 0,
        "missing_from_cache": [],
        "ok": True,
    }

    cache_listings = cache.get_all_listings()
    results["cache_total"] = len(cache_listings)

    # Build cache lookup by address+city
    cache_lookup = {}
    for l in cache_listings:
        key = (l.get("address", "").lower(), l.get("city", "").lower())
        cache_lookup[key] = l

    for listing in db_listings:
        has_desc = bool(listing.get("description"))
        img_urls = listing.get("image_urls", "")
        has_gallery = len(img_urls.split(",")) > 1 if img_urls else False

        if has_desc or has_gallery:
            results["db_detailed"] += 1
            key = (listing.get("address", "").lower(), listing.get("city", "").lower())
            if key not in cache_lookup:
                results["missing_from_cache"].append(listing.get("url", key))
                results["ok"] = False

    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Rebuild listing cache from database")
    parser.add_argument("--verify", action="store_true", help="Verify cache integrity")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild cache from DB")
    parser.add_argument(
        "--all", action="store_true", help="Cache all listings, not just detailed"
    )
    args = parser.parse_args()

    if args.verify:
        results = verify_cache_integrity()
        print(f"DB total: {results['db_total']}")
        print(f"DB detailed: {results['db_detailed']}")
        print(f"Cache total: {results['cache_total']}")
        print(f"Missing: {len(results['missing_from_cache'])}")
        print(f"OK: {results['ok']}")
    elif args.rebuild:
        stats = rebuild_cache_from_db(only_detailed=not args.all)
        print(f"Done: {stats}")
    else:
        parser.print_help()
