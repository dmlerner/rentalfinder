# src/pipeline/analysis/utilities.py
"""Utility extraction from listing descriptions."""

import re

from src.models.listing import Listing

# Pattern constants for utility detection
_ALL_UTILITIES_PHRASES = (
    "all utilities included",
    "all utilities paid",
    "all utilities are included",
    "includes all utilities",
    "owner pays all util",
)

_NO_UTILITIES_PHRASES = (
    "tenant pays all",
    "no utilities included",
    "utilities not included",
    "tenant responsible for all",
    "renter pays utilities",
)

_UTILITY_PATTERNS = {
    "water": ("water included", "water paid", "pays water", "includes water"),
    "trash": (
        "trash included",
        "trash paid",
        "pays trash",
        "includes trash",
        "garbage included",
    ),
    "gas": ("gas included", "gas paid", "pays gas", "includes gas"),
    "electric": (
        "electric included",
        "electricity included",
        "electric paid",
        "pays electric",
    ),
    "sewer": ("sewer included", "sewer paid", "pays sewer", "includes sewer"),
    "internet": (
        "internet included",
        "wifi included",
        "includes internet",
        "includes wifi",
    ),
    "heat": ("heat included", "heating included", "pays heat"),
    "cable": ("cable included", "pays cable"),
}


def _check_all_utilities(text: str) -> bool:
    """Check if text indicates all utilities included."""
    for phrase in _ALL_UTILITIES_PHRASES:
        if phrase in text:
            return True

    if re.search(r"utilities included(?!\s*[:\-])", text):
        if not re.search(r"utilities included\s*[-:]\s*\w", text):
            return True

    return False


def _check_no_utilities(text: str) -> bool:
    """Check if text indicates no utilities included."""
    for phrase in _NO_UTILITIES_PHRASES:
        if phrase in text:
            return True
    return False


def _find_included_utilities(text: str) -> list[str]:
    """Find specific utilities mentioned as included."""
    included = []

    for utility, patterns in _UTILITY_PATTERNS.items():
        for pattern in patterns:
            if pattern in text:
                included.append(utility)
                break

    paid_match = re.search(
        r"(water|gas|trash|electric|sewer)[,\s&]+"
        r"(water|gas|trash|electric|sewer)[,\s&]*"
        r"(water|gas|trash|electric|sewer)?\s*(paid|included)",
        text,
    )
    if paid_match:
        for g in paid_match.groups()[:-1]:
            if g and g not in included:
                included.append(g)

    return included


def extract_utilities(listing: Listing) -> str:
    """
    Extract utilities information from listing text.

    Returns:
        "all" - all utilities included
        "some" - some utilities included (with list)
        "none" - tenant pays all utilities
        "" - unknown/not mentioned
    """
    description = (listing.description or "").lower()
    amenities = (listing.amenities or "").lower()
    combined = f"{description} {amenities}"

    if _check_all_utilities(combined):
        return "all"

    if _check_no_utilities(combined):
        return "none"

    included = _find_included_utilities(combined)

    if included:
        if len(included) >= 4:
            return "all"
        return f"some:{','.join(sorted(included))}"

    return ""
