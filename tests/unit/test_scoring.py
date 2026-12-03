# tests/unit/test_scoring.py
from src.scoring.dog_scorer import score_dog_suitability


def test_score_dog_fenced_yard_keywords():
    """Fenced yard keywords should score high (70+)."""
    result = score_dog_suitability(
        description="Beautiful home with fully fenced backyard",
        title="House with yard",
        amenities="",
        city="Oakdale",
    )
    assert result.score >= 70  # Fenced yard = good score
    assert result.yard_fenced == True


def test_score_dog_no_pets():
    """No pets policy should score very low (under 10)."""
    result = score_dog_suitability(
        description="No pets allowed", title="Apartment", amenities="", city="Springfield"
    )
    assert result.score < 10  # No pets = bad score


def test_score_dog_is_pure():
    """Function should be pure - same input = same output."""
    args = ("yard available", "house", "", "Oakdale")
    result1 = score_dog_suitability(*args)
    result2 = score_dog_suitability(*args)
    assert result1 == result2
