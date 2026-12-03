"""Sheet formatting subpackage.

Provides conditional formatting, column formatting, and dropdown validation
for Google Sheets.
"""

from .applier import (
    apply_column_formatting,
    apply_conditional_formatting,
    apply_dropdowns,
)
from .colors import COLORS
from .columns import (
    COLUMN_FORMAT_FIXED,
    DROPDOWN_CONFIGS,
    GRADIENT_COLUMNS,
    UTILITY_COLUMNS,
)
from .rules import (
    build_gradient_rules,
    build_status_rules,
    build_utility_rules,
    make_boolean_rule,
    make_column_range,
    make_gradient_rule,
)

__all__ = [
    # Colors
    "COLORS",
    # Columns
    "GRADIENT_COLUMNS",
    "COLUMN_FORMAT_FIXED",
    "UTILITY_COLUMNS",
    "DROPDOWN_CONFIGS",
    # Rules
    "make_column_range",
    "make_boolean_rule",
    "make_gradient_rule",
    "build_status_rules",
    "build_gradient_rules",
    "build_utility_rules",
    # Applier
    "apply_conditional_formatting",
    "apply_column_formatting",
    "apply_dropdowns",
]
