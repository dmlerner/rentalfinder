# src/pipeline/analysis/claude.py
"""Claude-based listing analysis."""

from typing import Any

from src.claude_invoker import ClaudeInvoker
from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
from src.models.listing import Listing


def analyze_listing_with_claude(
    listing: Listing,
    image_paths: list[str],
    invoker: ClaudeInvoker,
) -> tuple[ListingAnalysis, dict[str, Any] | None]:
    """
    Analyze a single listing using Claude.

    Args:
        listing: Listing to analyze
        image_paths: Paths to downloaded images (may be empty)
        invoker: ClaudeInvoker instance

    Returns:
        Tuple of (ListingAnalysis, utilities_dict) where utilities_dict has
        keys: water, trash, gas, electric, sewer, internet (each True/False/None)
    """
    listing_dict = listing.to_dict()

    if image_paths:
        result = invoker.analyze_listing_images(listing_dict, image_paths)
    else:
        result = invoker.analyze_description_only(listing_dict)

    if result:
        dog_score = result.get("dog_score", 50)
        dog_notes = result.get("dog_notes", "")
        aesthetics = result.get("aesthetics", 50)
        value_score = result.get("value_score", 50)
        is_scam = result.get("is_scam", False)
        scam_reason = result.get("scam_reason")
        utilities = result.get("utilities", {})

        dog = DogAnalysis(
            score=dog_score,
            notes=dog_notes,
            has_yard="yard" in dog_notes.lower() if dog_notes else False,
            yard_fenced="fenced" in dog_notes.lower() if dog_notes else False,
        )
        scam = ScamAnalysis(
            is_scam=is_scam,
            reason=scam_reason,
            confidence=0.8 if is_scam else 0.0,
        )
        analysis = ListingAnalysis(
            dog=dog,
            aesthetics=aesthetics,
            value_score=value_score,
            scam=scam,
            analyzed_by="claude",
        )
        return analysis, utilities

    # Raise instead of silently falling back to heuristics.
    # The caller (analyze_single_listing) handles the fallback and tracks it
    # via analyzed_by='heuristic' for fail-fast monitoring.
    raise RuntimeError("Claude returned no result (non-zero exit or timeout)")
