# src/pipeline/utilities_phase.py
"""Batch utility extraction using Claude via ClaudeInvoker."""

import json
import logging
import re
from typing import Any

from src.models.db_models import ListingModel, get_engine, get_session

logger = logging.getLogger(__name__)

BATCH_SIZE = 30  # Number of listings per Claude invocation


def extract_utilities_batch(
    listings: list[dict[str, Any]], invoker: Any, timeout_seconds: int = 120
) -> list[dict[str, Any]]:
    """
    Extract utilities from a batch of listings using ClaudeInvoker.

    Args:
        listings: List of dicts with 'id', 'address', 'desc' keys
        invoker: ClaudeInvoker instance with a .query(prompt, timeout) method
        timeout_seconds: Timeout for Claude invocation

    Returns:
        List of dicts with 'id' and utility boolean fields
    """
    if not listings:
        return []

    # Build prompt with all listings
    listings_text = json.dumps(listings, indent=2)

    prompt = f"""Analyze these rental listings and determine which utilities are INCLUDED in rent.

LISTINGS:
{listings_text}

For each listing, based on the description:
- true = utility is EXPLICITLY included in rent (landlord pays)
- false = not mentioned OR tenant pays

Return ONLY a JSON array with one object per listing:
[
  {{"id": "<listing id>", "water": <bool>, "trash": <bool>, "gas": <bool>, "electric": <bool>, "sewer": <bool>, "internet": <bool>}},
  ...
]

Key phrases to look for:
- "water/trash/gas included" or "landlord pays X" = true
- "tenant pays" or "utilities not included" or not mentioned = false
- "all utilities included" = all true
- "some utilities" with list = those are true, others false

Respond with ONLY the JSON array, no other text."""

    response = invoker.query(prompt, timeout=timeout_seconds)
    if response is None:
        logger.error("ClaudeInvoker returned None for utilities extraction")
        return _fallback_results(listings)

    return _parse_utilities_response(response, listings)


def _parse_utilities_response(
    response: str, original_listings: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Parse Claude's JSON response."""
    # Try to find JSON array in response
    json_match = re.search(r"\[[\s\S]*\]", response)
    if json_match:
        try:
            results = json.loads(json_match.group(0))
            # Validate structure
            if isinstance(results, list):
                # Ensure all have the required fields with proper types
                validated = []
                for r in results:
                    if isinstance(r, dict) and "id" in r:
                        validated.append(
                            {
                                "id": r["id"],
                                "water": bool(r.get("water", False)),
                                "trash": bool(r.get("trash", False)),
                                "gas": bool(r.get("gas", False)),
                                "electric": bool(r.get("electric", False)),
                                "sewer": bool(r.get("sewer", False)),
                                "internet": bool(r.get("internet", False)),
                            }
                        )
                return validated
        except json.JSONDecodeError:
            pass

    logger.warning(f"Could not parse utilities response: {response[:200]}...")
    return _fallback_results(original_listings)


def _fallback_results(listings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return all-None results as fallback (so listings can be retried)."""
    return [
        {
            "id": l["id"],
            "water": None,
            "trash": None,
            "gas": None,
            "electric": None,
            "sewer": None,
            "internet": None,
        }
        for l in listings
    ]


def run_utilities_extraction(
    db_path: str = "listings.db",
    force_reanalyze: bool = False,
    batch_size: int = BATCH_SIZE,
    invoker: Any = None,
    listing_mode: str | None = None,
    target_zip_codes: list[str] | None = None,
) -> int:
    """
    Run batch utility extraction on all listings needing analysis.

    Args:
        db_path: Path to SQLite database
        force_reanalyze: If True, reanalyze all listings (not just those with NULL utilities)
        batch_size: Number of listings per Claude batch
        invoker: ClaudeInvoker instance (required when listings need processing)
        listing_mode: If set, only process listings of this mode. None
            excludes 'sold' (sold listings are historical, tenant utilities
            are moot) but processes rent/buy.
        target_zip_codes: If set, only process listings whose zip_code is in
            this list. Cuts Claude quota by skipping listings the user
            doesn't actually care about (stale exploratory zips, other
            users' zip sets, etc.). When None, processes every matching
            listing — keep the old behavior for compatibility.

    Returns:
        Number of listings processed
    """
    engine = get_engine(db_path)
    session = get_session(engine)

    try:
        # Get listings needing utility analysis
        query = session.query(ListingModel).filter(
            ListingModel.description.isnot(None), ListingModel.description != ""
        )

        # Sold listings are historical — tenant utilities don't apply.
        if listing_mode is not None:
            query = query.filter(ListingModel.listing_mode == listing_mode)
        else:
            query = query.filter(
                (ListingModel.listing_mode != "sold")
                | (ListingModel.listing_mode.is_(None))
            )

        # Scope to the user's actual zip set, when provided.
        if target_zip_codes:
            query = query.filter(ListingModel.zip_code.in_(target_zip_codes))

        if not force_reanalyze:
            # Only get listings where ALL utility fields are NULL
            query = query.filter(
                ListingModel.util_water.is_(None),
                ListingModel.util_trash.is_(None),
                ListingModel.util_gas.is_(None),
                ListingModel.util_electric.is_(None),
                ListingModel.util_sewer.is_(None),
                ListingModel.util_internet.is_(None),
            )

        listings = query.all()

        if not listings:
            logger.info("No listings need utility extraction")
            return 0

        if invoker is None:
            raise ValueError(
                "invoker is required for utility extraction but was not provided. "
                "Pass a ClaudeInvoker instance to run_utilities_extraction()."
            )

        logger.info(f"Processing {len(listings)} listings for utility extraction")

        # Process in batches
        processed = 0
        for i in range(0, len(listings), batch_size):
            batch = listings[i : i + batch_size]
            batch_num = i // batch_size + 1
            total_batches = (len(listings) + batch_size - 1) // batch_size

            logger.info(f"Batch {batch_num}/{total_batches}: {len(batch)} listings")

            # Prepare batch data
            batch_data = [
                {
                    "id": l.url or l.listing_id,  # Use URL as ID for matching
                    "address": l.address or "Unknown",
                    "desc": (l.description or "")[:1500],  # Truncate long descriptions
                }
                for l in batch
            ]

            # Extract utilities
            results = extract_utilities_batch(batch_data, invoker=invoker)

            # Create lookup by ID
            results_by_id = {r["id"]: r for r in results}

            # Update database
            for listing in batch:
                listing_id = listing.url or listing.listing_id
                if listing_id in results_by_id:
                    r = results_by_id[listing_id]
                    # Only write non-None values (fallback returns None to allow retry)
                    if r["water"] is not None:
                        listing.util_water = r["water"]
                    if r["trash"] is not None:
                        listing.util_trash = r["trash"]
                    if r["gas"] is not None:
                        listing.util_gas = r["gas"]
                    if r["electric"] is not None:
                        listing.util_electric = r["electric"]
                    if r["sewer"] is not None:
                        listing.util_sewer = r["sewer"]
                    if r["internet"] is not None:
                        listing.util_internet = r["internet"]
                    processed += 1

            session.commit()
            logger.info(f"  Updated {len(batch)} listings")

        logger.info(f"Utility extraction complete: {processed} listings processed")
        return processed

    finally:
        session.close()


def update_utilities_from_results(
    results_file: str, db_path: str = "listings.db"
) -> int:
    """
    Update database from a pre-computed results file.

    Args:
        results_file: Path to JSON file with utility results
        db_path: Path to SQLite database

    Returns:
        Number of listings updated
    """
    with open(results_file) as f:
        results = json.load(f)

    engine = get_engine(db_path)
    session = get_session(engine)

    try:
        updated = 0
        for r in results:
            listing_id = r["id"]

            # Find listing by URL
            listing = (
                session.query(ListingModel)
                .filter(ListingModel.url == listing_id)
                .first()
            )

            if listing:
                listing.util_water = r.get("water", False)
                listing.util_trash = r.get("trash", False)
                listing.util_gas = r.get("gas", False)
                listing.util_electric = r.get("electric", False)
                listing.util_sewer = r.get("sewer", False)
                listing.util_internet = r.get("internet", False)
                updated += 1

        session.commit()
        logger.info(f"Updated {updated} listings from {results_file}")
        return updated

    finally:
        session.close()


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) > 1 and sys.argv[1] == "--from-file":
        # Update from pre-computed results file
        if len(sys.argv) < 3:
            print(
                "Usage: python -m src.pipeline.utilities_phase --from-file <results.json>"
            )
            sys.exit(1)
        count = update_utilities_from_results(sys.argv[2])
        print(f"Updated {count} listings")
    else:
        # Run batch extraction
        force = "--force" in sys.argv
        count = run_utilities_extraction(force_reanalyze=force)
        print(f"Processed {count} listings")
