# src/pipeline/analysis/heuristics.py
"""Heuristic-based listing analysis (fallback from Claude)."""

from src.models.analysis import ListingAnalysis, ScamAnalysis
from src.models.listing import Listing
from src.scoring.dog_scorer import score_dog_suitability


def analyze_listing_with_heuristics(listing: Listing) -> ListingAnalysis:
    """
    Analyze a single listing using code heuristics.

    Args:
        listing: Listing to analyze

    Returns:
        ListingAnalysis based on keyword matching and rules
    """
    # Use the dog scorer for dog analysis
    dog = score_dog_suitability(
        description=listing.description or "",
        title=listing.title or "",
        amenities=listing.amenities or "",
        city=listing.city or "",
    )

    # Simple aesthetics heuristic based on description quality
    aesthetics = _estimate_aesthetics(listing)

    # Simple scam detection heuristics
    scam = _detect_scam_heuristics(listing)

    return ListingAnalysis(
        dog=dog,
        aesthetics=aesthetics,
        value_score=50,  # Neutral default for heuristics (1-100 scale)
        scam=scam,
        analyzed_by="heuristic",
    )


def _estimate_aesthetics(listing: Listing) -> int:
    """
    Estimate aesthetics score based on listing text quality.

    Returns 1-100 score.
    """
    description = listing.description or ""
    title = listing.title or ""
    combined = f"{title} {description}".lower()

    score = 50  # Default neutral

    # Positive indicators - each adds points
    positive_words = [
        "renovated", "remodeled", "updated", "upgraded", "modern",
        "new", "brand new", "newly", "beautiful", "stunning",
        "gorgeous", "charming", "spacious", "bright", "natural light",
        "hardwood", "stainless", "granite", "quartz", "marble",
        "luxury", "premium", "high-end", "upscale", "designer",
        "open floor plan", "open concept", "vaulted", "cathedral",
        "pool", "spa", "hot tub", "fireplace", "balcony",
        "patio", "deck", "view", "views", "panoramic",
        "gated", "resort", "pristine", "immaculate", "turnkey",
        "in-unit laundry", "washer/dryer", "w/d in unit",
        "dishwasher", "central air", "a/c", "air conditioning",
    ]
    positives = sum(1 for w in positive_words if w in combined)
    score += min(positives * 3, 30)  # Max +30 from positives

    # Negative indicators - each subtracts points
    negative_words = [
        "old", "dated", "needs work", "as-is", "fixer",
        "worn", "carpet", "linoleum", "vinyl", "laminate",
        "no dishwasher", "no laundry", "coin laundry", "shared laundry",
        "street parking", "no parking", "no garage",
        "noisy", "busy street", "highway", "freeway",
        "basement", "no windows", "windowless",
    ]
    negatives = sum(1 for w in negative_words if w in combined)
    score -= min(negatives * 3, 30)  # Max -30 from negatives

    # Has images is a positive signal (+10)
    if listing.image_urls:
        score += 10

    return max(1, min(100, score))  # Clamp to 1-100


def _detect_scam_heuristics(listing: Listing) -> ScamAnalysis:
    """
    Detect potential scams using heuristics.

    Returns ScamAnalysis with is_scam flag and reason.
    """
    reasons = []
    description = listing.description or ""
    title = listing.title or ""
    combined = f"{title} {description}".lower()

    # Price too low for area
    if (
        listing.price
        and listing.price < 800
        and listing.city not in ["Oakdale", "Lakewood"]
    ):
        reasons.append("Price suspiciously low")

    # Scam keywords
    scam_keywords = [
        "send money",
        "wire transfer",
        "western union",
        "can't show",
        "out of country",
        "out of town",
        "god bless",
        "church",
        "missionary",
        "deposit first",
        "first month and deposit",
    ]
    for kw in scam_keywords:
        if kw in combined:
            reasons.append(f"Scam keyword: {kw}")

    # No contact info but wants immediate action
    if "asap" in combined or "immediately" in combined:
        if "call" not in combined and "email" not in combined:
            reasons.append("Urgency without contact info")

    if reasons:
        return ScamAnalysis(
            is_scam=True,
            reason="; ".join(reasons),
            confidence=min(0.5 + 0.1 * len(reasons), 0.95),
        )

    return ScamAnalysis(is_scam=False)
