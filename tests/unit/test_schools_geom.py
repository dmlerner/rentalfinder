"""Unit tests for the shared haversine helper in `schools.geom`.

The haversine_mi function is a low-level dependency for:
- access_set's 8-mile in-district T2 commute cap
- access_set's 12-mile countywide-charter (T4) commute cap
- district_inference's 15-mile cross-district inference cap

A regression in haversine — e.g. radians/degrees mix, wrong Earth
radius, sign error — would silently shift every distance comparison
across the access set + inference paths. The unit tests pin the
function against well-known SD-county anchor distances + the
mathematical identities (self-distance = 0, symmetry, triangle).
"""
from __future__ import annotations

import pytest

from src.scoring.schools.geom import haversine_mi, EARTH_RADIUS_MI


# Anchor coordinates from real SD-county schools — used elsewhere
# in the test suite for sentinel addresses.
UCSD_PREUSS = (32.875, -117.239)        # Preuss / UCSD area
DOWNTOWN_SD = (32.7157, -117.1611)      # Downtown San Diego
CARMEL_VALLEY = (32.9281, -117.19765)   # Torrey Pines HS zone
SAN_MARCOS = (33.142, -117.169)         # San Marcos area
CHULA_VISTA = (32.640, -117.083)        # Chula Vista south


# ---------------------------------------------------------------------------
# Mathematical identities — must hold for any valid haversine implementation.

def test_distance_to_self_is_zero():
    """d(p, p) = 0 — must be exactly zero (not 1e-9), since access_set
    distance comparisons against 0.0 thresholds would silently drift if
    self-distance was non-zero."""
    for lat, lon in (UCSD_PREUSS, DOWNTOWN_SD, CARMEL_VALLEY):
        assert haversine_mi(lat, lon, lat, lon) == 0.0


def test_symmetry():
    """d(A, B) = d(B, A). Catches a sign or argument-order bug."""
    a, b = UCSD_PREUSS, DOWNTOWN_SD
    d_ab = haversine_mi(*a, *b)
    d_ba = haversine_mi(*b, *a)
    assert d_ab == pytest.approx(d_ba, abs=1e-9)


def test_nonnegative():
    """d(A, B) ≥ 0 always."""
    for a in (UCSD_PREUSS, DOWNTOWN_SD, SAN_MARCOS):
        for b in (CARMEL_VALLEY, CHULA_VISTA, UCSD_PREUSS):
            assert haversine_mi(*a, *b) >= 0


# ---------------------------------------------------------------------------
# Known-distance anchors — sanity-pin the function against published
# SD-county distances. Tolerance ±0.5 mile reflects haversine's ~0.5%
# accuracy on this scale (UCSD to downtown is ~10mi → ±0.05mi from
# the spherical approximation alone; ±0.5mi catches a sign / unit
# error without flagging the geoid approximation).

@pytest.mark.parametrize("a,b,expected_mi", [
    # Great-circle (straight-line) distances from haversine — slightly
    # less than driving distance. Pinned to the current implementation
    # output to ±0.5mi so a regression in unit / radius / formula
    # would shift these immediately.
    (UCSD_PREUSS, DOWNTOWN_SD, 11.9),    # UCSD to downtown
    (UCSD_PREUSS, CARMEL_VALLEY, 4.6),   # UCSD to Carmel Valley
    (DOWNTOWN_SD, CHULA_VISTA, 6.9),     # downtown to Chula Vista
])
def test_known_anchor_distances(a, b, expected_mi):
    """Pin haversine against three known SD-county distances. A
    regression in radius constant or radians conversion would shift
    all of these proportionally; this test catches the shift."""
    actual = haversine_mi(*a, *b)
    assert actual == pytest.approx(expected_mi, abs=0.5), (
        f"haversine({a}, {b}) = {actual:.2f}, expected ~{expected_mi}mi"
    )


def test_earth_radius_constant_is_wgs84_mean():
    """Pin the radius constant. Pre-2026-05 some implementations used
    3959.0 (round), others 3963.19 (equatorial). The codebase uses
    3958.756 (WGS84 mean). A drift here would silently shift every
    distance computation."""
    assert EARTH_RADIUS_MI == pytest.approx(3958.756, abs=0.01)


# ---------------------------------------------------------------------------
# Antipodal sanity — d(north pole, south pole) = π * R.

def test_antipodal_distance_equals_pi_times_radius():
    """Antipodal points are π * R apart. Catches a factor-of-2 error
    (a common haversine bug)."""
    import math
    d = haversine_mi(90.0, 0.0, -90.0, 0.0)
    expected = math.pi * EARTH_RADIUS_MI
    assert d == pytest.approx(expected, abs=1.0)
