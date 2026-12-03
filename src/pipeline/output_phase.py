# src/pipeline/output_phase.py
"""Output phase: update Google Sheet and send email.

This module re-exports from the output subpackage for backwards compatibility.
New code should import directly from src.pipeline.output.
"""

# Re-export everything from the output subpackage
from src.pipeline.output.email_sender import send_email
from src.pipeline.output.helpers import (
    UTILITY_ESTIMATES,
)
from src.pipeline.output.helpers import (
    calc_effective_rent as _calc_effective_rent,
)
from src.pipeline.output.helpers import (
    to_single_line as _to_single_line,
)
from src.pipeline.output.helpers import (
    to_str as _to_str,
)
from src.pipeline.output.helpers import (
    util_symbol as _util_symbol,
)
from src.pipeline.output.link_formatters import (
    format_directions_link as _format_directions_link,
)
from src.pipeline.output.link_formatters import (
    format_images_link as _format_images_link,
)
from src.pipeline.output.link_formatters import (
    format_maps_link as _format_maps_link,
)
from src.pipeline.output.row_builder import build_sheet_row_for_user
from src.pipeline.output.scoring import calc_overall_score as _calc_overall
from src.pipeline.output.scoring import calc_value_score
from src.pipeline.output.sheet_updater import update_sheet, verify_listing_freshness
from src.pipeline.output.status import determine_status as _determine_status

__all__ = [
    "build_sheet_row_for_user",
    "calc_value_score",
    "update_sheet",
    "verify_listing_freshness",
    "send_email",
    # Private exports for backwards compatibility
    "_calc_overall",
    "_format_maps_link",
    "_format_directions_link",
    "_format_images_link",
    "_to_str",
    "_util_symbol",
    "_calc_effective_rent",
    "_to_single_line",
    "_determine_status",
    "UTILITY_ESTIMATES",
]
