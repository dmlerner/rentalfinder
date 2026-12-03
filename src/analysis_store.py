# src/analysis_store.py
"""Storage for user-specific listing analysis."""

from sqlalchemy.orm import Session

from src.models.db_models import ListingModel, UserAnalysisModel


class AnalysisStore:
    """Manages user-specific analysis in the database."""

    def __init__(self, session: Session):
        self.session = session

    def save_analysis(
        self,
        user_id: str,
        listing_id: int,
        dog_score: int | None = None,
        dog_notes: str | None = None,
        aesthetics_score: int | None = None,
        value_score: int | None = None,
        quiet_score: int | None = None,
        commute_work_minutes: float | None = None,
        commute_family_minutes: float | None = None,
        overall_score: float | None = None,
        custom_scores: dict[str, int] | None = None,
    ) -> UserAnalysisModel:
        """Save or update analysis for a user+listing pair."""
        # Check for existing analysis
        existing = (
            self.session.query(UserAnalysisModel)
            .filter_by(user_id=user_id, listing_id=listing_id)
            .first()
        )

        if existing:
            # Update existing
            if dog_score is not None:
                existing.dog_score = dog_score
            if dog_notes is not None:
                existing.dog_notes = dog_notes
            if aesthetics_score is not None:
                existing.aesthetics_score = aesthetics_score
            if value_score is not None:
                existing.value_score = value_score
            if quiet_score is not None:
                existing.quiet_score = quiet_score
            if commute_work_minutes is not None:
                existing.commute_work_minutes = commute_work_minutes
            if commute_family_minutes is not None:
                existing.commute_family_minutes = commute_family_minutes
            if overall_score is not None:
                existing.overall_score = overall_score
            if custom_scores is not None:
                existing.custom_scores = custom_scores

            self.session.commit()
            return existing

        # Create new
        analysis = UserAnalysisModel(
            user_id=user_id,
            listing_id=listing_id,
            dog_score=dog_score,
            dog_notes=dog_notes,
            aesthetics_score=aesthetics_score,
            value_score=value_score,
            quiet_score=quiet_score,
            commute_work_minutes=commute_work_minutes,
            commute_family_minutes=commute_family_minutes,
            overall_score=overall_score,
        )
        if custom_scores:
            analysis.custom_scores = custom_scores

        self.session.add(analysis)
        self.session.commit()
        return analysis

    def get_analysis(self, user_id: str, listing_id: int) -> UserAnalysisModel | None:
        """Get analysis for a specific user+listing pair."""
        return (
            self.session.query(UserAnalysisModel)
            .filter_by(user_id=user_id, listing_id=listing_id)
            .first()
        )

    def get_unanalyzed_listing_ids(self, user_id: str) -> list[int]:
        """Get IDs of listings not yet analyzed for this user."""
        all_listings = self.session.query(ListingModel.id).all()
        all_ids = {row[0] for row in all_listings}

        analyzed = (
            self.session.query(UserAnalysisModel.listing_id)
            .filter_by(user_id=user_id)
            .all()
        )
        analyzed_ids = {row[0] for row in analyzed}

        return list(all_ids - analyzed_ids)

    def get_all_analyses_for_user(self, user_id: str) -> list[UserAnalysisModel]:
        """Get all analyses for a user."""
        return self.session.query(UserAnalysisModel).filter_by(user_id=user_id).all()
