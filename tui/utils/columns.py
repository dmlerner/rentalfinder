"""Column definitions and configuration for the TUI data table."""



# Column definitions with headers, sort keys, and data keys
# Format: (header_with_sort_key, sort_column_name, data_key, invert_gradient)
COLUMN_DEFINITIONS = [
    # (header, sort_column, data_key, invert_for_gradient)
    ("rating", "rating", "rating", False),
    ("price", "price", "price", True),  # Low price = good
    ("sqft", "sqft", "sqft", False),  # High sqft = good
    ("price_per_sqft", "price_per_sqft", None, True),  # Calculated, low = good
    ("beds", "beds", "bedrooms", False),
    ("bath", "bath", "bathrooms", False),
    ("noise", "noise", "noise_score", False),  # High = quiet = good
    ("drive", "drive", "drive_time_minutes", True),  # Low = good
    ("weather_high", "weather_high", "weather_high_avg", True),  # Low = cool = good
    ("weather_low", "weather_low", "weather_low_avg", False),  # High = warm = good
    ("weather_precip", "weather_precip", "weather_precipitation_total", True),  # Low = good
    ("weather_rainy_days", "weather_rainy_days", "weather_rainy_days", True),  # Low = good
    ("city", "city", "city", None),  # No gradient
    ("address", "address", "address", None),  # No gradient
    ("zip", "zip", "zip_code", None),  # No gradient
]

# Base column headers with sort key indicators
BASE_COLUMN_HEADERS = [
    '([u]R[/u])',  # Rating - R key
    "[u]P[/u]rice",  # Price - P key
    "[u]S[/u]qFt",  # SqFt - S key
    "$/Sq[u]F[/u]t",  # Price per sqft - F key
    "[u]B[/u]eds",  # Beds - B key
    "Bat[u]h[/u]",  # Bath - H key
    "Q[u]u[/u]iet",  # Quiet - U key (higher score = quieter)
    "[u]D[/u]rive",  # Drive time - D key (from downtown)
    "H[u]i[/u]gh F",  # Highest avg high temp - I key
    "[u]L[/u]ow F",  # Lowest avg low temp - L key
    'Rai[u]n[/u]"',  # Total precipitation - N key
    "Rain[u]y[/u]Days",  # Rainy days per year - Y key
    "[u]C[/u]ity",  # City - C key
    "[u]A[/u]ddress",  # Address - A key
    "[u]Z[/u]ip",  # Zip - Z key
]

# Map column indices to sort column names
COLUMN_INDEX_MAP = {
    0: "rating",
    1: "price",
    2: "sqft",
    3: "price_per_sqft",
    4: "beds",
    5: "bath",
    6: "noise",
    7: "drive",
    8: "weather_high",
    9: "weather_low",
    10: "weather_precip",
    11: "weather_rainy_days",
    12: "city",
    13: "address",
    14: "zip",
}

# Map sort keys (keyboard) to column names
KEY_TO_COLUMN_MAP = {
    "r": "rating",
    "p": "price",
    "s": "sqft",
    "f": "price_per_sqft",
    "b": "beds",
    "h": "bath",
    "u": "noise",
    "d": "drive",
    "i": "weather_high",
    "l": "weather_low",
    "n": "weather_precip",
    "y": "weather_rainy_days",
    "c": "city",
    "a": "address",
    "z": "zip",
}

# Reverse mapping: column name to data key
COLUMN_TO_KEY_MAP = {
    "rating": "rating",
    "beds": "bedrooms",
    "price": "price",
    "price_per_sqft": "price_per_sqft",
    "sqft": "sqft",
    "bath": "bathrooms",
    "noise": "noise_score",
    "drive": "drive_time_minutes",
    "weather_high": "weather_high_avg",
    "weather_low": "weather_low_avg",
    "weather_precip": "weather_precipitation_total",
    "weather_rainy_days": "weather_rainy_days",
    "address": "address",
    "city": "city",
    "zip": "zip_code",
}


def get_column_headers(
    sort_column: str | None = None,
    sort_direction: str = "asc"
) -> list[str]:
    """
    Get column headers with optional sort indicator.

    Args:
        sort_column: Currently sorted column name
        sort_direction: "asc" or "desc"

    Returns:
        List of column header strings with sort arrows
    """
    columns = []
    for i, header in enumerate(BASE_COLUMN_HEADERS):
        col_name = COLUMN_INDEX_MAP.get(i)
        if sort_column and col_name == sort_column:
            arrow = "" if sort_direction == "asc" else ""
            columns.append(f"{header} {arrow}")
        else:
            # Reserve space with invisible placeholder
            columns.append(f"{header}  ")
    return columns
