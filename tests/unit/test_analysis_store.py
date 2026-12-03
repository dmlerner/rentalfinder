# tests/test_analysis_store.py
"""Tests for storing user-specific analysis."""

import pytest
from sqlalchemy import create_engine

from src.analysis_store import AnalysisStore
from src.models.db_models import ListingModel, get_session, init_db


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)

    # Add a test listing
    listing = ListingModel(
        listing_id="test123", address="123 Main", city="Oakdale", price=1500
    )
    session.add(listing)
    session.commit()

    yield session
    session.close()


def test_save_and_retrieve_analysis(db_session):
    """Can save and retrieve user analysis."""
    store = AnalysisStore(db_session)

    # Save Dana's analysis
    store.save_analysis(
        user_id="dana",
        listing_id=1,
        dog_score=5,
        dog_notes="Great yard",
        overall_score=4.5,
    )

    # Retrieve it
    analysis = store.get_analysis("dana", 1)

    assert analysis is not None
    assert analysis.dog_score == 5
    assert analysis.overall_score == 4.5


def test_get_unanalyzed_listings(db_session):
    """Can find listings not yet analyzed for a user."""
    store = AnalysisStore(db_session)

    # Dana hasn't analyzed anything yet
    unanalyzed = store.get_unanalyzed_listing_ids("dana")
    assert 1 in unanalyzed  # Our test listing

    # Analyze it
    store.save_analysis(user_id="dana", listing_id=1, overall_score=3.0)

    # Now it's analyzed
    unanalyzed = store.get_unanalyzed_listing_ids("dana")
    assert 1 not in unanalyzed
