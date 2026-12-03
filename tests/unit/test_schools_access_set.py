"""Tests for the access-set envelope (T1 + T2 + T4) module."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.scoring.schools.access_set import (
    AccessOption,
    enumerate_access_set,
    envelope_score,
)

PUBSCHLS = Path(".school_data_cache/pubschls.txt")
pytestmark = pytest.mark.skipif(
    not PUBSCHLS.exists(),
    reason="pubschls.txt not present",
)


def test_envelope_floor_only_returns_floor():
    """Empty access set returns the floor unchanged."""
    assert envelope_score(70.0, [], {}) == 70.0


def test_envelope_worse_options_dont_reduce_floor():
    """Options with quality below floor contribute nothing."""
    opts = [
        AccessOption("Worse", "ABC", "T2_district", 0.5, 1.0, "D"),
    ]
    qualities = {"ABC": 50.0}  # below floor of 70
    assert envelope_score(70.0, opts, qualities) == 70.0


def test_envelope_better_option_adds_weighted_excess():
    """A better option lifts the score by p_admit × (option - floor)."""
    opts = [
        AccessOption("Better", "BCD", "T2_district", 0.4, 1.0, "D"),
    ]
    qualities = {"BCD": 90.0}
    # 70 + 0.4 * (90 - 70) = 70 + 8 = 78
    assert envelope_score(70.0, opts, qualities) == pytest.approx(78.0)


def test_envelope_multiple_options_sum():
    """Multiple options each add their weighted excess."""
    opts = [
        AccessOption("A", "A", "T2_district", 0.4, 1.0, "D"),
        AccessOption("B", "B", "T4_charter",  0.2, 5.0, "D"),
    ]
    qualities = {"A": 90.0, "B": 80.0}
    # 70 + 0.4 * 20 + 0.2 * 10 = 70 + 8 + 2 = 80
    assert envelope_score(70.0, opts, qualities) == pytest.approx(80.0)


def test_envelope_clamps_to_100():
    """The envelope never exceeds 100."""
    opts = [
        AccessOption("X", "X", "T2_district", 1.0, 1.0, "D"),
    ]
    # With p=1.0 and option=100 vs floor=70, naive would be 70 + 30 = 100.
    # Push beyond: p=1.0, option=200 (synthetic) → still clamps to 100.
    qualities = {"X": 200.0}
    assert envelope_score(70.0, opts, qualities) == 100.0


def test_enumerate_carmel_valley_includes_canyon_crest():
    """A Carmel Valley address should surface Canyon Crest Academy as T2.

    La Costa Canyon (also in San Dieguito UHSD) is ~12mi away — outside
    the 8mi in-district commute filter — so it should NOT appear.
    """
    # Carmel Valley coords
    opts = enumerate_access_set(
        lat=32.9281,
        lon=-117.19765,
        assigned_district="San Dieguito Union High",
        level="high",
    )
    names = [o.school_name for o in opts]
    assert any("Canyon Crest" in n for n in names), names


def test_enumerate_uc_area_includes_la_jolla_hs():
    """A UC/UTC-area SDUSD address should surface La Jolla High as T2."""
    # 3990 Nobel Dr area (UCSD/UTC)
    opts = enumerate_access_set(
        lat=32.8654,
        lon=-117.2231,
        assigned_district="San Diego Unified",
        level="high",
    )
    names = [o.school_name for o in opts]
    assert any("La Jolla" in n for n in names), names


def test_enumerate_charters_present_anywhere():
    """T4 charters appear regardless of district (within distance range)."""
    opts = enumerate_access_set(
        lat=32.8654, lon=-117.2231,  # UCSD area
        assigned_district="San Diego Unified",
        level="high",
    )
    charter_names = [o.school_name for o in opts if o.tier == "T4_charter"]
    assert charter_names, "expected at least one T4 charter option"


# Φ10/J.5 reach-side companion to the T1-zone regression gate: every
# T4-only focus-list charter must appear as a T4_charter option from
# at least one realistic SD-county address (within the 12-mile commute
# cap). Catches regressions in charter_classifier, _T4_OVERRIDE_CDS,
# the distance cap, and pubschls coordinate fidelity for the schools
# the user cares most about (the 5 focus-list T4 charters).
@pytest.mark.parametrize("charter,lat,lon,address_label", [
    ("Preuss School UCSD",          32.8654, -117.2231, "UCSD area"),
    ("High Tech High",              32.7157, -117.1611, "Downtown SD"),
    ("High Tech High North County", 33.142,  -117.169,  "San Marcos"),
    ("High Tech High Chula Vista",  32.640,  -117.083,  "Chula Vista"),
    ("Classical Academy High",      33.118,  -117.085,  "Springfield"),
])
def test_t4_focus_list_charter_reachable(charter, lat, lon, address_label):
    """Each T4-only focus-list charter must appear in the access set
    from a realistic-distance SD-county address. Regression gate for
    the T4 path: if charter_classifier breaks for any of these, this
    test fails per-charter so the breakage is visible at the level
    of the specific school.

    Coordinate choice: each address is within the 12-mile
    `_CHARTER_MAX_DISTANCE_MI` cap of its paired charter. The 5
    pairings together cover the geographic span of SD county
    (north / north-central / central-west / south) so any global
    regression (e.g. distance cap reduced to <12 mi, _T4_OVERRIDE_CDS
    cleared, pubschls latlon corruption) surfaces here."""
    opts = enumerate_access_set(
        lat=lat, lon=lon,
        assigned_district="San Diego Unified",
        level="high",
    )
    t4_names = {o.school_name for o in opts if o.tier == "T4_charter"}
    assert charter in t4_names, (
        f"focus-list T4 charter {charter!r} missing from "
        f"access_set at {address_label} ({lat}, {lon}). "
        f"Present T4 charters: {sorted(t4_names)}"
    )


def test_del_lago_academy_appears_as_t2_in_euhsd():
    """Del Lago Academy is the only T2-only focus-list HS (it has no
    T1 zone of its own and isn't a T4 countywide charter — Springfield
    Union HSD's magnet "Academy of Applied Science"). It must appear
    as a T2_district option from any EUHSD HS-level address within
    the 8-mile commute cap. Closes the last per-school focus-list
    reach gap (alongside the T1-zone and T4-charter regression
    gates).

    Magnet override: Del Lago carries a curated magnet p_admit (0.18)
    distinct from EUHSD's district default (0.30) — see
    `MagnetDB.lookup`. This test also implicitly guards that override
    path (a regression that drops magnet curation would surface as a
    p_admit of 0.30 instead of 0.18)."""
    opts = enumerate_access_set(
        lat=33.118, lon=-117.085,  # Springfield city center
        assigned_district="Springfield Union High",
        level="high",
    )
    del_lago = next(
        (o for o in opts
         if o.school_name == "Del Lago Academy - Campus of Applied Science"),
        None,
    )
    assert del_lago is not None, (
        f"Del Lago Academy missing from EUHSD HS access_set; got: "
        f"{[o.school_name for o in opts if o.tier == 'T2_district']}"
    )
    assert del_lago.tier == "T2_district", (
        f"Del Lago should be T2_district (in-district magnet); got "
        f"tier={del_lago.tier!r}"
    )
    # Magnet override should override the EUHSD default 0.30 with the
    # curated 0.18. A regression that loses the override would surface
    # here as 0.30.
    assert abs(del_lago.p_admit - 0.18) < 1e-6, (
        f"Del Lago magnet p_admit override expected 0.18 (curated), "
        f"got {del_lago.p_admit} — magnet override path may be broken"
    )


def test_enumerate_vista_usd_includes_mission_vista_high():
    """A Vista USD address must surface Mission Vista High as a T2
    option, even though CDE classifies it as "Alternative Schools of
    Choice" (because it's a thematic-magnet HS). The per-CDS override
    in pubschls_loader.COMPREHENSIVE_SOC_OVERRIDE_CDS forces is_compre-
    hensive=True for Mission Vista (CDS 37684520118430). Without the
    override, the "alternative" substring filter would silently drop
    a focus-list HS from Vista USD residents' T2 enumeration."""
    opts = enumerate_access_set(
        lat=33.225, lon=-117.300,  # Vista north — Mission Vista area
        assigned_district="Vista Unified",
        level="high",
    )
    names = [o.school_name for o in opts]
    assert "Mission Vista High" in names, (
        f"Mission Vista High missing from Vista USD HS access_set; "
        f"got: {names}"
    )


def test_enumerate_sdusd_middle_includes_kipp_and_college_prep():
    """An SDUSD middle-school address must surface KIPP Adelante (T2
    SDUSD-authorized charter) and College Preparatory Middle (T4
    countywide charter). Pre level-inference fix both were silently
    absent from middle-level access set — pubschls's "5-8" GS-served
    string returned None level."""
    opts = enumerate_access_set(
        lat=32.7790, lon=-117.1490,  # Linda Vista area, SDUSD
        assigned_district="San Diego Unified",
        level="middle",
    )
    names = {o.school_name for o in opts}
    assert "KIPP Adelante Preparatory Academy" in names, (
        f"KIPP Adelante missing from SDUSD middle access_set; got: {sorted(names)}"
    )
    assert "College Preparatory Middle" in names, (
        f"College Preparatory Middle missing from access_set; got: {sorted(names)}"
    )


def test_enumerate_excludes_t1_school_when_assigned_school_name_supplied():
    """`enumerate_access_set` must NOT list the T1-assigned school in
    its T2/T4 output when the caller threads through its name. Pre-fix
    SITE-N's Bonsall High appeared in the HS-level T2 list (district=
    Bonsall Unified matches; the T2 enumerator didn't know Bonsall
    High was also the T1 assignment), surfacing in audit logs as if it
    were an alternative lottery option. envelope_score's max(0, ...)
    clamp masked the bug in scoring but the visible access-option
    list (TopHSConfList, inspect_school_score) showed wrong info."""
    # Without the hint — Bonsall High leaks into the T2 list.
    leaky = enumerate_access_set(
        lat=39.296, lon=-105.176,  # Pine hills North
        assigned_district="Bonsall Unified",
        level="high",
    )
    leaky_names = {o.school_name for o in leaky}
    assert "Bonsall High" in leaky_names, (
        "test premise: without the hint, the T2 enumerator includes "
        "the T1 school. If pubschls changes and this assertion fails, "
        "re-validate the bug premise before deleting the test."
    )

    # With the hint — Bonsall High is correctly excluded.
    deduped = enumerate_access_set(
        lat=39.296, lon=-105.176,
        assigned_district="Bonsall Unified",
        level="high",
        assigned_school_name="Bonsall High",
    )
    deduped_names = {o.school_name for o in deduped}
    assert "Bonsall High" not in deduped_names, (
        f"assigned_school_name hint didn't filter Bonsall High from "
        f"T2 enumeration; got: {sorted(deduped_names)}"
    )
    # Other T4 options (HTH NC, Altus) survive.
    assert len(deduped_names) >= 1, "T4 charters should still surface"


def test_enumerate_excludes_t1_school_via_cds_when_sabs_name_differs():
    """When SABS schnam differs from pubschls school_name (20 SD-county
    schools were renamed since SABS's 2015-16 freeze — e.g. SABS
    'Lindbergh/Schweitzer Elementary' is now pubschls 'Clairemont
    Canyons Academy'), the name-string dedup fails. The CDS-based
    dedup catches it because CDS is stable across renames.

    Without either hint OR with only the (stale) SABS name → the school
    re-appears in T2 under its current pubschls name. With assigned_cds
    → it's correctly excluded."""
    sd_address = (32.819, -117.171)  # ~Clairemont Canyons (SDUSD)
    sabs_legacy_name = "Lindbergh/Schweitzer Elementary"
    pubschls_current_name = "Clairemont Canyons Academy"
    cds = "37683386039887"

    # Stale-name hint: still leaks the renamed school under its new name.
    leaky = enumerate_access_set(
        lat=sd_address[0], lon=sd_address[1],
        assigned_district="San Diego Unified",
        level="elementary",
        assigned_school_name=sabs_legacy_name,
    )
    leaky_names = {o.school_name for o in leaky}
    assert pubschls_current_name in leaky_names, (
        f"test premise: name-string dedup with the SABS legacy name "
        f"fails to filter the school's current pubschls name. If this "
        f"assertion fails, the school may have been renamed back or "
        f"the SABS/pubschls names re-aligned — re-audit the renamed "
        f"set before deleting the test. Names returned: {sorted(leaky_names)}"
    )

    # CDS hint: correctly excludes the school under its current name.
    deduped = enumerate_access_set(
        lat=sd_address[0], lon=sd_address[1],
        assigned_district="San Diego Unified",
        level="elementary",
        assigned_school_name=sabs_legacy_name,
        assigned_cds=cds,
    )
    deduped_names = {o.school_name for o in deduped}
    assert pubschls_current_name not in deduped_names, (
        f"assigned_cds hint didn't filter the renamed school from "
        f"T2 enumeration; got: {sorted(deduped_names)}"
    )


# ---------------------------------------------------------------------------
# Forward-coverage audits — curated dicts must resolve to pubschls.
# Same pattern as test_t4_override_cds_all_resolve_to_pubschls
# (charter_classifier), test_every_pubschls_magnet_has_curated_padmit
# (curation), and TestFocusListPubschlsAlignment (focus_list). Catches
# the silent-failure mode where a pubschls refresh renames a district
# (e.g. CDE district consolidation) or a charter, leaving the curated
# dict pointing at a stale key that the access_set lookup silently
# misses → fallback to the default p_admit, silently mis-calibrating
# the access set.

def test_district_t2_padmit_keys_resolve_to_pubschls():
    """Every key in _DISTRICT_T2_PADMIT must be a real district in
    current pubschls. A stale key silently routes lookups to
    _DISTRICT_T2_PADMIT_DEFAULT (0.25) — the access_set would then
    over- or under-credit the district relative to its curated rate.

    Today's curation pins 16 districts at non-default rates; all 16
    must resolve."""
    from src.scoring.schools.access_set import _DISTRICT_T2_PADMIT
    from src.scoring.schools.pubschls_loader import load_pubschls
    pubschls = load_pubschls()
    districts = {r["district_name"] for r in pubschls.values()
                 if r.get("district_name")}
    missing = sorted(d for d in _DISTRICT_T2_PADMIT if d not in districts)
    assert not missing, (
        f"{len(missing)} _DISTRICT_T2_PADMIT key(s) don't resolve to "
        f"current pubschls — lookup falls back to "
        f"_DISTRICT_T2_PADMIT_DEFAULT silently:\n"
        + "\n".join(f"  {d!r}" for d in missing)
    )


def test_countywide_charter_padmit_keys_resolve_to_pubschls():
    """Every key in _COUNTYWIDE_CHARTER_PADMIT must be a real
    school_name in current pubschls. A stale key silently routes
    lookups to _CHARTER_PADMIT_DEFAULT (0.15) — the per-charter
    override would never fire for a renamed school."""
    from src.scoring.schools.access_set import _COUNTYWIDE_CHARTER_PADMIT
    from src.scoring.schools.pubschls_loader import load_pubschls
    pubschls = load_pubschls()
    school_names = {r["school_name"] for r in pubschls.values()
                    if r.get("school_name")}
    missing = sorted(s for s in _COUNTYWIDE_CHARTER_PADMIT if s not in school_names)
    assert not missing, (
        f"{len(missing)} _COUNTYWIDE_CHARTER_PADMIT key(s) don't "
        f"resolve to current pubschls — lookup falls back to "
        f"_CHARTER_PADMIT_DEFAULT silently:\n"
        + "\n".join(f"  {s!r}" for s in missing)
    )
