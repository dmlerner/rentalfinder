"""Direct unit tests for `house.resolve_assigned_cds`.

Bridges between the two ncessch shapes the pipeline carries
(SABS 12-digit and Φ14-inferred pubschls 5-digit) to recover the
full 14-char CDS. Two consumers depend on this:

  - access_set CDS-based dedup: when SABS schnam differs from the
    current pubschls school_name (20 SD-county schools have been
    renamed since SABS's 2015-16 freeze — e.g. SABS "Lindbergh/
    Schweitzer Elementary" is now pubschls "Clairemont Canyons
    Academy"), name-string dedup misses; CDS is stable across
    renames and catches them all.

  - score_school's CAASPP school_code threading: the 21 SD-county
    schools whose CAASPP data was silently misattributed via
    same-name multi-district collisions (four "Central Elementary"s,
    Johnson / Jefferson / Magnolia pairs, etc.) all resolve through
    the cds[-7:] code path. Without resolve_assigned_cds returning
    the right CDS, those schools fall back to legacy name-only
    lookup that hits the wrong record.
"""
from __future__ import annotations

import pytest


def _assigned(level, ncessch, leaid=None, school_name="Test", district="Test", confidence="high"):
    from src.scoring.schools.boundary import AssignedSchool
    return AssignedSchool(
        level=level,
        school_name=school_name,
        ncessch=ncessch,
        leaid=leaid,
        district_name=district,
        confidence=confidence,
    )


def _fake_pubschls(*records):
    """Build a minimal pubschls dict from (cds, ncessch, district_code) tuples."""
    return {
        cds: {
            "cds": cds,
            "ncessch": ncessch,
            "district_code": district_code,
            "school_name": f"School at {cds}",
            "level": "high",
        }
        for cds, ncessch, district_code in records
    }


# ---------------------------------------------------------------------------
# SABS path (ncessch is 12 chars = leaid+school_id, leaid populated)
# ---------------------------------------------------------------------------


def test_sabs_path_resolves_when_leaid_and_ncessch_both_match():
    """The standard SABS case: leaid + ncessch[7:] both match."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(
        ("37683386039366", "05431", "0634320"),  # SDUSD Central Elementary
    )
    a = _assigned("elementary", ncessch="063432005431", leaid="0634320")
    assert resolve_assigned_cds(a, pubschls) == "37683386039366"


def test_sabs_path_rejects_when_leaid_differs():
    """Two schools share the same school_id (5-char ncessch) in
    different districts → only the one whose leaid matches wins."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(
        ("37683386039366", "05431", "0634320"),  # SDUSD
        ("37111110005431", "05431", "1111111"),  # Different district, same ncessch
    )
    # Request the SDUSD record specifically.
    a = _assigned("elementary", ncessch="063432005431", leaid="0634320")
    assert resolve_assigned_cds(a, pubschls) == "37683386039366"
    # Request the other-district record.
    a2 = _assigned("elementary", ncessch="111111105431", leaid="1111111")
    assert resolve_assigned_cds(a2, pubschls) == "37111110005431"


def test_sabs_path_handles_leading_zero_normalization():
    """leaid and district_code may be stored with leading zeros;
    the comparison strips them so a SABS leaid='0612880' matches
    pubschls district_code='0612880'."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(
        ("37680986038178", "01451", "0612880"),  # Springfield USD Central
    )
    a = _assigned("elementary", ncessch="061288001451", leaid="0612880")
    assert resolve_assigned_cds(a, pubschls) == "37680986038178"


# ---------------------------------------------------------------------------
# Φ14 path (ncessch is 5 chars from pubschls inference; leaid is None)
# ---------------------------------------------------------------------------


def test_phi14_path_resolves_via_ncessch_alone():
    """Φ14 inference path: AssignedSchool.ncessch is the 5-digit
    pubschls-form school_id, leaid=None. Match by ncessch alone
    (audit confirmed 0 ncessch collisions across SD districts)."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(
        ("37683043730058", "30058", "0683040"),
    )
    a = _assigned("high", ncessch="30058", leaid=None)
    assert resolve_assigned_cds(a, pubschls) == "37683043730058"


def test_phi14_path_matches_first_when_ncessch_unique():
    """When the 5-char ncessch is unique across pubschls, the Φ14
    path resolves cleanly without needing a leaid disambiguator."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(
        ("37683043730058", "30058", "0683040"),
        ("37111110099999", "99999", "1111111"),  # Unrelated
    )
    a = _assigned("high", ncessch="30058", leaid=None)
    assert resolve_assigned_cds(a, pubschls) == "37683043730058"


# ---------------------------------------------------------------------------
# None / no-match handling
# ---------------------------------------------------------------------------


def test_returns_none_when_pubschls_is_none():
    """Deployment without pubschls — function returns None instead of crashing."""
    from src.scoring.schools.house import resolve_assigned_cds

    a = _assigned("high", ncessch="30058", leaid="0683040")
    assert resolve_assigned_cds(a, None) is None


def test_returns_none_when_assigned_has_no_ncessch():
    """Uncovered + inference failed → no ncessch to resolve against."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(("37683043730058", "30058", "0683040"))
    a = _assigned("high", ncessch=None, leaid=None)
    assert resolve_assigned_cds(a, pubschls) is None


def test_returns_none_when_no_pubschls_record_matches():
    """Roster drift case: SABS lists a school that's no longer in
    pubschls (closed / renamed-without-CDS-preservation). Returns
    None so the caller falls back to the name-only dedup."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(("37683043730058", "30058", "0683040"))
    a = _assigned("high", ncessch="063432099999", leaid="0634320")  # ncessch 99999 not in pubschls
    assert resolve_assigned_cds(a, pubschls) is None


def test_returns_none_when_empty_string_ncessch():
    """Empty-string ncessch (sentinel for "absent") returns None
    rather than matching any record with an empty ncessch field."""
    from src.scoring.schools.house import resolve_assigned_cds

    pubschls = _fake_pubschls(("37683043730058", "30058", "0683040"))
    a = _assigned("high", ncessch="", leaid="0683040")
    assert resolve_assigned_cds(a, pubschls) is None
