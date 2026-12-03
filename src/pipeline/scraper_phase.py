"""Scraper phase: collect listings from Zillow API.

Supports both batch and streaming modes:
- Batch mode: scrape_all_sources() returns all listings at once
- Streaming mode: scrape_all_sources_stream() yields listings as each zip completes
"""

import logging
from collections.abc import Generator

from src.pipeline.apify_normalizer import normalize_zillow_listing
from src.scrapers.apify_scraper import scrape_zillow_by_zip
from src.scrapers.zillow.budget import (
    SpendLimitExceeded,
    get_session_spend,
    reset_session_spend,
)

logger = logging.getLogger(__name__)

# Hard-fail policy: zip codes MUST be provided per-user (via DB or CLI).
# We deliberately do not carry a DEFAULT_ZIP_CODES fallback — silently scraping
# the wrong area is worse than refusing to run. To populate zip codes for a
# new user, run: python scripts/discover_zips.py --user <user_id>
DEFAULT_ZIP_CODES: list[str] = []  # kept for back-compat; never used


def scrape_all_sources(
    target_cities: list[str],
    max_price: int,
    zip_codes: list[str] | None = None,
    max_spend: float | None = None,
    for_rent: bool | None = None,
    listing_mode: str | None = None,
    sold_lookback: str | None = None,
) -> tuple[list[dict], list[str]]:
    """
    Scrape listings from Zillow API.

    Args:
        target_cities: List of cities to search (used for filtering results)
        max_price: Maximum monthly rent
        zip_codes: REQUIRED list of zip codes to search. Empty/None raises
            ValueError — there's no silent fallback to a generic default.
        max_spend: Maximum dollars to spend on API calls (None = unlimited)

    Returns:
        Tuple of (listings, errors)

    Raises:
        ValueError: if zip_codes is None or empty.
    """
    if not zip_codes:
        raise ValueError(
            "scrape_all_sources requires zip_codes; got "
            f"{zip_codes!r}. Populate per-user zips via "
            "scripts/discover_zips.py --user <id> or pass --zip-codes on the CLI."
        )

    all_listings = []
    all_errors = []

    # Reset spend tracking at start of scrape session
    reset_session_spend()
    if max_spend is not None:
        logger.info(f"Spend limit: ${max_spend:.2f}")

    zips_to_search = zip_codes

    # Zillow (Apify) - by zip code
    zillow_listings, zillow_errors = _scrape_zillow(
        zips_to_search,
        max_price,
        max_spend,
        for_rent=for_rent,
        listing_mode=listing_mode,
        sold_lookback=sold_lookback,
    )
    all_listings.extend(zillow_listings)
    all_errors.extend(zillow_errors)
    logger.info(
        f"Zillow: {len(zillow_listings)} listings (spent ${get_session_spend():.2f})"
    )

    # Dedupe by URL
    seen_urls = set()
    deduped = []
    for listing in all_listings:
        url = listing.get("url")
        if url and url not in seen_urls:
            seen_urls.add(url)
            deduped.append(listing)

    logger.info(f"Total: {len(deduped)} unique listings from {len(all_listings)} raw")
    return deduped, all_errors


def _scrape_zillow(
    zip_codes: list[str],
    max_price: int,
    max_spend: float | None = None,
    for_rent: bool | None = None,
    listing_mode: str | None = None,
    sold_lookback: str | None = None,
) -> tuple[list[dict], list[str]]:
    """
    Scrape Zillow using Apify.

    Args:
        zip_codes: List of zip codes to search
        max_price: Maximum monthly rent
        max_spend: Maximum dollars to spend on API calls (None = unlimited)

    Returns:
        Tuple of (listings, errors)
    """
    from src.scrapers.zillow.search import _resolve_listing_mode

    mode = _resolve_listing_mode(listing_mode, for_rent)
    listings = []
    errors = []

    # Phase 1: Search all zips (no details yet — avoids redundant detail fetches
    # since all zips return the same global listing pool after search_zip removal)
    for zip_code in zip_codes:
        try:
            logger.info(f"Scraping Zillow via Apify ({mode}): {zip_code}")

            # Rent has a $800 price floor to filter out junk listings;
            # buy/sold start at 0.
            price_min = 800 if mode == "rent" else 0

            extra: dict[str, str] = {}
            if mode == "sold":
                extra["maxSoldDate"] = sold_lookback or "3m"

            raw_listings = scrape_zillow_by_zip(
                zip_code=zip_code,
                max_items=50,
                use_cache=True,
                fetch_details=False,
                priceMax=max_price,
                priceMin=price_min,
                max_spend=max_spend,
                listing_mode=mode,
                **extra,
            )

            for raw in raw_listings:
                try:
                    if raw.get("listing_id"):
                        if raw.get("url"):
                            listings.append(raw)
                    else:
                        normalized = normalize_zillow_listing(raw)
                        if normalized and normalized.get("url"):
                            listings.append(normalized)
                except Exception as e:
                    logger.warning(f"Failed to normalize Zillow listing: {e}")

        except SpendLimitExceeded as e:
            logger.warning(f"Spend limit reached during {zip_code}: {e}")
            errors.append(f"Spend limit reached: {e}")
            break
        except Exception as e:
            error_msg = f"Zillow Apify error for {zip_code}: {e}"
            logger.error(error_msg)
            errors.append(error_msg)

    # Phase 2: Single detail fetch pass for all listings at once
    if listings:
        try:
            from src.scrapers.zillow.details import scrape_zillow_details

            logger.info(f"Fetching details for {len(listings)} listings (single pass)")
            listings = scrape_zillow_details(
                listings,
                use_cache=True,
                max_spend=max_spend,
            )
        except SpendLimitExceeded as e:
            logger.warning(f"Spend limit reached during detail fetch: {e}")
            errors.append(f"Spend limit reached: {e}")

    return listings, errors


def scrape_all_sources_stream(
    target_cities: list[str],
    max_price: int,
    zip_codes: list[str] | None = None,
    max_spend: float | None = None,
    for_rent: bool | None = None,
    listing_mode: str | None = None,
    max_workers: int = 4,
) -> Generator[dict, None, tuple[int, list[str]]]:
    """
    Streaming version: yield listings as each zip code completes.

    Zips are scraped in parallel (max_workers threads). Each worker calls the
    Apify actor for its assigned zip; results flow back through a thread-safe
    queue so the main thread can normalize + yield them while other workers
    are still running. Downstream phases (enrich, Claude analysis) overlap
    with scraping the same way they did in the serial version.

    Thread safety: track_spend / get_session_spend hold a lock in
    src.scrapers.zillow.budget, so the per-listing detail charges from
    concurrent workers race-free against the shared cap. The 'seen_urls'
    dedup set lives only on the main thread (only the yielding loop touches
    it), so no extra lock is needed there.

    Args:
        target_cities: List of cities to search (used for filtering results)
        max_price: Maximum monthly rent
        zip_codes: REQUIRED list of zip codes to search. Empty/None raises
            ValueError — there's no silent fallback.
        max_spend: Maximum dollars to spend on API calls (None = unlimited)
        max_workers: Parallel zip workers. Default 4 ≈ 3-4× speedup over
            serial. Each worker spawns its own Apify actor instance, which
            is fine — Apify accepts concurrent runs.

    Yields:
        Individual listing dicts as they are scraped (order is by
        worker-completion, NOT input zip order — downstream stages don't
        depend on order).

    Returns:
        Tuple of (total_count, errors) after generator exhausted

    Raises:
        ValueError: if zip_codes is None or empty.
    """
    if not zip_codes:
        raise ValueError(
            "scrape_all_sources_stream requires zip_codes; got "
            f"{zip_codes!r}. Populate per-user zips via "
            "scripts/discover_zips.py --user <id> or pass --zip-codes on the CLI."
        )
    from concurrent.futures import ThreadPoolExecutor

    from src.scrapers.zillow.search import _resolve_listing_mode

    mode = _resolve_listing_mode(listing_mode, for_rent)
    errors: list[str] = []
    seen_urls: set[str] = set()
    count = 0

    reset_session_spend()
    if max_spend is not None:
        logger.info(f"Spend limit: ${max_spend:.2f}")
    logger.info(
        f"Parallel zip scrape: {len(zip_codes)} zips, {max_workers} workers"
    )

    price_min = 800 if mode == "rent" else 0

    def _scrape_one(zip_code: str) -> tuple[str, list[dict], str | None]:
        """Worker: scrape one zip. Returns (zip, raw_listings, error_kind).

        error_kind: None on success, 'spend_limit' for SpendLimitExceeded
        (signal to caller to abort the pool), or 'error: <msg>' for any
        other exception (logged + recorded, pool continues).
        """
        try:
            logger.info(f"Scraping Zillow via Apify ({mode}): {zip_code}")
            raw_listings = scrape_zillow_by_zip(
                zip_code=zip_code,
                max_items=50,
                use_cache=True,
                fetch_details=True,
                priceMax=max_price,
                priceMin=price_min,
                max_spend=max_spend,
                listing_mode=mode,
            )
            return zip_code, raw_listings, None
        except SpendLimitExceeded as e:
            return zip_code, [], f"spend_limit: {e}"
        except Exception as e:
            return zip_code, [], f"error: {e}"

    spend_limit_hit = False
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_scrape_one, z) for z in zip_codes]
        # Pull results as workers finish (any order).
        from concurrent.futures import as_completed
        for future in as_completed(futures):
            zip_code, raw_listings, err = future.result()
            if err and err.startswith("spend_limit"):
                logger.warning(f"Spend limit reached during {zip_code}: {err}")
                errors.append(f"Spend limit reached during {zip_code}: {err}")
                spend_limit_hit = True
                # Drain whatever this worker did get, then break.
                for raw in raw_listings:
                    try:
                        listing = raw if raw.get("listing_id") else normalize_zillow_listing(raw)
                        if listing and listing.get("url") and listing["url"] not in seen_urls:
                            seen_urls.add(listing["url"])
                            count += 1
                            yield listing
                    except Exception as e:
                        logger.warning(f"Failed to normalize Zillow listing: {e}")
                # Cancel everything still pending. Already-running workers
                # will finish what they've started; their results get
                # discarded below.
                for f in futures:
                    f.cancel()
                break
            if err:
                logger.error(f"Zillow Apify error for {zip_code}: {err}")
                errors.append(f"Zillow Apify error for {zip_code}: {err}")
                continue

            for raw in raw_listings:
                try:
                    listing = raw if raw.get("listing_id") else normalize_zillow_listing(raw)
                    if listing and listing.get("url"):
                        url = listing["url"]
                        if url not in seen_urls:
                            seen_urls.add(url)
                            count += 1
                            yield listing
                except Exception as e:
                    logger.warning(f"Failed to normalize Zillow listing: {e}")

            logger.info(
                f"  Zip {zip_code}: yielded {len(raw_listings)} listings "
                f"(spent ${get_session_spend():.2f})"
            )

    if spend_limit_hit:
        logger.info(
            f"Streaming scrape stopped at spend cap: {count} unique listings"
        )
    else:
        logger.info(f"Streaming scrape complete: {count} unique listings")
    return count, errors
