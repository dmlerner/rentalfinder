"""Formatting utilities for TUI display - gradient colors, value formatting."""

from typing import Any


def get_gradient_color(
    value: float, min_val: float, max_val: float, invert: bool = False
) -> str:
    """
    Get gradient color from red (bad) to green (good).

    Args:
        value: Current value
        min_val: Minimum value in range
        max_val: Maximum value in range
        invert: If True, low values are good (green), high values are bad (red)

    Returns:
        RGB color string for rich markup
    """
    if value is None or min_val is None or max_val is None:
        return "white"

    # Avoid division by zero
    if max_val == min_val:
        return "rgb(255,255,0)"  # Yellow for single value

    # Normalize to 0-1 range
    normalized = (value - min_val) / (max_val - min_val)

    # Invert if needed (for price where low is good)
    if invert:
        normalized = 1 - normalized

    # Create gradient: red (0) -> yellow (0.5) -> green (1)
    if normalized < 0.5:
        # Red to yellow
        progress = normalized * 2  # 0-1 for this segment
        r = 255
        g = int(progress * 255)
        b = 0
    else:
        # Yellow to green
        progress = (normalized - 0.5) * 2  # 0-1 for this segment
        r = int((1 - progress) * 255)
        g = 255
        b = 0

    return f"rgb({r},{g},{b})"


def format_value_with_gradient(
    value: Any,
    min_val: float | None,
    max_val: float | None,
    invert: bool = False,
    format_str: str = "{}",
) -> str:
    """
    Format a value with gradient color markup.

    Args:
        value: The value to format
        min_val: Minimum value for gradient
        max_val: Maximum value for gradient
        invert: If True, low values are good (green)
        format_str: Format string for the value (e.g., "${:,.0f}" for price)

    Returns:
        Rich markup string with color
    """
    if value is None:
        return "?"

    color = get_gradient_color(value, min_val, max_val, invert)
    formatted = format_str.format(value)
    return f"[{color}]{formatted}[/{color}]"


def compute_min_max(listings: list[dict], key: str) -> tuple:
    """
    Compute min and max values for a key across listings.

    Args:
        listings: List of listing dicts
        key: Key to extract values from

    Returns:
        Tuple of (min_val, max_val), or (None, None) if no values
    """
    values = [l.get(key) for l in listings if l.get(key) is not None]
    if not values:
        return None, None
    return min(values), max(values)


def strip_city_zip_from_address(address: str) -> str:
    """
    Strip city and zip code from address, keeping only street address.

    Examples:
        "123 Main St, San Diego, CA 92101" -> "123 Main St"
        "456 Oak Ave, Chula Vista, CA" -> "456 Oak Ave"

    Args:
        address: Full address string

    Returns:
        Street address only (everything before first comma)
    """
    if not address:
        return ""

    # Split on first comma and take the first part (street address)
    parts = address.split(",", 1)
    return parts[0].strip()
