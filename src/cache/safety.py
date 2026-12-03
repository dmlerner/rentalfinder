"""Safety utilities for cache operations.

IMPORTANT: The listing cache costs money to regenerate ($0.005/listing via Apify).
Never clear it without explicit confirmation.
"""

import sys


def confirm_destructive_action(
    action: str,
    item_count: int,
    estimated_cost: float | None = None,
    force: bool = False,
) -> bool:
    """Require explicit confirmation for destructive cache operations.

    Args:
        action: Description of what will be done (e.g., "clear listing cache")
        item_count: Number of items affected
        estimated_cost: Estimated cost in dollars to regenerate (if known)
        force: If True, skip confirmation (for scripted use with explicit --force)

    Returns:
        True if confirmed, False otherwise
    """
    if force:
        return True

    print(f"\n{'=' * 60}")
    print("WARNING: DESTRUCTIVE ACTION")
    print(f"{'=' * 60}")
    print(f"Action: {action}")
    print(f"Items affected: {item_count}")
    if estimated_cost is not None:
        print(f"Estimated cost to regenerate: ${estimated_cost:.2f}")
    print(f"{'=' * 60}")
    print()

    CONFIRMATION_PHRASE = "yes i know this is going to cost real money and the user may be angry i have good reasons and their explicit permission FUCK FUCK FUCK I BETTER BE CAREFUL"

    print(f"To confirm, type exactly:\n{CONFIRMATION_PHRASE}\n")

    try:
        response = input("> ")
        if response.strip() == CONFIRMATION_PHRASE:
            return True
        else:
            print("\nConfirmation phrase did not match. Cancelled.")
            return False
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return False


def clear_listing_cache(force: bool = False) -> int:
    """Clear the listing cache with safety confirmation.

    Args:
        force: Skip confirmation (DANGEROUS - only use in scripts with explicit --force)

    Returns:
        Number of files deleted, or -1 if cancelled
    """
    from src.cache.listing_cache import ListingCache

    cache = ListingCache()
    cache_dir = cache.cache_dir

    # Count files (excluding metadata files starting with _)
    listing_files = [f for f in cache_dir.glob("*.json") if not f.name.startswith("_")]
    count = len(listing_files)

    if count == 0:
        print("Cache is already empty.")
        return 0

    # Estimate regeneration cost at $0.005/listing
    estimated_cost = count * 0.005

    if not confirm_destructive_action(
        action="Clear listing cache (DELETE ALL CACHED LISTINGS)",
        item_count=count,
        estimated_cost=estimated_cost,
        force=force,
    ):
        return -1

    # Actually delete
    deleted = 0
    for f in listing_files:
        f.unlink()
        deleted += 1

    # Clear search history too
    cache._searches = {"searches": []}
    cache._save_searches()

    print(f"Deleted {deleted} cache files and cleared search history.")
    return deleted


def clear_search_history(force: bool = False) -> bool:
    """Clear search history (allows re-searching all zip codes).

    This is less destructive than clearing the full cache - listings
    are preserved, but searches will be re-run (incremental mode will
    still save money by using daysOnZillow filter).

    Args:
        force: Skip confirmation

    Returns:
        True if cleared, False if cancelled
    """
    from src.cache.listing_cache import ListingCache

    cache = ListingCache()
    search_count = len(cache._searches.get("searches", []))

    if search_count == 0:
        print("Search history is already empty.")
        return True

    if not confirm_destructive_action(
        action="Clear search history (will re-search all zip codes)",
        item_count=search_count,
        estimated_cost=None,  # Depends on how old searches are
        force=force,
    ):
        return False

    cache._searches = {"searches": []}
    cache._save_searches()
    print(f"Cleared {search_count} search records.")
    return True


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Cache safety utilities",
        epilog="WARNING: These operations are destructive and may cost money to undo!",
    )
    parser.add_argument(
        "--clear-cache",
        action="store_true",
        help="Clear the entire listing cache (DANGEROUS)",
    )
    parser.add_argument(
        "--clear-searches",
        action="store_true",
        help="Clear search history only (less dangerous)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Skip confirmation prompts (VERY DANGEROUS)",
    )
    args = parser.parse_args()

    if args.clear_cache:
        result = clear_listing_cache(force=args.force)
        sys.exit(0 if result >= 0 else 1)
    elif args.clear_searches:
        result = clear_search_history(force=args.force)
        sys.exit(0 if result else 1)
    else:
        parser.print_help()
