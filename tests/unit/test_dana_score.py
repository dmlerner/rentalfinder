"""Tests for Dana's apartment scoring algorithm."""

from src.scoring.dana_preferences import DanaPreferences, score_listing


def test_score_listing_perfect_match():
    """Test scoring a perfect listing for Dana."""
    prefs = DanaPreferences(
        max_budget=2000,
        work_location="Springfield",
        ideal_noise_score=80,
        needs_dog_space=True,
    )
    listing = {
        "price": 1500,
        "noise_score": 85,
        "city": "Oakdale",
        "amenities": "Fenced Yard, Pet Friendly",
        "sqft": 600,
        "bedrooms": 1,
        "bathrooms": 1,
    }
    scores = score_listing(listing, prefs)

    assert scores["dog_suitability"] >= 4  # Has fenced yard
    assert scores["quietness"] >= 4  # Good noise score
    assert scores["overall"] >= 4  # Great overall


def test_score_listing_no_yard():
    """Test scoring a listing without yard."""
    prefs = DanaPreferences(
        max_budget=2000,
        work_location="Springfield",
        ideal_noise_score=80,
        needs_dog_space=True,
    )
    listing = {
        "price": 1500,
        "noise_score": 85,
        "city": "Springfield",
        "amenities": "Pool, Gym",  # No yard
        "sqft": 600,
        "bedrooms": 1,
        "bathrooms": 1,
    }
    scores = score_listing(listing, prefs)

    assert scores["dog_suitability"] <= 2  # No yard = bad for large active dog


def test_score_listing_noisy():
    """Test scoring a noisy listing."""
    prefs = DanaPreferences(
        max_budget=2000,
        work_location="Springfield",
        ideal_noise_score=80,
        needs_dog_space=True,
    )
    listing = {
        "price": 1500,
        "noise_score": 45,  # Noisy
        "city": "Springfield",
        "amenities": "Fenced Yard",
        "sqft": 600,
        "bedrooms": 1,
        "bathrooms": 1,
    }
    scores = score_listing(listing, prefs)

    assert scores["quietness"] <= 2  # Noisy = bad


def test_score_listing_over_budget():
    """Test scoring an over-budget listing."""
    prefs = DanaPreferences(
        max_budget=2000,
        work_location="Springfield",
        ideal_noise_score=80,
        needs_dog_space=True,
    )
    listing = {
        "price": 2800,  # Over budget
        "noise_score": 85,
        "city": "Oakdale",
        "amenities": "Fenced Yard",
        "sqft": 600,
        "bedrooms": 1,
        "bathrooms": 1,
    }
    scores = score_listing(listing, prefs)

    # Should still score, but note over budget
    assert "over_budget" in scores
    assert scores["over_budget"] == True


def test_score_listing_rural_city_bonus():
    """Test that rural cities get dog suitability bonus."""
    prefs = DanaPreferences()
    listing = {
        "price": 1500,
        "city": "Oakdale",  # Rural city
        "amenities": "",  # No yard keywords
    }
    scores = score_listing(listing, prefs)

    # Should get bonus for being in rural area
    assert scores["dog_suitability"] >= 4


def test_score_listing_no_noise_data():
    """Test scoring when noise data is missing."""
    prefs = DanaPreferences()
    listing = {
        "price": 1500,
        "city": "Springfield",
        "noise_score": None,  # No noise data
    }
    scores = score_listing(listing, prefs)

    # Should default to neutral
    assert scores["quietness"] == 3
