"""Color constants for sheet conditional formatting."""

# Standard colors used for formatting
COLORS: dict[str, dict[str, float]] = {
    "green": {"red": 0.2, "green": 0.8, "blue": 0.2},
    "yellow": {"red": 1.0, "green": 0.9, "blue": 0.4},
    "red": {"red": 0.9, "green": 0.3, "blue": 0.3},
    "light_green": {"red": 0.7, "green": 0.9, "blue": 0.7},
    "light_red": {"red": 0.95, "green": 0.7, "blue": 0.7},
    "orange": {"red": 1.0, "green": 0.6, "blue": 0.2},
    "blue": {"red": 0.3, "green": 0.5, "blue": 0.9},
    "lime": {"red": 0.6, "green": 0.9, "blue": 0.4},
}
