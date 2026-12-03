"""Zillow search functions via Apify."""

import json
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from src.models.listing_mode import ListingMode, is_valid_mode
from src.scrapers.zillow.budget import (
    COST_PER_DETAIL,
    COST_PER_LISTING,
    COST_PER_SEARCH_RESULT,
    SpendLimitExceeded,
    get_affordable_listings,
    get_remaining_budget,
    get_session_spend,
    reset_session_spend,
    track_spend,
)
from src.scrapers.zillow.client import get_client
from src.scrapers.zillow.normalizer import get_normalizer
from src.scrapers.zillow.search_backends import get_search_backend

# Re-export for backwards compatibility
__all__ = [
    "SpendLimitExceeded",
    "COST_PER_SEARCH_RESULT",
    "COST_PER_DETAIL",
    "COST_PER_LISTING",
    "reset_session_spend",
    "get_session_spend",
    "get_remaining_budget",
    "get_affordable_listings",
    "scrape_zillow_by_zip",
    "scrape_zillow_multi_zip",
    "build_zillow_search_url",
]


def _resolve_listing_mode(
    listing_mode: ListingMode | None,
    for_rent: bool | None,
) -> ListingMode:
    """Reconcile the new `listing_mode` param with the legacy `for_rent` kwarg.

    Rules:
      - Both unspecified → "rent" (legacy default).
      - Only `for_rent` set → True→"rent", False→"buy".
      - Only `listing_mode` set → use it (validated).
      - Both set → must agree; otherwise raise ValueError.
    """
    if listing_mode is None and for_rent is None:
        return "rent"
    if listing_mode is None:
        return "rent" if for_rent else "buy"
    if not is_valid_mode(listing_mode):
        raise ValueError(
            f"invalid listing_mode: {listing_mode!r} (must be one of rent/buy/sold)"
        )
    if for_rent is None:
        return listing_mode
    derived = "rent" if for_rent else "buy"
    if derived != listing_mode:
        raise ValueError(
            f"conflict: listing_mode={listing_mode!r} but for_rent={for_rent!r} "
            f"(would imply {derived!r}). Pass only one."
        )
    return listing_mode


def build_zillow_search_url(
    location: str,
    listing_mode: ListingMode | None = None,
    *,
    for_rent: bool | None = None,
) -> str:
    """
    Build a Zillow search URL with searchQueryState for a location.

    Args:
        location: City and state, e.g. "Oakdale, CA"
        listing_mode: "rent", "buy", or "sold". Preferred over `for_rent`.
        for_rent: Deprecated. If True, search rentals; if False, for sale.

    Returns:
        Full Zillow URL with searchQueryState parameter
    """
    mode = _resolve_listing_mode(listing_mode, for_rent)
    parts = location.split(", ")
    city = parts[0].lower().replace(" ", "-")
    state = parts[1].lower() if len(parts) > 1 else "ca"

    if mode == "sold":
        filter_state = {
            "isRecentlySold": {"value": True},
            "isForSaleByAgent": {"value": False},
            "isForSaleByOwner": {"value": False},
            "isNewConstruction": {"value": False},
            "isComingSoon": {"value": False},
            "isAuction": {"value": False},
            "isForSaleForeclosure": {"value": False},
        }
        path = "sold"
    else:
        filter_state = {
            "isForRent": {"value": mode == "rent"},
            "isForSaleByAgent": {"value": False},
            "isForSaleByOwner": {"value": False},
            "isNewConstruction": {"value": False},
            "isComingSoon": {"value": False},
            "isAuction": {"value": False},
            "isForSaleForeclosure": {"value": False},
        }
        # Legacy URL path: always /rentals/ regardless of buy vs rent.
        # Preserved for backwards compatibility (only the filterState changes for buy).
        path = "rentals"

    search_query_state = {
        "isMapVisible": True,
        "filterState": filter_state,
        "isListVisible": True,
    }

    encoded_state = urllib.parse.quote(json.dumps(search_query_state))
    base_url = f"https://www.zillow.com/{city}-{state}/{path}/"
    return f"{base_url}?searchQueryState={encoded_state}"


def scrape_zillow_by_zip(
    zip_code: str,
    token: str | None = None,
    max_items: int = 100,
    for_rent: bool | None = None,
    listing_mode: ListingMode | None = None,
    use_cache: bool = True,
    fetch_details: bool = False,
    dry_run: bool = False,
    force_refresh: bool = False,
    max_spend: float | None = None,
    **filters,
) -> list[dict]:
    """
    Scrape Zillow rental listings by zip code.

    Uses unified ListingCache - only fetches listings not already cached.
    Supports incremental search expansion.

    COST WARNING: Search is billed per RESULT RETURNED (~$0.002/item).
    A typical zip returns 100-200 results = $0.20-0.40 per search!

    Args:
        zip_code: 5-digit zip code, e.g. "80001"
        token: Apify API token (or set APIFY_TOKEN env var)
        max_items: Maximum listings to return
        for_rent: DEPRECATED. Use listing_mode instead. If True, rentals; False, for-sale.
        listing_mode: One of "rent", "buy", "sold". Preferred over for_rent.
        use_cache: If True, check/update local cache (STRONGLY RECOMMENDED)
        fetch_details: If True, fetch full details for each listing (~$0.003/item)
        dry_run: If True, estimate costs without making API calls
        force_refresh: Must be True to bypass cache (safety guard)
        max_spend: Maximum dollars to spend in this session (None = unlimited)
        **filters: Additional Apify actor filters (priceMin, priceMax, etc.)

    Returns:
        List of listing dicts with address, price, beds, baths, photos, etc.

    Raises:
        SpendLimitExceeded: If max_spend limit is reached during scraping.
    """
    from src.cache.listing_cache import ListingCache

    mode = _resolve_listing_mode(listing_mode, for_rent)

    listing_cache = ListingCache()
    normalize_zillow_listing = get_normalizer()

    price_min = filters.get("priceMin", 0)
    price_max = filters.get("priceMax", 10000)

    # Check cache and get uncovered ranges
    if use_cache and not force_refresh:
        gaps = listing_cache.get_uncovered_ranges(
            "zillow", zip_code, price_min, price_max, listing_mode=mode
        )

        if not gaps:
            return _get_cached_listings(
                listing_cache,
                zip_code,
                price_min,
                price_max,
                fetch_details,
                token,
                use_cache,
                dry_run,
                max_spend,
                listing_mode=mode,
            )

        print(
            f"[CACHE PARTIAL] Need to fetch {len(gaps)} price range(s) for {zip_code}"
        )
        for gap in gaps:
            print(f"  - ${gap['price_min']}-${gap['price_max']}")
    else:
        gaps = [{"price_min": price_min, "price_max": price_max}]

    # Safety guard
    if not use_cache and not force_refresh:
        estimated_cost = max_items * 0.002
        raise ValueError(
            "use_cache=False requires force_refresh=True to confirm you want to pay for a fresh API call. "
            f"Estimated cost: ${estimated_cost:.2f}"
        )

    # Fetch each uncovered range
    _fetch_gaps(
        gaps,
        zip_code,
        token,
        max_items,
        mode,
        filters,
        listing_cache,
        normalize_zillow_listing,
        dry_run,
        max_spend,
    )

    if dry_run:
        return _get_cached_listings(
            listing_cache,
            zip_code,
            price_min,
            price_max,
            fetch_details=False,
            token=token,
            use_cache=use_cache,
            dry_run=True,
            max_spend=max_spend,
            listing_mode=mode,
        )

    # Get all cached listings for the full requested range
    return _get_cached_listings(
        listing_cache,
        zip_code,
        price_min,
        price_max,
        fetch_details,
        token,
        use_cache,
        dry_run,
        max_spend,
        listing_mode=mode,
    )


def _get_cached_listings(
    listing_cache,
    zip_code: str,
    price_min: int,
    price_max: int,
    fetch_details: bool,
    token: str | None,
    use_cache: bool,
    dry_run: bool,
    max_spend: float | None = None,
    listing_mode: ListingMode = "rent",
) -> list[dict]:
    """Get listings from cache, optionally fetching details."""
    cached_listings = listing_cache.get_all_listings(listing_mode=listing_mode)
    cached_listings = [
        l
        for l in cached_listings
        if l.get("price") and price_min <= l["price"] <= price_max
    ]
    print(f"[CACHE HIT] Returning {len(cached_listings)} cached listings")

    if fetch_details and cached_listings:
        # Lazy import to avoid circular dependency
        from src.scrapers.zillow.details import scrape_zillow_details

        cached_listings = scrape_zillow_details(
            cached_listings,
            token=token,
            use_cache=use_cache,
            dry_run=dry_run,
            max_spend=max_spend,
        )

    return cached_listings


def _fetch_gaps(
    gaps: list[dict],
    zip_code: str,
    token: str | None,
    max_items: int,
    listing_mode: ListingMode,
    filters: dict,
    listing_cache,
    normalize_zillow_listing,
    dry_run: bool,
    max_spend: float | None = None,
):
    """Fetch listings for uncovered price ranges."""
    backend = get_search_backend()
    client = None

    for gap in gaps:
        gap_price_min = gap["price_min"]
        gap_price_max = gap["price_max"]

        if dry_run:
            print(f"[DRY RUN] Would fetch {zip_code} ${gap_price_min}-${gap_price_max}")
            continue

        # Check budget and cap maxItems to what we can afford (search + details)
        affordable = get_affordable_listings(max_spend)
        if affordable is not None:
            assert max_spend is not None  # affordable is only set when max_spend exists
            if affordable <= 0:
                print(f"[BUDGET] No budget remaining for {zip_code} - skipping")
                raise SpendLimitExceeded(get_session_spend(), max_spend)
            effective_max = min(max_items, affordable)
            if effective_max < max_items:
                print(
                    f"[BUDGET] Capping results to {effective_max} (can afford {affordable}, requested {max_items})"
                )
        else:
            effective_max = max_items

        if client is None:
            client = get_client(token)

        # Calculate incremental days filter based on last search time
        days_filter = listing_cache.get_incremental_days_filter("zillow", zip_code)
        last_search = listing_cache.get_last_search_time("zillow", zip_code)
        if last_search:
            days_ago = (datetime.now() - last_search).days
            print(
                f"[INCREMENTAL] Last search {days_ago}d ago, using daysOnZillow={days_filter!r}"
            )
        else:
            print(
                f"[FULL SEARCH] No previous search, using daysOnZillow={days_filter!r}"
            )

        print(
            f"[API CALL] Fetching {zip_code} ${gap_price_min}-${gap_price_max} (max {effective_max} results)"
        )

        # Build actor-specific input via backend
        operation = listing_mode
        extra_filters = {k: v for k, v in filters.items()
                         if k not in ("priceMin", "priceMax", "daysOnZillow")}
        run_input = backend.build_input(
            zip_code=zip_code,
            operation=operation,
            max_items=effective_max,
            price_min=gap_price_min,
            price_max=gap_price_max,
            days_filter=days_filter,
            extra_filters=extra_filters,
        )

        run = client.actor(backend.name).call(run_input=run_input)
        if run is None:
            raise RuntimeError(f"Apify {backend.name} search call returned None")
        raw_items = client.dataset(run["defaultDatasetId"]).list_items().items

        # Normalize raw results to flat format via backend
        raw_items = backend.normalize_results(raw_items)

        actual_cost = len(raw_items) * backend.cost_per_result
        print(
            f"[API DONE] Got {len(raw_items)} results - search cost ${actual_cost:.2f}"
        )

        # Track search spend (detail cost tracked separately when details fetched)
        track_spend(
            actual_cost, None
        )  # Don't raise here - we'll check affordable listings next iteration
        remaining = get_remaining_budget(max_spend)
        print(
            f"[SPEND] Session: ${get_session_spend():.2f}"
            + (f" (${remaining:.2f} remaining)" if remaining is not None else "")
        )

        # Mode-appropriate status filtering
        if listing_mode == "rent":
            items = [i for i in raw_items if i.get("statusType") == "FOR_RENT"]
            print(
                f"[FILTERED] {len(items)} rentals (discarded {len(raw_items) - len(items)} non-rent listings)"
            )
        else:
            # buy / sold: trust the actor's mode filter, don't post-filter
            items = raw_items

        # Limit items to what we can afford details for
        # (Apify sometimes returns more than maxItems, so we need to cap here too)
        if max_spend is not None:
            remaining = get_remaining_budget(max_spend)
            affordable_details = int(remaining / COST_PER_DETAIL) if remaining else 0
            if affordable_details < len(items):
                print(
                    f"[BUDGET] Can only afford details for {affordable_details}/{len(items)} listings - capping"
                )
                items = items[:affordable_details]

        # Cache each listing — stamp with listing_mode so cache reads filter cleanly
        cached_count = 0
        for item in items:
            normalized = normalize_zillow_listing(item)
            if not normalized.get("listing_mode"):
                normalized["listing_mode"] = listing_mode
            if normalized.get("address") and normalized.get("city"):
                listing_cache.set_listing(normalized)
                cached_count += 1

        print(f"[CACHED] {cached_count} listings saved to ListingCache")

        # Mark search as done — record listing_mode (and legacy for_rent for back-compat reads)
        listing_cache.mark_search_done(
            "zillow",
            zip_code,
            count=len(items),
            price_min=gap_price_min,
            price_max=gap_price_max,
            listing_mode=listing_mode,
            for_rent=(listing_mode == "rent"),
        )


def scrape_zillow_multi_zip(
    zip_codes: list[str],
    token: str | None = None,
    max_items_per_zip: int = 100,
    for_rent: bool | None = None,
    listing_mode: ListingMode | None = None,
    fetch_details: bool = True,
    use_cache: bool = True,
    max_workers: int = 3,
    max_spend: float | None = None,
    **filters,
) -> dict[str, list[dict]]:
    """
    Scrape Zillow rentals for multiple zip codes in parallel.

    Args:
        zip_codes: List of 5-digit zip codes
        token: Apify API token (or set APIFY_TOKEN env var)
        max_items_per_zip: Maximum listings per zip code
        fetch_details: If True, fetch full details (~$0.003/listing)
        use_cache: If True, check/update local cache
        max_workers: Number of parallel workers (default 3)
        max_spend: Maximum dollars to spend in this session (None = unlimited)
        **filters: Additional Apify filters (priceMax, bedsMin, etc.)

    Returns:
        Dict mapping zip code to list of listings

    Raises:
        SpendLimitExceeded: If max_spend limit is reached during scraping.
    """
    mode = _resolve_listing_mode(listing_mode, for_rent)
    results = {}

    def scrape_one_zip(zip_code: str):
        try:
            listings = scrape_zillow_by_zip(
                zip_code,
                token=token,
                max_items=max_items_per_zip,
                listing_mode=mode,
                use_cache=use_cache,
                fetch_details=fetch_details,
                max_spend=max_spend,
                **filters,
            )
            return zip_code, listings, None
        except SpendLimitExceeded as e:
            print(f"[SPEND LIMIT] Stopped at {zip_code}: {e}")
            return zip_code, [], e
        except Exception as e:
            print(f"Error scraping {zip_code}: {e}")
            return zip_code, [], None

    # Use sequential processing when there's a spend limit (can't track spend across threads safely)
    if max_spend is not None:
        print(f"[SPEND LIMIT] Running sequentially with ${max_spend:.2f} limit")
        for zip_code in zip_codes:
            zip_code, listings, spend_error = scrape_one_zip(zip_code)
            results[zip_code] = listings
            if listings:
                print(f"Completed {zip_code}: {len(listings)} rentals")
            if spend_error:
                print(
                    f"[SPEND LIMIT] Stopping early - spent ${get_session_spend():.2f}"
                )
                break
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(scrape_one_zip, z): z for z in zip_codes}

            for future in as_completed(futures):
                zip_code, listings, _ = future.result()
                results[zip_code] = listings
                print(f"Completed {zip_code}: {len(listings)} rentals")

    total = sum(len(v) for v in results.values())
    print(
        f"\nTotal: {total} rentals across {len(results)} zip codes (spent ${get_session_spend():.2f})"
    )

    return results
