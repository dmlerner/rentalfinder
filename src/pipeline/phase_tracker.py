# src/pipeline/phase_tracker.py
"""Phase tracker for per-listing phase completion tracking.

This module provides a way to track which listings have completed each phase
of the pipeline, enabling safe replay from any stage without re-processing
already completed work.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from src.models.db_models import ListingModel, PhaseCompletion


class PhaseTracker:
    """Tracks which phases have been completed for each listing.

    Enables safe replay from any stage by tracking per-listing phase completion.
    This prevents wasting API costs on re-processing listings that have already
    been processed.

    Usage:
        tracker = PhaseTracker(session)

        # Before processing a listing
        if not tracker.is_complete(listing_id, 'enrich'):
            enrich_listing(listing)
            tracker.mark_complete(listing_id, 'enrich')

        # Get all incomplete listings for a phase
        incomplete = tracker.get_incomplete('analyze', user_id='dana')
    """

    def __init__(self, session: Session):
        """Initialize the phase tracker.

        Args:
            session: SQLAlchemy session to use for database operations.
        """
        self.session = session

    def mark_complete(
        self, listing_id: str, phase: str, user_id: str | None = None
    ) -> None:
        """Mark a phase as complete for a listing.

        This is idempotent - calling it multiple times for the same
        listing/phase/user combination has no effect.

        Args:
            listing_id: The unique identifier for the listing.
            phase: The phase name (e.g., 'scrape', 'enrich', 'analyze', 'output').
            user_id: Optional user ID for user-specific phases (e.g., 'dana').
        """
        # Check if already exists
        existing = (
            self.session.query(PhaseCompletion)
            .filter(
                PhaseCompletion.listing_id == listing_id,
                PhaseCompletion.phase == phase,
                PhaseCompletion.user_id == user_id
                if user_id
                else PhaseCompletion.user_id.is_(None),
            )
            .first()
        )

        if existing:
            # Already marked complete, nothing to do
            return

        # Insert new completion record
        completion = PhaseCompletion(
            listing_id=listing_id,
            phase=phase,
            user_id=user_id,
            completed_at=datetime.now(),
        )
        self.session.add(completion)
        self.session.commit()

    def is_complete(
        self, listing_id: str, phase: str, user_id: str | None = None
    ) -> bool:
        """Check if a phase is complete for a listing.

        Args:
            listing_id: The unique identifier for the listing.
            phase: The phase name (e.g., 'scrape', 'enrich', 'analyze', 'output').
            user_id: Optional user ID for user-specific phases.

        Returns:
            True if the phase has been completed, False otherwise.
        """
        query = self.session.query(PhaseCompletion).filter(
            PhaseCompletion.listing_id == listing_id,
            PhaseCompletion.phase == phase,
        )

        if user_id is not None:
            query = query.filter(PhaseCompletion.user_id == user_id)
        else:
            query = query.filter(PhaseCompletion.user_id.is_(None))

        return query.first() is not None

    def get_incomplete(self, phase: str, user_id: str | None = None) -> list[str]:
        """Get listing IDs that haven't completed a phase.

        Args:
            phase: The phase name to check.
            user_id: Optional user ID for user-specific phases.

        Returns:
            List of listing_id values that have not completed the phase.
        """
        # Get all listing IDs from the listings table
        all_listings = self.session.query(ListingModel.listing_id).all()
        all_listing_ids = {row[0] for row in all_listings if row[0]}

        # Get completed listing IDs for this phase
        query = self.session.query(PhaseCompletion.listing_id).filter(
            PhaseCompletion.phase == phase,
        )

        if user_id is not None:
            query = query.filter(PhaseCompletion.user_id == user_id)
        else:
            query = query.filter(PhaseCompletion.user_id.is_(None))

        completed_ids = {row[0] for row in query.all()}

        # Return the difference
        return list(all_listing_ids - completed_ids)

    def get_completed_count(self, phase: str, user_id: str | None = None) -> int:
        """Get count of listings that have completed a phase.

        Args:
            phase: The phase name to check.
            user_id: Optional user ID for user-specific phases.

        Returns:
            Number of listings that have completed the phase.
        """
        query = self.session.query(PhaseCompletion).filter(
            PhaseCompletion.phase == phase,
        )

        if user_id is not None:
            query = query.filter(PhaseCompletion.user_id == user_id)
        else:
            query = query.filter(PhaseCompletion.user_id.is_(None))

        return query.count()

    def clear_phase(self, phase: str, user_id: str | None = None) -> int:
        """Clear all completion records for a phase (for reprocessing).

        Args:
            phase: The phase name to clear.
            user_id: Optional user ID for user-specific phases.

        Returns:
            Number of records deleted.
        """
        query = self.session.query(PhaseCompletion).filter(
            PhaseCompletion.phase == phase,
        )

        if user_id is not None:
            query = query.filter(PhaseCompletion.user_id == user_id)
        else:
            query = query.filter(PhaseCompletion.user_id.is_(None))

        count = query.count()
        query.delete()
        self.session.commit()
        return count
