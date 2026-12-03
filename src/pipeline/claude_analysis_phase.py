# src/pipeline/claude_analysis_phase.py
"""Claude analysis phase: analyze listings with Claude AI in parallel.

Supports both batch and streaming modes:
- Batch mode: run_claude_analysis() processes all listings and returns stats
- Streaming mode: run_claude_analysis_stream() yields results as they complete
"""

import logging
import threading
import time
from collections.abc import Generator, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, TypedDict

from src.models.listing import Listing
from src.pipeline.analysis_phase import (
    analyze_listing_with_claude,
    analyze_listing_with_heuristics,
)
from src.pipeline.images.downloader import _sanitize_folder_name
from src.scam_logger import log_scam

logger = logging.getLogger(__name__)


class AnalysisStats(TypedDict):
    """Stats returned from run_claude_analysis."""

    analyzed: int
    scams_detected: int
    errors: list[str]
    skipped: int
    api_calls: int


def analyze_single_listing(
    listing_dict: dict[str, Any],
    claude_invoker,
) -> tuple[dict[str, Any], Any, bool, str | None, str | None]:
    """Analyze a single listing with Claude.

    Args:
        listing_dict: Dictionary containing listing data
        claude_invoker: ClaudeInvoker instance

    Returns:
        Tuple of (listing_dict, analysis, is_scam, scam_reason, error)
        where error is None on success or an error message string on failure
    """
    start = time.monotonic()
    address = listing_dict.get("address", "?")
    city = listing_dict.get("city", "?")
    try:
        listing = Listing.from_dict(listing_dict)
        # Use same folder naming as image downloader: "address, city"
        folder_name = _sanitize_folder_name(
            listing_dict.get("address", ""), listing_dict.get("city", "")
        )
        image_dir = Path(f"images/{folder_name}")
        image_paths = (
            [str(p) for p in image_dir.glob("*.jpg")][:5] if image_dir.exists() else []
        )

        mode = f"image({len(image_paths)})" if image_paths else "text"

        # Loud warning when falling back to text mode — text Claude can't see
        # the yard / aesthetic of the actual house, so it's a downgraded
        # signal. The next pipeline run with images will redo this listing
        # because we tag it 'claude_text' (not 'claude_image') below.
        if not image_paths:
            logger.warning(
                f"  [TEXT-MODE FALLBACK] {address}, {city}: no local images "
                f"under images/{folder_name}/ — falling back to description-only "
                f"analysis. Will be re-run on next image-mode pass."
            )

        analysis, utilities = analyze_listing_with_claude(
            listing, image_paths, claude_invoker
        )

        elapsed = time.monotonic() - start
        logger.info(f"  [{mode}] {address}, {city} -> dog={analysis.dog.score} aes={analysis.aesthetics} ({elapsed:.1f}s)")

        listing_dict["dog_score"] = analysis.dog.score
        listing_dict["dog_notes"] = analysis.dog.notes
        listing_dict["aesthetics"] = analysis.aesthetics
        # Tag the analysis mode. 'claude_image' = full-quality (saw photos);
        # 'claude_text' = description-only fallback, should be re-run on the
        # next pass once images are downloaded. The skip-check in
        # run_claude_analysis / run_claude_analysis_stream treats only
        # 'claude_image' as fully complete.
        listing_dict["analyzed_by"] = "claude_image" if image_paths else "claude_text"

        # Save utilities if returned
        if utilities:
            listing_dict["util_water"] = utilities.get("water")
            listing_dict["util_trash"] = utilities.get("trash")
            listing_dict["util_gas"] = utilities.get("gas")
            listing_dict["util_electric"] = utilities.get("electric")
            listing_dict["util_sewer"] = utilities.get("sewer")
            listing_dict["util_internet"] = utilities.get("internet")

        is_scam = analysis.scam.is_scam
        scam_reason = analysis.scam.reason if is_scam else None

        return listing_dict, analysis, is_scam, scam_reason, None

    except Exception as e:
        elapsed = time.monotonic() - start
        # Fallback to heuristics on error
        logger.error(f"  [FAIL] {address}, {city} ({elapsed:.1f}s): {e}")
        listing = Listing.from_dict(listing_dict)
        analysis = analyze_listing_with_heuristics(listing)
        listing_dict["dog_score"] = analysis.dog.score
        listing_dict["dog_notes"] = analysis.dog.notes
        listing_dict["aesthetics"] = analysis.aesthetics
        listing_dict["analyzed_by"] = "heuristic"
        return listing_dict, analysis, False, None, str(e)


def run_claude_analysis(
    listings: list[dict[str, Any]],
    claude_invoker,
    db,
    max_workers: int = 5,
    tracker=None,
    user_id: str | None = None,
    max_consecutive_errors: int = 5,
) -> AnalysisStats:
    """Run Claude analysis on listings in parallel.

    Args:
        listings: List of listings to analyze (already filtered to those needing analysis)
        claude_invoker: ClaudeInvoker instance
        db: ListingDatabase instance
        max_workers: Number of parallel workers
        tracker: Optional PhaseTracker for skipping already-analyzed listings
        user_id: Optional user ID for user-specific phase tracking

    Returns:
        Dict with stats: 'analyzed', 'scams_detected', 'errors', 'skipped', 'api_calls'
    """
    stats: AnalysisStats = {
        "analyzed": 0,
        "scams_detected": 0,
        "errors": [],
        "skipped": 0,
        "api_calls": 0,
    }

    # Filter to listings that need analysis (must have description OR images)
    # Check DB for analyzed_by status rather than trusting dict fields.
    # Treated as complete (skip): 'claude_image' (full quality) and the
    # legacy 'claude' tag (pre-split data from before migration 015; we
    # don't want to re-run analysis on other users' historic listings
    # and waste shared Claude quota — they're explicitly opted-in by
    # being retagged 'claude_text' on demand).
    # Treated as needs-analysis: NULL, 'claude_text' (degraded
    # description-only fallback), 'heuristic' (full fallback).
    _COMPLETE_TAGS = {"claude_image", "claude"}
    to_analyze = []
    for l in listings:
        if not (l.get("description") or l.get("image_urls")):
            continue
        listing_id = l.get("listing_id")
        if db and listing_id:
            db_record = db.get_listing_by_id(listing_id)
            if db_record and db_record.get("analyzed_by") in _COMPLETE_TAGS:
                stats["skipped"] += 1
                continue
        to_analyze.append(l)

    # If tracker is provided, filter out already-completed listings
    if tracker:
        filtered = []
        for listing in to_analyze:
            listing_id = listing.get("listing_id")
            if listing_id and tracker.is_complete(
                listing_id, "claude_analysis", user_id
            ):
                stats["skipped"] += 1
                logger.debug(f"Skipping already-analyzed listing: {listing_id}")
            else:
                filtered.append(listing)
        to_analyze = filtered

    if not to_analyze:
        logger.info("No listings need Claude analysis")
        return stats

    # Count text-only vs image listings for ETA
    image_count = 0
    text_count = 0
    for ld in to_analyze:
        folder_name = _sanitize_folder_name(ld.get("address", ""), ld.get("city", ""))
        image_dir = Path(f"images/{folder_name}")
        if image_dir.exists() and any(image_dir.glob("*.jpg")):
            image_count += 1
        else:
            text_count += 1

    logger.info(
        f"Analyzing {len(to_analyze)} listings with Claude ({max_workers} workers): "
        f"{text_count} text-only (~{text_count * 60 // max(max_workers, 1)}s), "
        f"{image_count} with images (~{image_count * 180 // max(max_workers, 1)}s)"
    )

    # Thread-safe counters
    lock = threading.Lock()
    completed = [0]  # Use list for mutable counter in closure
    consecutive_errors = [0]
    phase_start = time.monotonic()

    # Run analysis in parallel
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(analyze_single_listing, ld, claude_invoker): ld
            for ld in to_analyze
        }

        for future in as_completed(futures):
            listing_dict, analysis, is_scam, scam_reason, error = future.result()
            listing_id = listing_dict.get("listing_id")

            with lock:
                stats["api_calls"] += 1

            # Update database (thread-safe via SQLite WAL mode)
            if is_scam:
                listing_dict["status"] = "SCAM"
                log_scam(listing_dict, scam_reason or "Unknown")
                with lock:
                    stats["scams_detected"] += 1

            db.insert_listing(listing_dict)

            with lock:
                if not error:
                    stats["analyzed"] += 1
                    consecutive_errors[0] = 0
                    # Mark as complete only on success
                    if tracker and listing_id:
                        tracker.mark_complete(listing_id, "claude_analysis", user_id)
                else:
                    stats["errors"].append(f"Claude analysis error: {error}")
                    consecutive_errors[0] += 1
                    if consecutive_errors[0] >= max_consecutive_errors:
                        raise RuntimeError(
                            f"{consecutive_errors[0]} consecutive Claude analysis failures. "
                            f"Last error: {error}. Aborting pipeline."
                        )

                completed[0] += 1
                remaining = len(to_analyze) - completed[0]
                elapsed = time.monotonic() - phase_start
                avg_per = elapsed / completed[0]
                eta = remaining * avg_per / max(max_workers, 1)
                if completed[0] % 5 == 0 or completed[0] == len(to_analyze):
                    logger.info(
                        f"  Progress: {completed[0]}/{len(to_analyze)} "
                        f"({elapsed:.0f}s elapsed, ~{eta:.0f}s remaining)"
                    )

    total_elapsed = time.monotonic() - phase_start
    logger.info(
        f"Claude analyzed {stats['analyzed']} listings in {total_elapsed:.0f}s "
        f"(skipped {stats['skipped']} already-analyzed)"
    )
    return stats


def run_claude_analysis_stream(
    listing_stream: Iterable[dict[str, Any]],
    claude_invoker,
    db,
    max_workers: int = 5,
    tracker=None,
    user_id: str | None = None,
    max_consecutive_errors: int = 5,
    stats: AnalysisStats | None = None,
) -> Generator[dict[str, Any], None, AnalysisStats]:
    """Streaming version: analyze listings as they arrive, yield results immediately.

    This allows downstream phases (sheet update) to start processing
    as soon as Claude analysis completes for each listing, instead of
    waiting for all analysis to finish.

    Uses bounded concurrency via ThreadPoolExecutor to avoid overwhelming
    the Claude API while still processing the input stream efficiently.

    Args:
        listing_stream: Iterable of listing dicts (e.g., from enrichment generator)
        claude_invoker: ClaudeInvoker instance
        db: ListingDatabase instance
        max_workers: Number of parallel workers
        tracker: Optional PhaseTracker for skipping already-analyzed listings
        user_id: Optional user ID for user-specific phase tracking

    Yields:
        Analyzed listing dicts as they complete (with dog_score, aesthetics, etc.)

    Returns:
        Dict with stats: {'analyzed': int, 'scams_detected': int, 'errors': list, 'skipped': int}
    """
    if stats is None:
        stats: AnalysisStats = {
            "analyzed": 0,
            "scams_detected": 0,
            "errors": [],
            "skipped": 0,
            "api_calls": 0,
        }

    lock = threading.Lock()
    consecutive_errors = [0]

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Track pending futures
        pending = {}

        # Process incoming listings, submitting to thread pool
        for listing in listing_stream:
            listing_id = listing.get("listing_id")

            # Skip if nothing to analyze (no description AND no images)
            if not listing.get("description") and not listing.get("image_urls"):
                yield listing
                continue

            # Check DB for analyzed_by status (don't trust dict fields).
            # Complete (skip): 'claude_image' (vision-based) and legacy
            # 'claude' tag (kept for pre-migration-015 data so other users'
            # historic listings don't get re-analyzed and waste shared
            # Claude quota). Needs-analysis: NULL, 'claude_text', 'heuristic'.
            if db and listing_id:
                db_record = db.get_listing_by_id(listing_id)
                if db_record and db_record.get("analyzed_by") in {"claude_image", "claude"}:
                    with lock:
                        stats["skipped"] += 1
                    yield listing
                    continue

            # Skip if already completed per tracker (per-user)
            if (
                tracker
                and listing_id
                and tracker.is_complete(listing_id, "claude_analysis", user_id)
            ):
                with lock:
                    stats["skipped"] += 1
                logger.debug(f"Skipping already-analyzed listing: {listing_id}")
                yield listing
                continue

            # Submit for analysis
            future = executor.submit(analyze_single_listing, listing, claude_invoker)
            pending[future] = listing

            # Check for completed futures (non-blocking)
            done = [f for f in pending if f.done()]
            for f in done:
                result = f.result()
                analyzed_listing = _process_analysis_result(
                    result, db, tracker, user_id, stats, lock
                )
                del pending[f]
                # Track consecutive failures for fail-fast
                _, _, _, _, error = result
                with lock:
                    if error:
                        consecutive_errors[0] += 1
                        if consecutive_errors[0] >= max_consecutive_errors:
                            raise RuntimeError(
                                f"{consecutive_errors[0]} consecutive Claude analysis failures. "
                                f"Last error: {error}. Aborting pipeline."
                            )
                    else:
                        consecutive_errors[0] = 0
                yield analyzed_listing

        # Drain remaining pending futures
        for future in as_completed(pending):
            result = future.result()
            analyzed_listing = _process_analysis_result(
                result, db, tracker, user_id, stats, lock
            )
            # Track consecutive failures for fail-fast
            _, _, _, _, error = result
            with lock:
                if error:
                    consecutive_errors[0] += 1
                    if consecutive_errors[0] >= max_consecutive_errors:
                        raise RuntimeError(
                            f"{consecutive_errors[0]} consecutive Claude analysis failures. "
                            f"Last error: {error}. Aborting pipeline."
                        )
                else:
                    consecutive_errors[0] = 0
            yield analyzed_listing

    logger.info(
        f"Stream Claude analyzed {stats['analyzed']} (skipped {stats['skipped']})"
    )
    return stats


def _process_analysis_result(
    result: tuple[dict[str, Any], Any, bool, str | None, str | None],
    db,
    tracker,
    user_id: str | None,
    stats: AnalysisStats,
    lock: threading.Lock,
) -> dict[str, Any]:
    """Process a single Claude analysis result, update DB and stats.

    Args:
        result: Tuple from analyze_single_listing
        db: ListingDatabase instance
        tracker: Optional PhaseTracker
        user_id: Optional user ID
        stats: Mutable stats dict to update
        lock: Thread lock for stats updates

    Returns:
        The analyzed listing dict
    """
    listing_dict, analysis, is_scam, scam_reason, error = result
    listing_id = listing_dict.get("listing_id")

    with lock:
        stats["api_calls"] += 1

    if is_scam:
        listing_dict["status"] = "SCAM"
        log_scam(listing_dict, scam_reason or "Unknown")
        with lock:
            stats["scams_detected"] += 1

    db.insert_listing(listing_dict)

    with lock:
        if not error:
            stats["analyzed"] += 1
            if tracker and listing_id:
                tracker.mark_complete(listing_id, "claude_analysis", user_id)
        else:
            stats["errors"].append(f"Claude analysis error: {error}")

    return listing_dict
