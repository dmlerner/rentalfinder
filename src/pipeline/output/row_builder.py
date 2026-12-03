"""Build sheet rows for user-specific output."""

from typing import Any

from src.models.analysis import DogAnalysis, ListingAnalysis, ScamAnalysis
from src.models.listing import Listing
from src.pipeline.output.helpers import calc_effective_rent, to_str, util_symbol
from src.pipeline.output.link_formatters import (
    format_directions_link,
    format_images_link,
    format_maps_link,
)
from src.pipeline.output.scoring import calc_overall_score
from src.pipeline.output.status import determine_status


_CUSTOM_SCORES_PREFIX = "custom_scores."


def render_custom_columns(
    custom_scores: dict[str, Any] | None,
    custom_columns_config: list[dict] | None,
) -> dict[str, str]:
    """Render user-configured custom columns from a custom_scores dict.

    Each `custom_columns_config` entry is `{"name": str, "source": str}`
    where `source` is a dotted path like `"custom_scores.school_envelope"`.
    The function resolves the path against `custom_scores` and produces
    a sheet-ready string (None → ""). Missing/unknown sources render as
    blank cells so columns wired up before their upstream data lands
    don't break the row build.

    Used by Φ1 (workstream I) to surface UserScorer.calculate_custom_
    scores output into per-user Google Sheet tabs.
    """
    out: dict[str, str] = {}
    if not custom_columns_config:
        return out
    custom_scores = custom_scores or {}
    for cc in custom_columns_config:
        name = (cc.get("name") or "").strip()
        if not name:
            continue
        source = (cc.get("source") or "").strip()
        if source.startswith(_CUSTOM_SCORES_PREFIX):
            key = source[len(_CUSTOM_SCORES_PREFIX):]
            value = custom_scores.get(key)
        else:
            # Unknown source kind — render blank, log nothing (this is
            # the explicit-empty case so users can wire up columns whose
            # upstream data lands in a later workstream).
            value = None
        out[name] = to_str(value)
    return out


def build_sheet_row_for_user(
    listing: dict[str, Any],
    user_analysis: dict[str, Any] | None,
    user_id: str,
    max_budget: int = 999999,
    target_budget: int = 1500,
    target_cities: list[str] | None = None,
    existing_status: str | None = None,
    scoring_weights: dict[str, float] | None = None,
    commute_weights: dict[str, float] | None = None,
    commute_destinations: list[dict] | None = None,
    demographics_weights: dict[str, float] | None = None,
    custom_scores: dict[str, Any] | None = None,
    custom_columns: list[dict] | None = None,
) -> dict[str, str]:
    """Build a sheet row combining listing data with user-specific analysis.

    Args:
        listing: Raw listing data from listings table
        user_analysis: User-specific analysis from user_analysis table
        user_id: User identifier
        max_budget: Maximum budget for flagging over-budget listings
        target_budget: Target budget for value scoring (rewards being under)
        target_cities: List of target cities for flagging out-of-area listings
        existing_status: Existing status from sheet (to preserve date-based statuses)
        scoring_weights: User-specific scoring weights (e.g., {"dog": 0.3, "quiet": 0.2, ...})
        commute_weights: User-specific commute destination weights (deprecated, use commute_destinations)
        commute_destinations: List of commute destination dicts with name, address, weight

    Returns:
        Dict mapping column names to values for the sheet
    """
    # Convert dict to Listing object for helper functions
    listing_obj = Listing.from_dict(listing)

    # Build ListingAnalysis if we have user_analysis
    analysis_obj = None
    if user_analysis:
        analysis_obj = ListingAnalysis(
            dog=DogAnalysis(
                score=user_analysis.get("dog_score") or 50,
                notes=user_analysis.get("dog_notes") or "",
            ),
            aesthetics=user_analysis.get("aesthetics_score") or 50,
            value_score=user_analysis.get("value_score") or 50,
            scam=ScamAnalysis(is_scam=False, reason=""),
        )

    # Calculate all scores with user-specific weights and budget.
    # `custom_scores` carries the user-aware school envelope (filtered
    # by §J.3 eligibility + §G lottery toggle) so the "schools" sub-
    # score that feeds Overall matches the visible "Schools" custom
    # column. Without this, the two diverge whenever the user's
    # eligibility or lottery-layer-disable applied a filter.
    scores = calc_overall_score(
        listing_obj,
        analysis_obj,
        weights=scoring_weights,
        commute_weights=commute_weights,
        commute_destinations=commute_destinations,
        demographics_weights=demographics_weights,
        target_budget=target_budget,
        max_budget=max_budget,
        custom_scores=custom_scores,
    )

    # Calculate effective rent
    effective_rent = calc_effective_rent(listing_obj)

    # Build notes with flags
    notes_parts = _build_notes(listing, user_analysis, max_budget, target_cities)
    notes = " ".join(notes_parts)

    # Determine status
    first_seen_date = listing.get("first_seen_date")
    status = determine_status(
        listing_obj, analysis_obj, existing_status, first_seen_date
    )

    # Get address components for hyperlinks
    address = listing.get("address", "")
    city = listing.get("city", "")
    zip_code = listing.get("zip_code", "")

    row = _build_row_dict(
        listing,
        listing_obj,
        scores,
        effective_rent,
        status,
        notes,
        address,
        city,
        zip_code,
        user_id,
        commute_destinations,
    )

    # Render user-configured custom columns from the supplied custom_scores
    # dict. Missing/unknown sources render as blank cells — that's the
    # explicit-empty case so columns wired up before their upstream data
    # lands (J/K work) don't break the row build.
    if custom_columns:
        row.update(render_custom_columns(custom_scores, custom_columns))

    return row


def _build_notes(
    listing: dict[str, Any],
    user_analysis: dict[str, Any] | None,
    max_budget: int,
    target_cities: list[str] | None,
) -> list[str]:
    """Build notes list with flags."""
    notes_parts = []

    combined_text = " ".join(
        filter(
            None,
            [
                listing.get("title") or "",
                listing.get("description") or "",
                listing.get("amenities") or "",
            ],
        )
    ).lower()

    if any(x in combined_text for x in ["no pets", "no dogs", "cats only"]):
        notes_parts.append("[NO PETS LISTED - ask anyway]")

    price = listing.get("price")
    if price and price > max_budget:
        notes_parts.append(f"[OVER MAX BUDGET by ${price - max_budget}]")

    city = listing.get("city")
    if target_cities and city and city not in target_cities:
        notes_parts.append(f"[NOT IN TARGET AREA: {city}]")

    # Add dog notes from analysis
    if user_analysis and user_analysis.get("dog_notes"):
        notes_parts.append(user_analysis.get("dog_notes"))

    return notes_parts


def _build_row_dict(
    listing: dict[str, Any],
    listing_obj: Listing,
    scores: dict[str, float],
    effective_rent: int | None,
    status: str,
    notes: str,
    address: str,
    city: str,
    zip_code: str,
    user_id: str,
    commute_destinations: list[dict] | None = None,
) -> dict[str, str]:
    """Build the row dictionary with all columns."""
    row = {}

    # Basic listing data with hyperlinks
    row["Address"] = format_maps_link(address, city, zip_code)
    row["URL"] = listing.get("url", "")
    row["City"] = to_str(city)
    row["Zip"] = to_str(zip_code)
    row["$"] = to_str(listing.get("price"))
    row["Eff$"] = to_str(effective_rent)
    row["Bed"] = to_str(listing.get("bedrooms"))
    row["Bath"] = to_str(listing.get("bathrooms"))
    row["Sqft"] = to_str(listing.get("sqft"))
    row["Type"] = to_str(listing.get("listing_type")) or "listing"
    row["Days"] = to_str(listing.get("days_on_market"))
    row["First"] = to_str(listing.get("first_seen_date"))
    row["Last"] = to_str(listing.get("last_seen_date"))

    # Listing mode and purchase-specific fields
    row["Mode"] = to_str(listing.get("listing_mode")) or "rent"
    row["HOA"] = to_str(listing.get("hoa_fees"))
    row["Tax"] = to_str(listing.get("property_tax"))
    row["Year"] = to_str(listing.get("year_built"))
    row["Lot"] = to_str(listing.get("lot_size_sqft"))

    # Contact info
    row["Phone"] = to_str(listing.get("contact_phone"))
    row["Contact"] = to_str(listing.get("contact_name"))
    row["Name"] = to_str(listing.get("building_name"))

    # Utilities
    row["H2O"] = util_symbol(listing.get("util_water"))
    row["Trash"] = util_symbol(listing.get("util_trash"))
    row["Gas"] = util_symbol(listing.get("util_gas"))
    row["Elec"] = util_symbol(listing.get("util_electric"))
    row["Sewer"] = util_symbol(listing.get("util_sewer"))
    row["Net"] = util_symbol(listing.get("util_internet"))

    # Scores
    row["Dog"] = to_str(scores["dog"])
    row["Look"] = to_str(scores["aesthetics"])
    row["Value"] = to_str(scores["value"])
    row["$Score"] = to_str(scores["price"])
    row["Size"] = to_str(scores["size"])
    row["Cmte"] = to_str(scores["commute"])
    row["Quiet"] = to_str(scores["quiet"])
    row["Demo"] = to_str(scores["demographics"])
    row["Schools"] = to_str(scores.get("schools"))
    row["Score"] = to_str(scores["overall"])
    # Claude completeness flag. "claude_image" = full vision-based analysis,
    # "claude" = legacy pre-split tag (also full). Anything else (None,
    # "claude_text", "heuristic") means the Look/Dog scores in this row are
    # placeholder defaults, not real Claude output.
    analyzed_by = listing.get("analyzed_by") or ""
    row["AI"] = "✓" if analyzed_by in ("claude_image", "claude") else ""

    # Demographics
    row["White%"] = to_str(listing.get("white_pct"))
    row["Black%"] = to_str(listing.get("black_pct"))
    row["Asian%"] = to_str(listing.get("asian_pct"))
    row["Hisp%"] = to_str(listing.get("hispanic_pct"))

    # Generate commute columns based on user's destinations
    if commute_destinations:
        commute_times = listing.get("commute_times", {}) or {}
        if isinstance(commute_times, str):
            import json

            commute_times = json.loads(commute_times)

        for dest in commute_destinations:
            name = dest["name"]
            col_name = name.title()  # "utc" -> "Utc", "work" -> "Work"
            dest_data = commute_times.get(name) or {}
            minutes = dest_data.get("minutes") if isinstance(dest_data, dict) else None

            row[col_name] = format_directions_link(
                minutes, address, city, zip_code, name,
                destination_address=dest.get("address")
            )
    else:
        # Legacy fallback
        row["Work"] = format_directions_link(
            listing.get("drive_time_minutes"), address, city, zip_code, "work"
        )

    # Images link
    row["Images"] = format_images_link(listing.get("drive_folder_url"))

    # Status and notes
    row["Status"] = status
    row["Notes"] = to_str(notes)

    # Description (single line, truncated)
    from src.pipeline.output.helpers import to_single_line

    row["Desc"] = to_single_line(listing.get("description"))

    return row
