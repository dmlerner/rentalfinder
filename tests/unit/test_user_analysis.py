"""Tests for user-specific analysis storage."""

import pytest

from src.models.db_models import (
    ListingModel,
    UserAnalysisModel,
)


def test_create_user_analysis(db_session):
    """Can create user-specific analysis for a listing."""
    # Create a listing first
    listing = ListingModel(
        listing_id="test123",
        address="123 Main St",
        city="Oakdale",
        price=1500,
    )
    db_session.add(listing)
    db_session.commit()

    # Create Dana's analysis
    analysis = UserAnalysisModel(
        user_id="dana",
        listing_id=listing.id,
        dog_score=5,
        dog_notes="Great fenced yard",
        aesthetics_score=4,
        commute_work_minutes=25,
        commute_family_minutes=10,
        overall_score=4.5,
    )
    db_session.add(analysis)
    db_session.commit()

    # Verify
    saved = db_session.query(UserAnalysisModel).filter_by(user_id="dana").first()
    assert saved.dog_score == 5
    assert saved.overall_score == 4.5


def test_different_users_same_listing(db_session):
    """Different users can have different analyses for same listing."""
    listing = ListingModel(
        listing_id="test456", address="456 Oak Ave", city="Riverton", price=1800
    )
    db_session.add(listing)
    db_session.commit()

    # Dana's analysis (dog-focused)
    dana_analysis = UserAnalysisModel(
        user_id="dana",
        listing_id=listing.id,
        dog_score=5,
        overall_score=4.5,
    )

    # Kim's analysis (no dogs, different score)
    kim_analysis = UserAnalysisModel(
        user_id="kim",
        listing_id=listing.id,
        dog_score=None,  # Kim doesn't care
        overall_score=3.0,
        custom_scores={"no_pets_bonus": 5},
    )

    db_session.add_all([dana_analysis, kim_analysis])
    db_session.commit()

    # Verify both exist
    dana = (
        db_session.query(UserAnalysisModel)
        .filter_by(user_id="dana", listing_id=listing.id)
        .first()
    )
    kim = (
        db_session.query(UserAnalysisModel)
        .filter_by(user_id="kim", listing_id=listing.id)
        .first()
    )

    assert dana.dog_score == 5
    assert kim.dog_score is None
    assert kim.custom_scores["no_pets_bonus"] == 5
