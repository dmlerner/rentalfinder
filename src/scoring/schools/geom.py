"""Shared geometry helpers for school-scoring distance + polygon work.

Pre-consolidation `_haversine_mi` was duplicated verbatim in
access_set.py and district_inference.py. Extracted here as the
single source of truth.
"""

from __future__ import annotations

import math

# WGS84 mean Earth radius in miles. Used for great-circle distances on
# the school-scoring scale (county-wide, sub-25mi).
EARTH_RADIUS_MI = 3958.756


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in miles between two WGS84 lat/lon points.

    Accurate to ~0.5% at SD county distances — well below the resolution
    needed for charter commute-cap filtering (12-25mi cap) or district
    inference (15mi cap). For exact commute time, route via OSRM (§C.4
    / Φ7) which the haversine pre-filter feeds into.
    """
    lat1r, lat2r = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1r) * math.cos(lat2r) * math.sin(dlon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(a))
