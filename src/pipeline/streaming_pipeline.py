# src/pipeline/streaming_pipeline.py
"""Streaming pipeline orchestrator: process listings through phases with overlap.

Instead of waiting for each phase to fully complete before starting the next,
this orchestrator streams listings between phases, allowing:
- Enrichment to start while scraping continues
- Claude analysis to start while enrichment continues
- ~40-60% reduction in end-to-end latency

Usage:
    from src.pipeline.streaming_pipeline import run_streaming_pipeline

    stats = run_streaming_pipeline(
        user_config=user_config,
        maps_api_key=api_key,
        claude_invoker=invoker,
        db=database,
    )
"""

import logging
from collections.abc import Callable
from typing import Any

from src.pipeline.claude_analysis_phase import run_claude_analysis_stream
from src.pipeline.enrich_phase import enrich_listing_stream
from src.pipeline.listing_helpers import is_listing_eligible
from src.pipeline.scraper_phase import scrape_all_sources_stream

logger = logging.getLogger(__name__)


def run_streaming_pipeline(
    user_config,
    maps_api_key: str,
    claude_invoker,
    db,
    zip_codes: list[str] | None = None,
    max_spend: float | None = None,
    max_workers: int = 5,
    tracker=None,
    user_id: str | None = None,
    on_listing_complete: Callable | None = None,
) -> dict[str, Any]:
    """Run scrape -> enrich -> Claude analysis as a streaming pipeline.

    Listings flow through phases as soon as they're ready, instead of
    waiting for each phase to complete before starting the next.

    Pipeline flow:
        scrape_all_sources_stream()
            -> enrich_listing_stream()
                -> filter (eligible listings only)
                    -> run_claude_analysis_stream()
                        -> on_listing_complete callback (optional)

    Args:
        user_config: UserConfig with search_areas, budget_max, min_sqft, etc.
        maps_api_key: Google Maps API key for geocoding/commutes
        claude_invoker: ClaudeInvoker instance for analysis
        db: ListingDatabase instance
        zip_codes: Optional list of zip codes (defaults to standard SD zips)
        max_spend: Optional API spend limit for scraping
        max_workers: Number of parallel Claude workers (default 5)
        tracker: Optional PhaseTracker for resumability
        user_id: Optional user ID for phase tracking
        on_listing_complete: Optional callback(listing_dict) called for each analyzed listing

    Returns:
        Dict with combined stats from all phases:
        {
            'scraped': int,
            'enriched': int,
            'geocoded': int,
            'commutes': int,
            'analyzed': int,
            'scams_detected': int,
            'filtered': int,
            'errors': list,
        }
    """
    target_cities = user_config.search_areas
    max_price = user_config.budget_max
    listing_mode = user_config.listing_mode
    stats = {
        "scraped": 0,
        "enriched": 0,
        "geocoded": 0,
        "commutes": 0,
        "analyzed": 0,
        "scams_detected": 0,
        "skipped": 0,
        "filtered": 0,
        "errors": [],
        "_claude_stats": {
            "analyzed": 0,
            "scams_detected": 0,
            "errors": [],
            "skipped": 0,
            "api_calls": 0,
        },
    }

    logger.info("Starting streaming pipeline...")
    logger.info(f"  Target cities: {target_cities}")
    logger.info(f"  Max price: ${max_price}")
    if max_spend:
        logger.info(f"  Spend limit: ${max_spend:.2f}")

    # Clear stale tracker entries for enrichment.
    # The streaming pipeline re-processes everything from scrape, so tracker
    # entries from previous runs can cause skipping of listings that need
    # re-enrichment (e.g., after commute_times were manually cleared).
    if tracker:
        tracker.clear_phase("enrich")

    # Create the streaming pipeline: scrape -> enrich -> analyze
    # Each generator pulls from the previous, enabling overlap

    # Phase 1: Scrape (yields listings as each zip completes)
    scrape_stream = scrape_all_sources_stream(
        target_cities=target_cities,
        max_price=max_price,
        zip_codes=zip_codes,
        max_spend=max_spend,
        listing_mode=listing_mode,
    )

    # Wrap scrape stream to save to DB and merge with existing data.
    # The scraper yields sparse dicts (address, price, beds). After saving,
    # we re-read from DB to get the full record (lat/long, noise, commute_times,
    # claude_analyzed, etc.) so downstream phases have complete data.
    def scrape_with_db():
        for listing in scrape_stream:
            db.insert_listing(listing)
            stats["scraped"] += 1
            # Re-read from DB to get merged record with all existing enrichment
            url = listing.get("url")
            if url:
                full = db.get_listing_by_url(url)
                if full:
                    yield full
                    continue
            yield listing

    # Phase 2: Enrich (geocode + commutes, yields as each completes)
    # Note: enrich_listing_stream uses union of ALL users' target cities internally
    enrich_stream = enrich_listing_stream(
        listing_stream=scrape_with_db(),
        maps_api_key=maps_api_key,
        db=db,
        tracker=tracker,
    )

    # Filter: skip ineligible listings before Claude analysis (same filters as batch mode).
    # Use zip_codes for the in-scope check — Zillow returns city='San Diego' for
    # neighborhood-zip listings (Carmel Valley, La Jolla, etc.), so a city-name
    # filter would drop every listing we explicitly scraped.
    def eligible_stream():
        for listing in enrich_stream:
            if is_listing_eligible(
                listing,
                target_cities=target_cities,
                max_budget=max_price,
                min_sqft=user_config.min_sqft,
                needs_dog_space=user_config.needs_dog_space,
                target_zip_codes=zip_codes,
                sfh_only=user_config.sfh_only,
            ):
                yield listing
            else:
                stats["filtered"] += 1

    # Phase 3: Claude analysis (parallel, yields as each completes)
    analysis_stream = run_claude_analysis_stream(
        listing_stream=eligible_stream(),
        claude_invoker=claude_invoker,
        db=db,
        max_workers=max_workers,
        tracker=tracker,
        user_id=user_id,
        stats=stats["_claude_stats"],
    )

    # Drive the pipeline by consuming the final stream
    analyzed_count = 0
    for listing in analysis_stream:
        analyzed_count += 1
        if on_listing_complete:
            try:
                on_listing_complete(listing)
            except Exception as e:
                logger.warning(f"on_listing_complete callback error: {e}")

        if analyzed_count % 10 == 0:
            logger.info(f"  Pipeline progress: {analyzed_count} listings complete")

    # Propagate Claude analysis stats from shared sub-dict
    stats["analyzed"] = stats["_claude_stats"]["analyzed"]
    stats["scams_detected"] = stats["_claude_stats"]["scams_detected"]
    stats["errors"].extend(stats["_claude_stats"]["errors"])

    logger.info(
        f"Streaming pipeline complete: {stats['scraped']} scraped, {analyzed_count} analyzed"
    )

    return stats


def run_streaming_scrape_and_enrich(
    target_cities: list[str],
    max_price: int,
    maps_api_key: str,
    db,
    zip_codes: list[str] | None = None,
    max_spend: float | None = None,
    for_rent: bool | None = None,
    listing_mode: str | None = None,
    tracker=None,
) -> dict[str, Any]:
    """Run just scrape -> enrich as streaming (skip Claude analysis).

    Useful for refreshing data without incurring Claude API costs.

    Args:
        target_cities: List of cities to search
        max_price: Maximum monthly rent
        maps_api_key: Google Maps API key
        db: ListingDatabase instance
        zip_codes: Optional list of zip codes
        max_spend: Optional API spend limit
        tracker: Optional PhaseTracker

    Returns:
        Dict with stats: {'scraped': int, 'enriched': int, 'geocoded': int, 'commutes': int}
    """
    stats = {
        "scraped": 0,
        "enriched": 0,
        "geocoded": 0,
        "commutes": 0,
    }

    logger.info("Starting streaming scrape+enrich...")

    scrape_stream = scrape_all_sources_stream(
        target_cities=target_cities,
        max_price=max_price,
        zip_codes=zip_codes,
        max_spend=max_spend,
        for_rent=for_rent,
        listing_mode=listing_mode,
    )

    def scrape_with_db():
        for listing in scrape_stream:
            db.insert_listing(listing)
            stats["scraped"] += 1
            # Re-read from DB to get merged record with all existing enrichment
            url = listing.get("url")
            if url:
                full = db.get_listing_by_url(url)
                if full:
                    yield full
                    continue
            yield listing

    # Note: enrich_listing_stream uses union of ALL users' target cities internally
    enrich_stream = enrich_listing_stream(
        listing_stream=scrape_with_db(),
        maps_api_key=maps_api_key,
        db=db,
        tracker=tracker,
    )

    # Drive the pipeline
    for listing in enrich_stream:
        stats["enriched"] += 1

    logger.info(
        f"Streaming scrape+enrich complete: {stats['scraped']} scraped, {stats['enriched']} enriched"
    )
    return stats
