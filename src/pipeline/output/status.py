"""Status determination logic for listings."""

from datetime import date, datetime

from src.models.analysis import ListingAnalysis
from src.models.listing import Listing
from src.sent_tracker import was_featured


def determine_status(
    listing: Listing,
    analysis: ListingAnalysis | None,
    existing_status: str | None = None,
    first_seen_date: str | None = None,
) -> str:
    """Determine listing status based on analysis results.

    Preserves date-based status (e.g., "Jan 20") for active listings.
    For new listings without existing status, uses first_seen_date formatted as "Jan 20".
    Only changes to FEATURED/UNAVAILABLE when those conditions apply.
    """
    if analysis and analysis.scam.is_scam:
        return "UNAVAILABLE"
    if was_featured(listing.url):
        return "FEATURED"
    # Preserve existing date-based status (e.g., "Jan 20") but not generic "AVAILABLE"
    if existing_status and existing_status not in (
        "UNAVAILABLE",
        "POSSIBLY STALE",
        "AVAILABLE",
    ):
        return existing_status
    # For new listings, use first_seen_date as status (e.g., "Jan 20")
    if first_seen_date:
        try:
            dt = datetime.fromisoformat(str(first_seen_date))
            return dt.strftime("%b %d")  # e.g., "Jan 20"
        except (ValueError, TypeError):
            pass
    # Fallback to today's date
    return date.today().strftime("%b %d")
