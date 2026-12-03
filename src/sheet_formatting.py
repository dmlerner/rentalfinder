"""Sheet formatting functions - thin wrapper for backward compatibility.

This module re-exports all formatting functionality from src/sheet/formatting/.
New code should import directly from src.sheet.formatting.
"""

# Import directly from submodules to avoid circular import through src/sheet/__init__.py
from src.sheet.formatting.applier import (
    apply_column_formatting,
    apply_conditional_formatting,
    apply_dropdowns,
)
from src.sheet.formatting.colors import COLORS
from src.sheet.formatting.columns import (
    COLUMN_FORMAT_FIXED,
    DROPDOWN_CONFIGS,
    GRADIENT_COLUMNS,
    UTILITY_COLUMNS,
)
from src.sheet.formatting.rules import (
    build_gradient_rules,
    build_status_rules,
    build_utility_rules,
    make_boolean_rule,
    make_column_range,
    make_gradient_rule,
)

__all__ = [
    "COLORS",
    "GRADIENT_COLUMNS",
    "COLUMN_FORMAT_FIXED",
    "UTILITY_COLUMNS",
    "DROPDOWN_CONFIGS",
    "make_column_range",
    "make_boolean_rule",
    "make_gradient_rule",
    "build_status_rules",
    "build_gradient_rules",
    "build_utility_rules",
    "apply_conditional_formatting",
    "apply_column_formatting",
    "apply_dropdowns",
]
