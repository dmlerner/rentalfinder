# tests/unit/test_phase_tracker.py
"""Unit tests for PhaseTracker."""

import os
import tempfile

import pytest

from src.models.db_models import get_engine, get_session, init_db
from src.pipeline.phase_tracker import PhaseTracker


@pytest.fixture
def db_session():
    """Create a temporary database with a session."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = get_engine(path)
    init_db(engine)
    session = get_session(engine)
    yield session
    session.close()
    os.unlink(path)


@pytest.fixture
def tracker(db_session):
    """Create a PhaseTracker with the test session."""
    return PhaseTracker(db_session)


@pytest.mark.unit
class TestPhaseTracker:
    """Unit tests for PhaseTracker class."""

    def test_mark_phase_complete(self, tracker):
        """Test marking a phase as complete and checking completion."""
        tracker.mark_complete("listing_123", "enrich")
        assert tracker.is_complete("listing_123", "enrich")
        assert not tracker.is_complete("listing_123", "analyze")

    def test_mark_complete_is_idempotent(self, tracker):
        """Test that marking the same phase complete twice doesn't error."""
        tracker.mark_complete("listing_123", "enrich")
        tracker.mark_complete("listing_123", "enrich")  # Should not raise
        assert tracker.is_complete("listing_123", "enrich")

    def test_different_listings_tracked_separately(self, tracker):
        """Test that different listings are tracked independently."""
        tracker.mark_complete("listing_1", "enrich")
        tracker.mark_complete("listing_2", "analyze")

        assert tracker.is_complete("listing_1", "enrich")
        assert not tracker.is_complete("listing_1", "analyze")
        assert not tracker.is_complete("listing_2", "enrich")
        assert tracker.is_complete("listing_2", "analyze")

    def test_different_users_tracked_separately(self, tracker):
        """Test that different users have separate phase tracking."""
        tracker.mark_complete("listing_123", "analyze", user_id="dana")
        tracker.mark_complete("listing_123", "analyze", user_id="kim")

        assert tracker.is_complete("listing_123", "analyze", user_id="dana")
        assert tracker.is_complete("listing_123", "analyze", user_id="kim")
        # Default user_id (None) should be separate
        assert not tracker.is_complete("listing_123", "analyze")

    def test_get_incomplete_returns_unprocessed_listings(self, tracker, db_session):
        """Test getting listings that haven't completed a phase."""
        # First, we need some listings in the database
        from src.models.db_models import ListingModel

        db_session.add(ListingModel(listing_id="listing_1", source="test"))
        db_session.add(ListingModel(listing_id="listing_2", source="test"))
        db_session.add(ListingModel(listing_id="listing_3", source="test"))
        db_session.commit()

        # Mark some as complete
        tracker.mark_complete("listing_1", "enrich")
        tracker.mark_complete("listing_3", "enrich")

        # Get incomplete
        incomplete = tracker.get_incomplete("enrich")

        assert "listing_2" in incomplete
        assert "listing_1" not in incomplete
        assert "listing_3" not in incomplete

    def test_get_incomplete_with_user_id(self, tracker, db_session):
        """Test getting incomplete listings for a specific user."""
        from src.models.db_models import ListingModel

        db_session.add(ListingModel(listing_id="listing_1", source="test"))
        db_session.add(ListingModel(listing_id="listing_2", source="test"))
        db_session.commit()

        # Mark as complete for one user
        tracker.mark_complete("listing_1", "analyze", user_id="dana")

        # Check incomplete for dana vs kim
        dana_incomplete = tracker.get_incomplete("analyze", user_id="dana")
        kim_incomplete = tracker.get_incomplete("analyze", user_id="kim")

        assert "listing_1" not in dana_incomplete
        assert "listing_2" in dana_incomplete
        assert "listing_1" in kim_incomplete  # Kim hasn't processed it
        assert "listing_2" in kim_incomplete

    def test_is_complete_returns_false_for_nonexistent(self, tracker):
        """Test that is_complete returns False for non-existent entries."""
        assert not tracker.is_complete("nonexistent", "enrich")

    def test_multiple_phases_same_listing(self, tracker):
        """Test tracking multiple phases for the same listing."""
        tracker.mark_complete("listing_1", "scrape")
        tracker.mark_complete("listing_1", "enrich")
        tracker.mark_complete("listing_1", "analyze")

        assert tracker.is_complete("listing_1", "scrape")
        assert tracker.is_complete("listing_1", "enrich")
        assert tracker.is_complete("listing_1", "analyze")
        assert not tracker.is_complete("listing_1", "output")
