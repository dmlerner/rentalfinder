# src/scoring/dog_scorer.py
"""Pure functions for dog suitability scoring."""

from src.models.analysis import DogAnalysis

DOG_POSITIVE = frozenset(
    [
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
)

DOG_NEGATIVE = frozenset(
    [
        "no pets",
        "no dogs",
        "cats only",
        "small pets only",
        "high rise",
        "highrise",
        "upper floor",
    ]
)

RURAL_CITIES = frozenset(
    ["Oakdale", "Lakewood", "Riverton", "Cedar grove", "Maple falls", "Willow creek"]
)


def score_dog_suitability(
    description: str, title: str, amenities: str, city: str
) -> DogAnalysis:
    """
    Pure function to score dog suitability.

    Args:
        description: Listing description text
        title: Listing title
        amenities: Amenities text
        city: City name

    Returns:
        DogAnalysis with score 1-100 and notes
    """
    combined = f"{description} {title} {amenities}".lower()

    # Check negatives first
    if any(neg in combined for neg in DOG_NEGATIVE):
        return DogAnalysis(
            score=5, notes="No pets policy", has_yard=False, yard_fenced=False
        )

    # Count positive indicators
    positives = [kw for kw in DOG_POSITIVE if kw in combined]
    has_yard = any(w in combined for w in ["yard", "backyard", "acreage"])
    yard_fenced = "fenced" in combined and has_yard

    # Check for premium indicators (acreage, ranch, farm, rural)
    premium_keywords = ["acreage", "ranch", "farm", "rural", "acre"]
    has_premium = any(kw in combined for kw in premium_keywords)

    if yard_fenced and has_premium:
        # Fenced acreage/ranch - top tier (85-95)
        base = 85 + min(len(positives), 10)
        return DogAnalysis(
            score=base,
            notes=f"Fenced acreage ({len(positives)} indicators)",
            has_yard=True,
            yard_fenced=True,
        )
    elif yard_fenced:
        # Fenced yard - great (70-80 based on indicators)
        base = 70 + min(len(positives) * 2, 10)
        return DogAnalysis(
            score=base,
            notes=f"Fenced yard ({len(positives)} indicators)",
            has_yard=True,
            yard_fenced=True,
        )
    elif has_premium:
        # Rural/acreage but fence not confirmed (65-75)
        base = 65 + min(len(positives) * 2, 10)
        return DogAnalysis(
            score=base,
            notes=f"Rural property ({', '.join(positives[:3])})",
            has_yard=has_yard,
            yard_fenced=False,
        )
    elif len(positives) >= 3:
        # Multiple positive indicators (55-65)
        base = 55 + min(len(positives) * 2, 10)
        return DogAnalysis(
            score=base,
            notes=f"Good indicators: {', '.join(positives[:3])}",
            has_yard=has_yard,
            yard_fenced=False,
        )
    elif len(positives) >= 1:
        # Some positive indicators (40-55)
        base = 40 + len(positives) * 5
        return DogAnalysis(
            score=min(base, 55),
            notes=f"Has: {', '.join(positives[:2])}",
            has_yard=has_yard,
            yard_fenced=False,
        )
    elif city in RURAL_CITIES:
        # Rural city bonus even without explicit indicators (45)
        return DogAnalysis(
            score=45, notes=f"Rural area ({city})", has_yard=False, yard_fenced=False
        )
    else:
        # No info - neutral (35)
        return DogAnalysis(
            score=35, notes="No yard info", has_yard=False, yard_fenced=False
        )
