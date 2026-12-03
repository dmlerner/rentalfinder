"""Common helper functions for output phase."""


def to_str(val) -> str:
    """Convert value to string, treating None as empty string. Strips whitespace."""
    if val is None:
        return ""
    return str(val).strip()


def util_symbol(val) -> str:
    """Convert utility bool to symbol: True=checkmark, False=x, None=empty."""
    if val is True:
        return "✓"
    elif val is False:
        return "✗"
    return ""


def to_single_line(val) -> str:
    """Convert to single line string (replace newlines with spaces)."""
    if val is None:
        return ""
    return str(val).replace("\n", " ").replace("  ", " ").strip()


# Estimated monthly utility costs in San Diego area
UTILITY_ESTIMATES = {
    "water": 60,  # ~$50-70/month
    "trash": 35,  # ~$30-40/month
    "gas": 40,  # ~$30-50/month
    "electric": 100,  # ~$80-120/month
    "sewer": 35,  # ~$30-40/month
    "internet": 65,  # ~$50-80/month
}


def calc_effective_rent(listing) -> int | None:
    """Calculate effective rent by subtracting estimated utility costs.

    If utilities are included in rent, the effective cost is lower.
    Returns None if price is not available.
    """
    if not listing.price:
        return None

    savings = 0

    # Check each utility - if True (included), add to savings
    if listing.util_water is True:
        savings += UTILITY_ESTIMATES["water"]
    if listing.util_trash is True:
        savings += UTILITY_ESTIMATES["trash"]
    if listing.util_gas is True:
        savings += UTILITY_ESTIMATES["gas"]
    if listing.util_electric is True:
        savings += UTILITY_ESTIMATES["electric"]
    if listing.util_sewer is True:
        savings += UTILITY_ESTIMATES["sewer"]
    if listing.util_internet is True:
        savings += UTILITY_ESTIMATES["internet"]

    return int(listing.price - savings)
