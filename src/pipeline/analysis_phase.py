# src/pipeline/analysis_phase.py
"""Analysis phase: analyze listings with Claude or heuristics.

This module is a thin wrapper that provides the main orchestration logic
and re-exports analysis functions from the subpackage.
"""

import logging
from pathlib import Path

from src.claude_invoker import ClaudeInvoker
from src.models.analysis import ListingAnalysis

# Import models
from src.models.listing import Listing

# Re-export from subpackage for backwards compatibility
from src.pipeline.analysis.claude import analyze_listing_with_claude
from src.pipeline.analysis.heuristics import (
    _detect_scam_heuristics,
    _estimate_aesthetics,
    analyze_listing_with_heuristics,
)
from src.pipeline.analysis.utilities import (
    _ALL_UTILITIES_PHRASES,
    _NO_UTILITIES_PHRASES,
    _UTILITY_PATTERNS,
    _check_all_utilities,
    _check_no_utilities,
    _find_included_utilities,
    extract_utilities,
)

logger = logging.getLogger(__name__)

# Re-export all for backwards compatibility
__all__ = [
    # Main orchestration
    "analyze_all_listings",
    # Claude analysis
    "analyze_listing_with_claude",
    # Heuristics
    "analyze_listing_with_heuristics",
    "_estimate_aesthetics",
    "_detect_scam_heuristics",
    # Utilities
    "extract_utilities",
    "_check_all_utilities",
    "_check_no_utilities",
    "_find_included_utilities",
    "_ALL_UTILITIES_PHRASES",
    "_NO_UTILITIES_PHRASES",
    "_UTILITY_PATTERNS",
    # Internal helpers (for tests)
    "_find_listing_images",
]


async def analyze_all_listings(
    listings: list[Listing],
    use_claude: bool = True,
    claude_invoker: ClaudeInvoker | None = None,
    image_base_path: Path | None = None,
) -> list[tuple[Listing, ListingAnalysis]]:
    """
    Analyze all listings with Claude or heuristics.

    Args:
        listings: List of Listing objects to analyze
        use_claude: Whether to try Claude first (falls back to heuristics)
        claude_invoker: ClaudeInvoker instance (created if None and use_claude=True)
        image_base_path: Base path for downloaded images

    Returns:
        List of (Listing, ListingAnalysis) tuples
    """
    results: list[tuple[Listing, ListingAnalysis]] = []
    invoker = claude_invoker if use_claude else None

    if use_claude and invoker is None:
        raise ValueError("ClaudeInvoker with backend must be provided")

    image_base = image_base_path or Path(".images")

    for i, listing in enumerate(listings):
        logger.info(f"  [{i + 1}/{len(listings)}] {(listing.title or 'N/A')[:40]}...")

        try:
            # Find images for this listing
            image_paths = _find_listing_images(listing, image_base)

            if use_claude and invoker:
                analysis, utilities = analyze_listing_with_claude(
                    listing, image_paths, invoker
                )
            else:
                analysis = analyze_listing_with_heuristics(listing)

            results.append((listing, analysis))
            logger.info(
                f"    Dog: {analysis.dog.score}, "
                f"Aesthetics: {analysis.aesthetics}, "
                f"Analyzer: {analysis.analyzed_by}"
            )

        except Exception as e:
            logger.warning(f"Analysis failed for {listing.url}: {e}")
            # Fall back to heuristics on any error
            analysis = analyze_listing_with_heuristics(listing)
            results.append((listing, analysis))

    logger.info(f"Analyzed {len(results)} listings")
    return results


def _find_listing_images(listing: Listing, base_path: Path) -> list[str]:
    """Find downloaded images for a listing."""
    address = listing.address or "unknown"
    safe_address = address.replace("/", "_").replace("\\", "_")
    image_dir = base_path / safe_address

    if not image_dir.exists():
        return []

    image_paths = sorted([str(p) for p in image_dir.glob("*.jpg")])  # All images
    return image_paths
