"""Nearest-school fallback for SABS-uncovered addresses.

When `boundary.assign_schools` returns `confidence="uncovered"` for a
level (the address falls outside every published attendance-boundary
polygon at that level), we need two distinct fallback paths:

`infer_district(lat, lon, level, pubschls)` — Φ0 / workstream A
    Returns the DISTRICT NAME for the uncovered address so that
    `access_set.enumerate_access_set` can enumerate T2 in-district
    options. Without this, T2 enumeration is silently dropped because
    it's gated on `assigned_district`. T4 (countywide charter) is
    address-independent and runs regardless.

`infer_assigned_school(lat, lon, level, pubschls)` — Φ14 / workstreams
    B.3+B.4. Returns the nearest comprehensive non-charter school
    record so `house.score_house` can fill in the floor signal at the
    level (caller labels confidence="low"). This is what achieves the
    Φ14 acceptance criterion of 100% SD-county coverage.

Both functions implement the same nearest-comprehensive-school-at-
level heuristic (filtering out charters / continuation / alternative /
special-ed / independent-study / community-day schools via the shared
`is_comprehensive` helper) and apply a `max_distance_mi` cap to avoid
guessing across county lines.

`infer_district` additionally applies an ambiguity check: if the
second-nearest school is from a different district AND within
`ambiguity_ratio` × the nearest distance, the function returns None
— surfacing "no district inferred" beats silently guessing wrong on
a district boundary. `infer_assigned_school` doesn't carry this check
because Φ14's confidence="low" label already signals the uncertainty.

The v4.1 plan originally proposed a 3-step procedure (ZIP-centroid →
nearest-school → None); we implement step 2 directly (nearest-school
at level) because the SABS-uncovered districts that matter (Bonsall,
Lakewood, Oakdale, National Elementary) each have a single distinct
district anchor at every level, so nearest-school-at-level resolves
unambiguously. Step 1 (ZIP-centroid map) requires extra infrastructure
that's not needed for current SD-county coverage.
"""

from __future__ import annotations

import logging
from typing import Literal

from src.scoring.schools.geom import haversine_mi
from src.scoring.schools.pubschls_loader import is_comprehensive

logger = logging.getLogger(__name__)

Level = Literal["elementary", "middle", "high"]

# Hard cap on inference distance — beyond this we're guessing across
# county lines and should return None instead.
_MAX_INFERENCE_DISTANCE_MI = 15.0

# If the second-nearest school at the level is from a different
# district and within this ratio of the nearest school's distance,
# the result is ambiguous and we return None.
_AMBIGUITY_RATIO = 1.2


def infer_district(
    lat: float,
    lon: float,
    level: Level,
    pubschls: dict,
    *,
    max_distance_mi: float = _MAX_INFERENCE_DISTANCE_MI,
    ambiguity_ratio: float = _AMBIGUITY_RATIO,
) -> str | None:
    """Infer the assigned district for an uncovered address at one level.

    Args:
        lat, lon: WGS84 coordinates.
        level: "elementary" | "middle" | "high".
        pubschls: loaded pubschls dict (from pubschls_loader.load_pubschls).
        max_distance_mi: above this, return None (no plausible inference).
        ambiguity_ratio: if the 2nd-nearest school at level is from a
            different district and within `ambiguity_ratio` × the
            nearest distance, return None.

    Returns:
        District name string, or None if no unambiguous inference is
        available.
    """
    candidates: list[tuple[float, str]] = []
    for s in pubschls.values():
        if s["level"] != level:
            continue
        if not s["district_name"]:
            continue
        # Skip non-comprehensive schools — see `is_comprehensive` in
        # pubschls_loader for the full filter set. Pre-2026-05-18 this
        # was an inline 3-substring check that omitted independent-study
        # and community-day schools, which could anchor inference for
        # SABS-uncovered addresses where one of those was the nearest
        # at level.
        if not is_comprehensive(s):
            continue
        # Skip countywide-lottery charters — they aren't tied to a
        # geographic district for boundary purposes (a school can be
        # located in district X but enroll countywide).
        if s.get("charter"):
            continue
        s_lat, s_lon = s.get("lat"), s.get("lon")
        if s_lat is None or s_lon is None:
            continue
        d = haversine_mi(lat, lon, s_lat, s_lon)
        candidates.append((d, s["district_name"]))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0])
    nearest_d, nearest_district = candidates[0]
    if nearest_d > max_distance_mi:
        return None

    # Check the next-nearest school from a *different* district. If it's
    # close in distance, the inference is ambiguous (border address).
    for d, district in candidates[1:]:
        if district == nearest_district:
            continue
        if d <= nearest_d * ambiguity_ratio:
            logger.debug(
                "District inference ambiguous at (%.4f, %.4f) level=%s: "
                "%s @ %.2fmi vs %s @ %.2fmi (ratio %.2f)",
                lat, lon, level, nearest_district, nearest_d,
                district, d, d / nearest_d,
            )
            return None
        break

    return nearest_district


def infer_assigned_school(
    lat: float,
    lon: float,
    level: Level,
    pubschls: dict,
    *,
    max_distance_mi: float = _MAX_INFERENCE_DISTANCE_MI,
) -> dict | None:
    """Φ14 / B.3+B.4 — nearest-school assignment for SABS-uncovered addresses.

    Returns the pubschls record of the nearest comprehensive non-charter
    school at the queried level, or None when no school is within
    `max_distance_mi`. The returned record is the same shape as a
    `pubschls.load_pubschls()` entry, so callers can pull `school_name`,
    `cds`, `district_name`, etc.

    Confidence semantics: the *caller* labels the result "low" — this
    function is a deterministic geometry query, not a confidence
    assertion. The "low" label is correct because this path runs only
    when SABS leaves the address uncovered, which means the answer is
    "nearest school in the district", not "school the kid is zoned to".

    Used by `house.score_house` to fill in floor signals for the four
    SABS-gap districts (Bonsall, Lakewood, Oakdale, National) plus any
    individual address SABS misses inside an otherwise-covered district.
    Together with the existing `infer_district` path, this achieves the
    Φ14 acceptance criterion: every SD-county address returns a non-null
    `envelope_composite`, with confidence surfaced.
    """
    best: tuple[float, dict] | None = None
    for s in pubschls.values():
        if s["level"] != level:
            continue
        if not s.get("school_name"):
            continue
        # Skip non-comprehensive schools — see `is_comprehensive` in
        # pubschls_loader for the full filter set.
        if not is_comprehensive(s):
            continue
        # Skip countywide-lottery charters — they aren't tied to the
        # geographic district. A boundary-zoned ES is what the family
        # gets *by default* if they do nothing; the charter is a
        # separate lottery path that the access-set enumerator already
        # surfaces independently.
        if s.get("charter"):
            continue
        s_lat, s_lon = s.get("lat"), s.get("lon")
        if s_lat is None or s_lon is None:
            continue
        d = haversine_mi(lat, lon, s_lat, s_lon)
        if d > max_distance_mi:
            continue
        if best is None or d < best[0]:
            best = (d, s)
    if best is None:
        return None
    return best[1]
