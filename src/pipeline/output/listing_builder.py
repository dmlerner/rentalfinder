"""Listing row building functions for sheet output."""

from src.models.analysis import ListingAnalysis
from src.models.listing import Listing
from src.pipeline.output.helpers import (
    calc_effective_rent,
    to_single_line,
    to_str,
    util_symbol,
)
from src.pipeline.output.link_formatters import (
    format_directions_link,
    format_images_link,
)
from src.pipeline.output.scoring import calc_overall_score
from src.pipeline.output.status import determine_status


def extract_dog_info(
    listing: Listing,
    analysis: ListingAnalysis | None,
) -> tuple:
    """Extract dog score and notes from listing/analysis."""
    if analysis:
        return analysis.dog.score, analysis.dog.notes
    return listing.dog_score or 3, listing.dog_notes or ""


def build_dog_notes(
    listing: Listing,
    base_notes: str,
    over_budget: bool,
    non_target_city: bool,
) -> str:
    """Build dog notes with flags for pets, budget, and location issues."""
    notes = base_notes

    combined_text = " ".join(
        filter(
            None,
            [
                listing.title or "",
                listing.description or "",
                listing.amenities or "",
            ],
        )
    ).lower()

    if any(x in combined_text for x in ["no pets", "no dogs", "cats only"]):
        notes = f"[NO PETS LISTED - ask anyway] {notes}"

    if over_budget:
        notes = f"[OVER MAX BUDGET] {notes}"

    if non_target_city and listing.city:
        notes = f"[NOT IN TARGET AREA: {listing.city}] {notes}"

    return notes


def build_listing_row(
    listing: Listing,
    analysis: ListingAnalysis | None,
    existing_status: str | None,
    today: str,
    over_budget: bool,
    non_target_city: bool,
) -> dict[str, str]:
    """Build row data for a single listing."""
    dog_score, dog_notes = extract_dog_info(listing, analysis)
    dog_notes = build_dog_notes(listing, dog_notes, over_budget, non_target_city)

    scores = calc_overall_score(listing, analysis)
    status = determine_status(listing, analysis, existing_status)

    return {
        "Status": status,
        "City": to_str(listing.city),
        "Zip": to_str(listing.zip_code),
        "$": to_str(listing.price),
        "Eff$": to_str(calc_effective_rent(listing)),
        "Bed": to_str(listing.bedrooms),
        "Bath": to_str(listing.bathrooms),
        "Sqft": to_str(listing.sqft),
        "Dog": to_str(scores["dog"]),
        "Notes": to_str(dog_notes),
        "Look": to_str(scores["aesthetics"]),
        "Value": to_str(scores["value"]),
        "$Score": to_str(scores["price"]),
        "Size": to_str(scores["size"]),
        "Cmte": to_str(scores["commute"]),
        "Quiet": to_str(scores["quiet"]),
        "Work": format_directions_link(
            listing.drive_time_minutes,
            listing.address,
            listing.city,
            listing.zip_code,
            "work",
        ),
        "Oakdale": format_directions_link(
            listing.drive_time_oakdale,
            listing.address,
            listing.city,
            listing.zip_code,
            "oakdale",
        ),
        "Alex": format_directions_link(
            listing.drive_time_pine_hills,
            listing.address,
            listing.city,
            listing.zip_code,
            "pine_hills",
        ),
        "Score": to_str(scores["overall"]),
        "Schools": to_str(scores.get("schools")),
        "AI": "",  # Legacy path doesn't track analyzed_by; row_builder.py does.
        "Demo": to_str(scores["demographics"]),
        "White%": to_str(listing.demographics.white_pct if listing.demographics else None),
        "Black%": to_str(listing.demographics.black_pct if listing.demographics else None),
        "Asian%": to_str(listing.demographics.asian_pct if listing.demographics else None),
        "Hisp%": to_str(listing.demographics.hispanic_pct if listing.demographics else None),
        "Days": to_str(listing.days_on_market),
        "Mode": to_str(listing.listing_mode) or "rent",
        "HOA": to_str(listing.hoa_fees),
        "Tax": to_str(listing.property_tax),
        "Year": to_str(listing.year_built),
        "Lot": to_str(listing.lot_size_sqft),
        "Images": format_images_link(listing.drive_folder_url),
        "H2O": util_symbol(listing.util_water),
        "Trash": util_symbol(listing.util_trash),
        "Gas": util_symbol(listing.util_gas),
        "Elec": util_symbol(listing.util_electric),
        "Sewer": util_symbol(listing.util_sewer),
        "Net": util_symbol(listing.util_internet),
        "Phone": to_str(listing.contact_phone),
        "Contact": to_str(listing.contact_name),
        "Name": to_str(listing.building_name),
        "Type": to_str(listing.listing_type) or "listing",
        "Desc": to_single_line(listing.description),
        "Last": today,
    }
