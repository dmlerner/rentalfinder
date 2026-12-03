"""Column definitions and formatting configuration."""

# Columns that should have conditional formatting with gradient colors
# Format: (column_name, higher_is_better)
GRADIENT_COLUMNS: list[tuple[str, bool]] = [
    ("$", False),  # Lower price is better (green)
    ("Eff$", False),  # Lower effective rent is better (green)
    ("Bed", True),  # More beds = more space
    ("Bath", True),  # More baths = better
    ("Sqft", True),  # More sqft = more space
    ("Dog", True),  # Higher is better (1-100)
    ("Look", True),  # Higher is better (1-100)
    ("Value", True),  # Higher is better (1-100)
    ("$Score", True),  # Higher is better (1-100) - price attractiveness score
    ("Size", True),  # Higher is better (1-100)
    ("Cmte", True),  # Higher is better (1-100) - commute score
    ("Quiet", True),  # Higher is better (1-100, quieter)
    ("Demo", True),  # Higher is better (1-100) - demographics score
    ("Schools", True),  # Higher is better (1-100) - CAASPP academic outcomes
    # Commute destination columns (Work, Oakdale, Wisdom, etc.) are dynamic per-user.
    # They're added via commute_columns parameter to build_gradient_rules().
    ("Score", True),  # Higher is better (weighted overall)
    ("Days", False),  # Fresher listings (fewer days) = green
    # Purchase-specific columns
    ("HOA", False),  # Lower HOA = better
    ("Tax", False),  # Lower property tax = better
    ("Year", True),  # Newer = better
    ("Lot", True),  # Bigger lot = better
    # Demographics - user preference for neighborhood composition
    ("White%", True),  # Higher = green
    ("Asian%", True),  # Higher = green
    ("Black%", False),  # Higher = red
    ("Hisp%", False),  # Higher = red
]

# Column formatting overrides (most columns auto-fit)
# Format: column_name -> (fixed_width_pixels or None for auto)
# All columns use CLIP (truncate) to keep rows short
COLUMN_FORMAT_FIXED: dict[str, int] = {
    # Clickable columns - very narrow, just need to click
    "URL": 30,
    "Images": 50,
    # Wide columns - fixed width, clipped
    "Desc": 300,
    "Notes": 200,
    "Dana Notes": 200,
}

# Utility columns that use checkmark/x formatting
UTILITY_COLUMNS: list[str] = ["H2O", "Trash", "Gas", "Elec", "Sewer", "Net"]

# Dropdown configurations
# Format: (column_name, list_of_options)
DROPDOWN_CONFIGS: list[tuple[str, list[str]]] = [
    ("Rating", ["1", "2", "3", "4", "5"]),
    ("State", ["Available", "Contacted", "Toured", "Applied", "Rejected", "Removed"]),
]

# Column group boundaries for visual borders between groups.
# These are column NAMES; indices are computed at formatting time from actual headers.
# Score and distance groups have dynamic boundaries handled in applier code.
COLUMN_GROUPS = [
    ["Address", "Rating", "State", "URL"],           # Identity
    ["City", "Zip"],                                   # Location
    ["$", "Eff$", "Bed", "Bath", "Sqft"],             # Basics
    # Scores group ends at "Score" (handled dynamically in applier)
    # Distance group ends at last commute column (handled dynamically in applier)
    ["White%", "Black%", "Asian%", "Hisp%"],          # Demographics
    ["Days", "Mode", "HOA", "Tax", "Year", "Lot"],   # Property
    ["Images", "H2O", "Trash", "Gas", "Elec", "Sewer", "Net"],  # Utilities
]
