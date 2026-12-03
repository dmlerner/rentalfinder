"""Parse filter commands for the TUI listing browser."""

from typing import Any

# Column name mapping (support unique prefixes)
FILTER_COLUMN_MAP = {
    "price": ["min_price", "max_price"],
    "beds": ["min_bedrooms", "max_bedrooms"],
    "baths": ["min_bathrooms", "max_bathrooms"],
    "sqft": ["min_sqft", "max_sqft"],
    "noise": ["max_noise_score"],
    "city": ["city"],
}


def parse_filter_command(command: str) -> dict[str, Any]:
    """
    Parse filter command like 'price:2000-3000 beds:1-2 city:chula'.

    Supports unique column prefixes (e.g., 'pr' for 'price').
    Supports removing filters with '-key' syntax (e.g., '-price' to remove price filters).
    Case-insensitive for both keys and values.

    Args:
        command: Filter command string

    Returns:
        Dictionary of filter key -> value (or None for removals)

    Raises:
        ValueError: For invalid filter syntax or ambiguous prefixes
    """
    filters = {}

    # Parse space-separated filter expressions
    for expr in command.split():
        # Check for removal syntax (e.g., '-price')
        if expr.startswith("-"):
            col_prefix = expr[1:].lower()
            matching_col = _find_matching_column(col_prefix)

            # Remove all filter keys for this column
            filter_keys = FILTER_COLUMN_MAP[matching_col]
            for key in filter_keys:
                filters[key] = None  # Set to None to signal removal
            continue

        if ":" not in expr:
            continue

        col_prefix, value = expr.split(":", 1)
        col_prefix = col_prefix.lower()

        matching_col = _find_matching_column(col_prefix)
        filter_keys = FILTER_COLUMN_MAP[matching_col]

        # Parse value based on column type
        if matching_col == "city":
            # Text filter (partial match, case-insensitive)
            filters["city"] = value.lower()
        elif "-" in value and not value.startswith("-"):
            # Range filter (e.g., 2000-3000)
            # Don't split on leading dash (negative numbers)
            parts = value.split("-", 1)
            if len(filter_keys) >= 2:
                if parts[0]:
                    filters[filter_keys[0]] = float(parts[0])
                if parts[1]:
                    filters[filter_keys[1]] = float(parts[1])
        else:
            # Single value
            if matching_col == "noise":
                filters[filter_keys[0]] = int(value)
            elif len(filter_keys) == 1:
                filters[filter_keys[0]] = value.lower()
            else:
                # Use as exact value (set both min and max)
                filters[filter_keys[0]] = float(value)
                filters[filter_keys[1]] = float(value)

    return filters


def _find_matching_column(col_prefix: str) -> str:
    """
    Find the column matching the given prefix.

    Args:
        col_prefix: Column name or unique prefix

    Returns:
        Full column name

    Raises:
        ValueError: If no match or ambiguous prefix
    """
    matching_col = None
    for col_name in FILTER_COLUMN_MAP.keys():
        if col_name.startswith(col_prefix):
            if matching_col:
                raise ValueError(f"Ambiguous column prefix '{col_prefix}'")
            matching_col = col_name

    if not matching_col:
        raise ValueError(f"Unknown column '{col_prefix}'")

    return matching_col


def merge_filters(existing: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """
    Merge new filters with existing ones, removing keys set to None.

    Args:
        existing: Current filter dictionary
        new: New filters to merge (None values = remove)

    Returns:
        Merged filter dictionary
    """
    result = existing.copy()
    for key, value in new.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = value
    return result
