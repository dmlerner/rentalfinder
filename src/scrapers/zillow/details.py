"""Fetch detailed Zillow listing information."""

from src.scrapers.zillow.budget import (
    COST_PER_DETAIL,
    get_remaining_budget,
    get_session_spend,
    track_spend,
)
from src.scrapers.zillow.client import get_client
from src.scrapers.zillow.normalizer import get_normalizer


def scrape_zillow_details(
    listings: list[dict],
    token: str | None = None,
    use_cache: bool = True,
    dry_run: bool = False,
    max_spend: float | None = None,
) -> list[dict]:
    """
    Fetch full details for Zillow listings.

    Uses ListingCache - merges detail data (photos, description) with existing
    cached data (price). Only fetches details for listings that don't already
    have them.

    Uses maxcopell/zillow-detail-scraper to get comprehensive data:
    - Full description
    - All photos
    - Pet policy
    - Amenities
    - Agent/broker info

    COST: $0.003 per listing ($3 per 1000)

    Args:
        listings: List of search results with 'detailUrl' or 'url' field
        token: Apify API token (or set APIFY_TOKEN env var)
        use_cache: If True, check/update individual listing cache
        dry_run: If True, estimate costs without making API calls
        max_spend: Maximum dollars to spend in this session (None = unlimited)

    Returns:
        List of detailed listing dicts

    Raises:
        SpendLimitExceeded: If max_spend limit would be exceeded.
    """
    if not listings:
        return []

    from src.cache.listing_cache import ListingCache

    listing_cache = ListingCache()
    normalize_zillow_listing = get_normalizer()

    # Check which listings need detail fetching
    to_fetch, already_detailed = _partition_listings(listings, listing_cache)

    if already_detailed:
        print(f"[CACHE HIT] {len(already_detailed)} listings already have details")

    if not to_fetch:
        print(
            f"[CACHE HIT] All {len(already_detailed)} details served from cache - $0.00"
        )
        return already_detailed

    # Build URLs to fetch
    urls_to_fetch, listing_by_url = _build_url_list(to_fetch)

    if not urls_to_fetch:
        return already_detailed

    # Cost estimate
    print(f"[CACHE MISS] {len(urls_to_fetch)} details not in cache")

    # Check spend limit and cap to what we can afford (partial fetch is better than none)
    if max_spend is not None:
        remaining = get_remaining_budget(max_spend)
        assert remaining is not None  # Always returns float when max_spend is not None
        if remaining <= 0:
            print(
                "[SPEND LIMIT] No budget remaining for detail fetch - returning without details"
            )
            return already_detailed + to_fetch

        affordable_count = int(remaining / COST_PER_DETAIL)
        if affordable_count < len(urls_to_fetch):
            print(
                f"[BUDGET] Can only afford {affordable_count}/{len(urls_to_fetch)} details - capping"
            )
            urls_to_fetch = urls_to_fetch[:affordable_count]

        if not urls_to_fetch:
            print(
                f"[BUDGET] Cannot afford any detail fetches (remaining: ${remaining:.2f})"
            )
            return already_detailed + to_fetch

    estimated_cost = len(urls_to_fetch) * COST_PER_DETAIL
    print(
        f"[COST WARNING] Detail fetch will cost ${estimated_cost:.2f} ({len(urls_to_fetch)} x ${COST_PER_DETAIL}/detail)"
    )

    if dry_run:
        print(
            f"[DRY RUN] Would fetch {len(urls_to_fetch)} details for ${estimated_cost:.2f}"
        )
        return already_detailed + to_fetch

    # Fetch details
    detailed_items = _fetch_details(urls_to_fetch, token, max_spend)

    # Cache the results
    _cache_details(detailed_items, listing_cache, normalize_zillow_listing)

    # Return merged results
    return _merge_results(already_detailed, to_fetch, listing_cache)


def _partition_listings(listings: list[dict], listing_cache) -> tuple:
    """Partition listings into those needing fetch and those already detailed.

    A listing is considered "already detailed" only if it has BOTH:
    - A description (for Claude analysis)
    - Multiple images (full gallery, not just the search thumbnail)

    Search results often have a single thumbnail image but no description.
    We need to fetch details to get the full gallery and description.
    """
    to_fetch = []
    already_detailed = []

    for listing in listings:
        address = listing.get("address") or listing.get("streetAddress", "")
        city = listing.get("city", "")
        state = listing.get("state", "CA")

        if not address or not city:
            url = listing.get("url") or listing.get("detailUrl")
            if url:
                to_fetch.append(listing)
            continue

        cached = listing_cache.get_listing(address, city, state)
        if cached:
            has_description = bool(cached.get("description"))
            # Check for multiple images (gallery) - single image is just search thumbnail
            image_urls = cached.get("image_urls", "")
            image_count = len(image_urls.split(",")) if image_urls else 0
            has_gallery = image_count > 1

            if has_description and has_gallery:
                already_detailed.append(cached)
            else:
                to_fetch.append(listing)
        else:
            to_fetch.append(listing)

    return to_fetch, already_detailed


def _build_url_list(listings: list[dict]) -> tuple:
    """Build list of URLs to fetch and mapping."""
    urls_to_fetch = []
    listing_by_url = {}

    for listing in listings:
        url = listing.get("url") or listing.get("detailUrl")
        if url:
            urls_to_fetch.append({"url": url})
            listing_by_url[url] = listing

    return urls_to_fetch, listing_by_url


def _fetch_details(
    urls_to_fetch: list[dict], token: str | None, max_spend: float | None = None
) -> list[dict]:
    """Fetch detailed data from Apify."""
    client = get_client(token)
    print(f"[API CALL] Fetching {len(urls_to_fetch)} Zillow details...")

    run_input = {"startUrls": urls_to_fetch}
    run = client.actor("maxcopell/zillow-detail-scraper").call(run_input=run_input)
    if run is None:
        raise RuntimeError("Apify detail scraper call returned None")
    detailed_items = client.dataset(run["defaultDatasetId"]).list_items().items

    actual_cost = len(detailed_items) * COST_PER_DETAIL
    print(f"[API DONE] Fetched {len(detailed_items)} details - cost ${actual_cost:.2f}")

    # Track the spend
    track_spend(
        actual_cost, None
    )  # Track but don't raise - we already committed to this fetch
    remaining = get_remaining_budget(max_spend)
    print(
        f"[SPEND] Session: ${get_session_spend():.2f}"
        + (f" (${remaining:.2f} remaining)" if remaining is not None else "")
    )

    return detailed_items


def _cache_details(detailed_items: list[dict], listing_cache, normalize_zillow_listing):
    """Cache detailed listing data."""
    cached_count = 0
    for item in detailed_items:
        normalized = normalize_zillow_listing(item)
        if normalized.get("address") and normalized.get("city"):
            listing_cache.set_listing(normalized)
            cached_count += 1

    print(f"[CACHED] {cached_count} details merged into ListingCache")


def _merge_results(
    already_detailed: list[dict], to_fetch: list[dict], listing_cache
) -> list[dict]:
    """Merge already detailed with newly fetched."""
    result = already_detailed.copy()

    for listing in to_fetch:
        address = listing.get("address") or listing.get("streetAddress", "")
        city = listing.get("city", "")
        state = listing.get("state", "CA")

        if address and city:
            cached = listing_cache.get_listing(address, city, state)
            if cached:
                result.append(cached)
            else:
                result.append(listing)
        else:
            result.append(listing)

    return result
