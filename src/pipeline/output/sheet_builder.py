# src/pipeline/output/sheet_builder.py
"""Sheet building helpers for constructing rows from listings and analysis."""

import logging
from typing import Any

from src.pipeline.listing_helpers import filter_eligible_listings
from src.pipeline.output.row_builder import build_sheet_row_for_user
from src.user_config import UserConfig

logger = logging.getLogger(__name__)


def analysis_model_to_dict(model) -> dict[str, Any]:
    """Convert SQLAlchemy analysis model to dict for row builder.

    Args:
        model: UserListingAnalysis model instance

    Returns:
        Dict with analysis fields
    """
    return {
        "dog_score": model.dog_score,
        "dog_notes": model.dog_notes,
        "aesthetics_score": model.aesthetics_score,
        "value_score": model.value_score,
        "quiet_score": model.quiet_score,
        "commute_work_minutes": model.commute_work_minutes,
        "commute_family_minutes": model.commute_family_minutes,
        "overall_score": model.overall_score,
    }


def build_sheet_rows(
    listings: list[dict[str, Any]],
    analysis_store,
    user_id: str,
    url_to_status: dict[str, str],
    max_budget: int,
    target_budget: int,
    target_cities: list[str],
    scoring_weights: dict[str, float] | None = None,
    commute_weights: dict[str, float] | None = None,
    commute_destinations: list[dict] | None = None,
    demographics_weights: dict[str, float] | None = None,
    min_sqft: int | None = None,
    needs_dog_space: bool = False,
    target_zip_codes: list[str] | None = None,
    sfh_only: bool = False,
    user_config: UserConfig | None = None,
) -> list[dict[str, Any]]:
    """Build sheet rows from listings with user-specific analysis.

    Args:
        listings: List of listing dicts from database
        analysis_store: AnalysisStore instance
        user_id: User ID for analysis lookup
        url_to_status: Mapping of URL to existing status
        max_budget: Maximum budget for flagging
        target_budget: Target budget for value scoring
        target_cities: List of target city names
        scoring_weights: Optional scoring weight overrides
        commute_weights: Optional commute destination weight overrides (deprecated, use commute_destinations)
        commute_destinations: List of commute destination dicts with name, address, weight
        demographics_weights: Optional demographics weight overrides (white, asian, hispanic, black)
        min_sqft: Minimum square footage (hard cutoff)
        needs_dog_space: If True, exclude apartment units

    Returns:
        List of row dicts ready for sheet update
    """
    eligible = filter_eligible_listings(
        listings, target_cities, max_budget, min_sqft,
        needs_dog_space=needs_dog_space,
        target_zip_codes=target_zip_codes,
        sfh_only=sfh_only,
    )

    # Build a single UserScorer for the whole tab — its loaders (CAASPP /
    # ACGR / CGR / SABS) are cached at module scope, but we still avoid
    # reconstructing it per listing.
    user_scorer = None
    custom_columns: list[dict] = []
    if user_config is not None:
        from src.scoring.user_scorer import UserScorer
        user_scorer = UserScorer(user_config)
        custom_columns = user_config.sheet_custom_columns or []

    rows = []
    for listing_dict in eligible:
        listing_id = listing_dict.get("id")
        user_analysis = None

        if listing_id:
            analysis_model = analysis_store.get_analysis(user_id, listing_id)
            if analysis_model:
                user_analysis = analysis_model_to_dict(analysis_model)

        existing_status = url_to_status.get(listing_dict.get("url", ""))

        custom_scores: dict[str, Any] | None = None
        if user_scorer is not None and custom_columns:
            try:
                custom_scores = user_scorer.calculate_custom_scores(listing_dict)
            except Exception as e:
                # Custom-score computation is best-effort — failure here
                # must not block the sheet update. Surface as a log line
                # and let the columns render blank.
                logger.warning(
                    "calculate_custom_scores failed for %s: %s",
                    listing_dict.get("url"), e,
                )

        row = build_sheet_row_for_user(
            listing_dict,
            user_analysis,
            user_id,
            max_budget=max_budget,
            target_budget=target_budget,
            target_cities=target_cities,
            existing_status=existing_status,
            scoring_weights=scoring_weights,
            commute_weights=commute_weights,
            commute_destinations=commute_destinations,
            demographics_weights=demographics_weights,
            custom_scores=custom_scores,
            custom_columns=custom_columns or None,
        )
        rows.append(row)

    return rows


def apply_sheet_formatting(
    sheets_client, commute_columns: list[str] | None = None
) -> None:
    """Apply sorting and formatting to the sheet.

    Args:
        sheets_client: SheetsClient instance
        commute_columns: Dynamic commute destination column names for gradient formatting
    """
    sheets_client.sort_for_views()
    sheets_client.flush_updates()
    sheets_client.apply_conditional_formatting(commute_columns=commute_columns)
    sheets_client.apply_column_formatting()
    sheets_client.apply_dropdowns()
