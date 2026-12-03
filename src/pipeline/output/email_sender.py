"""Email sending functionality for rental recommendations."""

import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from src.email_builder import EmailBuilder
from src.email_sender import EmailSender
from src.sent_tracker import SentTracker, load_sent_urls, mark_as_sent
from src.sheets import SheetsClient

logger = logging.getLogger(__name__)


def send_email(
    email_sender: EmailSender,
    sheets_client: SheetsClient,
    sheet_id: str,
    test_mode: bool = False,
    get_image_url: Callable[[dict], str | None] | None = None,
    preview_only: bool = False,
    run_id: str | None = None,
    user_id: str | None = None,
    tracker: SentTracker | None = None,
) -> dict[str, Any]:
    """
    Compose and send recommendation email with two sections.

    Section 1: Best Active - Top-scoring listings (may have been featured before)
    Section 2: New This Week - Listings not yet featured in any email

    Args:
        email_sender: EmailSender instance
        sheets_client: SheetsClient for reading listings
        sheet_id: Google Sheet ID for link
        test_mode: If True, sends to test address
        get_image_url: Callback to get image URL for a listing
        preview_only: If True, saves email to local file instead of sending.
                      Does not mark listings as featured.
        run_id: Pipeline run identifier for idempotency tracking
        user_id: User identifier for idempotency tracking
        tracker: SentTracker instance for run-level idempotency

    Returns:
        Dict with email statistics
    """
    # Check run-level idempotency - skip if already sent for this run
    if tracker and run_id and user_id:
        if tracker.was_sent(run_id=run_id, user_id=user_id):
            logger.info(
                f"Email already sent for run {run_id}, user {user_id}, skipping"
            )
            return {"sent": False, "reason": "already_sent"}

    logger.info("Sending email...")

    stats = {
        "email_sent": False,
        "best_active_count": 0,
        "new_unseen_count": 0,
        "featured_urls": [],
    }

    all_listings = sheets_client.read_all()
    featured_urls = load_sent_urls()

    # Filter to valid active candidates
    active_candidates = _filter_active_candidates(all_listings)

    # Sort by overall score (support both old and new column names)
    active_candidates.sort(
        key=lambda x: float(x.get("Score", x.get("Overall Score", 0)) or 0),
        reverse=True,
    )

    # Section 1: Best Active (top 5 by score, regardless of whether featured)
    best_active = active_candidates[:5]
    stats["best_active_count"] = len(best_active)

    # Section 2: New This Week (not yet featured, top 5 by score)
    new_unseen = [r for r in active_candidates if r.get("URL") not in featured_urls][:5]
    stats["new_unseen_count"] = len(new_unseen)

    # Count for subject line
    total_new = len([r for r in active_candidates if r.get("URL") not in featured_urls])

    # Build email
    subject = EmailBuilder.build_subject_two_sections(
        best_count=len(best_active),
        new_count=total_new,
        active_count=len(active_candidates),
        test_mode=test_mode,
    )

    sheet_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}"
    email_html = EmailBuilder.build_html_two_sections(
        best_active=best_active,
        new_unseen=new_unseen,
        total_listings=len(all_listings),
        sheet_url=sheet_url,
        get_image_url=get_image_url,
    )

    # Preview mode: save to local file instead of sending
    if preview_only:
        stats["preview_path"] = _save_preview(email_html)
        logger.info(f"Email preview saved to: {stats['preview_path']}")
        logger.info(
            f"Would send: {len(best_active)} best active, {len(new_unseen)} new"
        )
        return stats

    # Send the email
    success = email_sender.send_recommendations(
        subject=subject,
        body_html=email_html,
    )

    if success:
        stats["email_sent"] = True
        new_urls: list[str] = [
            str(url) for r in new_unseen if (url := r.get("URL"))
        ]
        if new_urls:
            mark_as_sent(new_urls)
        stats["featured_urls"] = new_urls

        # Mark run as sent for idempotency
        if tracker and run_id and user_id:
            tracker.mark_sent(run_id=run_id, user_id=user_id)

        logger.info(
            f"Email sent: {len(best_active)} best active, {len(new_unseen)} new"
        )
    else:
        logger.error("Failed to send email")

    return stats


def _filter_active_candidates(all_listings: list[dict]) -> list[dict]:
    """Filter listings to valid active candidates."""
    return [
        r
        for r in all_listings
        if r.get("Status") not in ("UNAVAILABLE", "POSSIBLY STALE")
        and float(r.get("Score", r.get("Overall Score", 0)) or 0) > 0
        and r.get("$", r.get("Price"))
    ]


def _save_preview(email_html: str) -> str:
    """Save email preview to file and return path."""
    preview_dir = Path(__file__).parent.parent.parent.parent / "data"
    preview_dir.mkdir(exist_ok=True)
    preview_path = (
        preview_dir / f"email_preview_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
    )
    preview_path.write_text(email_html)
    return str(preview_path)
