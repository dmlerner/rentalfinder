"""
Dana's apartment scoring algorithm.

Scores apartments based on Dana's preferences:
- Large active dog needs outdoor/fenced space (CRITICAL)
- Prefers quiet/peaceful locations
- Works in Springfield (commute matters)
- Budget ~$1500/mo target, can stretch to $2000
- Prefers rural/ADU over suburban apartments
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class DanaPreferences:
    """Dana's search preferences."""

    max_budget: int = 2000
    target_budget: int = 1500
    work_location: str = "Springfield"
    ideal_noise_score: int = 80  # Quiet threshold
    needs_dog_space: bool = True
    min_sqft: int = 400
    max_sqft: int = 800


# Keywords that indicate dog-friendly outdoor space
DOG_POSITIVE_KEYWORDS = [
    "fenced yard",
    "fenced-in yard",
    "private yard",
    "backyard",
    "dog run",
    "dog park",
    "pet friendly",
    "pets allowed",
    "house",
    "cottage",
    "adu",
    "casita",
    "guest house",
    "rural",
    "acreage",
    "ranch",
    "farm",
    "duplex",
]

DOG_NEGATIVE_KEYWORDS = [
    "no pets",
    "no dogs",
    "cats only",
    "small pets only",
    "high rise",
    "highrise",
    "upper floor",
]

# Rural/semi-rural cities (preferred for large active dog)
RURAL_CITIES = ["Oakdale", "Lakewood", "Riverton", "Cedar grove", "Maple falls", "Willow creek"]


def score_listing(listing: dict[str, Any], prefs: DanaPreferences) -> dict[str, Any]:
    """
    Score a listing based on Dana's preferences.

    Returns dict with:
        - dog_suitability: 1-5 score
        - quietness: 1-5 score
        - aesthetics: 1-5 score (placeholder)
        - overall: 1-5 score
        - over_budget: bool
        - notes: str explaining score
    """
    scores = {
        "dog_suitability": 3,  # Default neutral
        "quietness": 3,
        "aesthetics": 3,  # Requires manual review
        "overall": 3,
        "over_budget": False,
        "notes": [],
    }

    price = listing.get("price") or 0
    noise_score = listing.get("noise_score")
    city = listing.get("city", "")
    amenities = (listing.get("amenities") or "").lower()
    description = (listing.get("description") or "").lower()
    title = (listing.get("title") or "").lower()

    combined_text = f"{amenities} {description} {title}"

    # === DOG SUITABILITY (most important for large active dog) ===
    dog_score = 3

    # Check for positive dog indicators
    positive_count = sum(1 for kw in DOG_POSITIVE_KEYWORDS if kw in combined_text)
    negative_count = sum(1 for kw in DOG_NEGATIVE_KEYWORDS if kw in combined_text)

    if negative_count > 0:
        dog_score = 1
        scores["notes"].append("Has anti-pet keywords")
    elif positive_count >= 2:
        dog_score = 5
        scores["notes"].append(f"Great dog indicators ({positive_count} keywords)")
    elif positive_count == 1:
        dog_score = 4
        scores["notes"].append("Has yard/pet mention")
    elif city in RURAL_CITIES:
        dog_score = 4
        scores["notes"].append(f"Rural area ({city})")
    else:
        dog_score = 2
        scores["notes"].append("No yard/outdoor info")

    scores["dog_suitability"] = dog_score

    # === QUIETNESS ===
    if noise_score is not None:
        if noise_score >= 85:
            scores["quietness"] = 5
            scores["notes"].append(f"Very quiet (noise score {noise_score})")
        elif noise_score >= 75:
            scores["quietness"] = 4
        elif noise_score >= 60:
            scores["quietness"] = 3
        elif noise_score >= 45:
            scores["quietness"] = 2
            scores["notes"].append(f"Noisy area (score {noise_score})")
        else:
            scores["quietness"] = 1
            scores["notes"].append(f"Very noisy (score {noise_score})")

    # === BUDGET CHECK ===
    if price > prefs.max_budget:
        scores["over_budget"] = True
        scores["notes"].append(f"Over max budget by ${price - prefs.max_budget}")
    elif price > prefs.target_budget:
        scores["notes"].append(f"Above target budget by ${price - prefs.target_budget}")

    # === OVERALL SCORE ===
    # Weight: dog space most important, then quiet, then price fit
    weights = {
        "dog": 0.5,
        "quiet": 0.3,
        "budget": 0.2,
    }

    budget_score = (
        5 if price <= prefs.target_budget else (4 if price <= prefs.max_budget else 2)
    )

    overall = (
        dog_score * weights["dog"]
        + scores["quietness"] * weights["quiet"]
        + budget_score * weights["budget"]
    )

    scores["overall"] = round(overall)
    scores["notes"] = "; ".join(scores["notes"]) if scores["notes"] else ""

    return scores


def score_all_listings(
    listings: list[dict], prefs: DanaPreferences | None = None
) -> list[dict]:
    """Score all listings and return sorted by overall score."""
    if prefs is None:
        prefs = DanaPreferences()

    scored = []
    for listing in listings:
        scores = score_listing(listing, prefs)
        listing_with_scores = {**listing, **scores}
        scored.append(listing_with_scores)

    # Sort by overall score descending, then by price ascending
    scored.sort(key=lambda x: (-x["overall"], x.get("price") or 0))
    return scored
