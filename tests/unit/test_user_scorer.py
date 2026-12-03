# tests/test_user_scorer.py
"""Tests for user-specific scoring."""

import pytest

from src.scoring.user_scorer import UserScorer
from src.user_config import load_user_config


@pytest.fixture
def dana_scorer():
    config = load_user_config("dana")
    return UserScorer(config)


@pytest.fixture
def kim_scorer():
    config = load_user_config("kim")
    return UserScorer(config)


def test_dana_weights_dog_heavily(dana_scorer):
    """Dana's scorer weights dog suitability heavily."""
    listing = {
        "dog_score": 90,
        "quiet_score": 60,
        "price": 1500,
        "commute_work_minutes": 20,
    }

    score = dana_scorer.calculate_overall_score(listing)

    # Dog score of 90 should boost overall significantly
    assert score >= 60


def test_dana_penalizes_no_dog_space(dana_scorer):
    """Dana's scorer penalizes listings without dog space."""
    listing = {
        "dog_score": 10,
        "quiet_score": 90,
        "price": 1200,
        "commute_work_minutes": 10,
    }

    score = dana_scorer.calculate_overall_score(listing)

    # Even with great quiet/commute, bad dog score hurts
    # dog=10*0.30=3, quiet=90*0.15=13.5, commute=83*0.20=16.6
    # total=33.1, weight_sum=0.65, score=50.9 -> 50
    assert score <= 55


def test_kim_ignores_dog_score(kim_scorer):
    """Kim's scorer doesn't use dog score."""
    listing = {
        "dog_score": 10,  # Would be terrible for Dana
        "quiet_score": 80,
        "price": 1500,
        "commute_work_minutes": 20,
    }

    score = kim_scorer.calculate_overall_score(listing)

    # Kim doesn't care about dogs, so this should score well
    assert score >= 50


def test_kim_no_pets_bonus(kim_scorer):
    """Kim gets bonus for no-pets-allowed properties."""
    # Listing explicitly says no pets
    listing = {
        "description": "No pets allowed",
        "quiet_score": 60,
        "price": 1800,
    }

    custom = kim_scorer.calculate_custom_scores(listing)

    assert "no_pets_bonus" in custom
    assert custom["no_pets_bonus"] >= 1
