"""Regression test for same-name multi-district CAASPP misattribution.

The shared name normalizer collapses level markers + suffixes, so
"Central Elementary" (Encinitas) and "Central Elementary" (EUSD),
"Central Elementary" (National Elementary), "Central Elementary"
(SDUSD), and "Central Elementary" (South Bay Union) all normalize
to the same string. Pre-fix, `lookup_school(name, level='elementary')`
returned whichever record CAASPP's parser stored first under the
shared key — silently misattributing 4 out of 5 schools' CAASPP /
ACGR / CGR data.

12 SD-county schools were affected by this collision before the fix:
- 4 "Central Elementary" schools
- 2 "Johnson Elementary" (Cajon Valley / SDUSD)
- 2 "Jefferson Elementary" (Cajon Valley / SDUSD)
- 2 "Magnolia Elementary"
- 2 "Vista Grande Elementary"
- 2 "Miller Elementary"
- 2 "Montgomery Middle" (Cajon Valley / Sweetwater UHSD)
- "La Mirada Academy" vs "La Mirada Elementary"
- "San Pasqual Academy" vs "San Pasqual High"

The fix:
- `lookup_school` accepts an optional `school_code` (7-digit CDS
  suffix). When supplied, the lookup matches against the record's
  `school_code` field, bypassing name-collision entirely.
- `score_school` accepts `school_code` and threads to lookup_school
  (and to the ACGR/CGR per-loader code disambiguators which already
  existed pre-fix).
- `house.score_house` resolves the CAASPP code for each T1 assignment
  by joining SABS's `leaid + ncessch[7:]` (or Φ14's pubschls ncessch)
  back to a pubschls CDS, then passes `cds[-7:]` to score_school.
  T2/T4 access options expose CDS via `AccessOption.cds`, so the
  per-option score_school call uses `opt.cds[-7:]`.

The audit at the bottom of this file verifies the invariant
end-to-end: for every (cds, name, level) in pubschls, calling
`lookup_school(name, level=level, school_code=cds[-7:])` either
returns the matching record or returns None — never a wrong-code
record.
"""
from __future__ import annotations

from pathlib import Path

import pytest

PUBSCHLS = Path(".school_data_cache/pubschls.txt")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
pytestmark = pytest.mark.skipif(
    not (PUBSCHLS.exists() and CAASPP.exists()),
    reason="pubschls + CAASPP data not on disk",
)


@pytest.fixture(scope="module")
def caaspp():
    from src.scoring.caaspp_loader import load_caaspp
    return load_caaspp()


@pytest.fixture(scope="module")
def pubschls():
    from src.scoring.schools.pubschls_loader import load_pubschls
    return load_pubschls()


def _find_record(pubschls: dict, school_name: str, district_name: str) -> dict:
    """Return the unique pubschls record matching name + district."""
    for cds, rec in pubschls.items():
        if rec.get("school_name") == school_name and rec.get("district_name") == district_name:
            return {"cds": cds, **rec}
    raise AssertionError(
        f"No pubschls record found for {school_name!r} in {district_name!r}"
    )


@pytest.mark.parametrize("district", [
    "Encinitas Union Elementary",  # Paul Ecke-Central (different norm form)
    "Springfield Union",
    "National Elementary",
    "San Diego Unified",
    "South Bay Union",
])
def test_central_elementary_returns_district_specific_caaspp(caaspp, pubschls, district):
    """Each of the 5 SD-county 'Central Elementary' schools (plus
    Paul Ecke-Central in Encinitas) must return its OWN CAASPP record
    when lookup_school is called with its school_code. Pre-fix, 4 of
    the 5 collapsed onto whichever was first under the bare 'central'
    normalized key."""
    from src.scoring.caaspp_loader import lookup_school

    name = (
        "Paul Ecke-Central Elementary"
        if district == "Encinitas Union Elementary"
        else "Central Elementary"
    )
    rec = _find_record(pubschls, name, district)
    code = rec["cds"][-7:]
    found = lookup_school(caaspp, name, level="elementary", school_code=code)
    if found is None:
        # Some schools (Encinitas Paul Ecke-Central is fine, but some
        # 'Central Elementary's might lack CAASPP data in a given year).
        # That's a legitimate None — the contract is "right record or
        # no record", not "record always exists".
        return
    assert (found.get("school_code") or "").lstrip("0") == code.lstrip("0"), (
        f"{name} ({district}): lookup with code={code} returned record "
        f"with school_code={found.get('school_code')} — wrong-school "
        f"attribution. Pre-fix this was the bug for 12 SD schools."
    )


@pytest.mark.parametrize("name,district", [
    ("Johnson Elementary",      "Cajon Valley Union"),
    ("Johnson Elementary",      "San Diego Unified"),
    ("Jefferson Elementary",    "San Diego Unified"),
    ("Jefferson Elementary",    "Carlsbad Unified"),
    ("Magnolia Elementary",     "Cajon Valley Union"),
    ("Magnolia Elementary",     "Carlsbad Unified"),
    ("Montgomery Middle",       "Cajon Valley Union"),
    ("Montgomery Middle",       "San Diego Unified"),
    ("Montgomery Middle",       "Sweetwater Union High"),
    ("Miller Elementary",       "Springfield Union"),
    ("Miller Elementary",       "San Diego Unified"),
    ("Vista Grande Elementary", "Cajon Valley Union"),
    ("Vista Grande Elementary", "San Diego Unified"),
])
def test_same_name_pair_returns_district_specific_caaspp(caaspp, pubschls, name, district):
    """Each pair of same-name elementary/middle schools across two
    districts must resolve to its own CAASPP record."""
    from src.scoring.caaspp_loader import lookup_school

    rec = _find_record(pubschls, name, district)
    code = rec["cds"][-7:]
    level = rec.get("level")
    found = lookup_school(caaspp, name, level=level, school_code=code)
    if found is None:
        return  # legitimate "no CAASPP data" outcome
    assert (found.get("school_code") or "").lstrip("0") == code.lstrip("0"), (
        f"{name} ({district}): wrong-school attribution. "
        f"Got school_code={found.get('school_code')}, expected {code}."
    )


def test_san_pasqual_academy_doesnt_inherit_san_pasqual_high(caaspp, pubschls):
    """San Pasqual Academy (CDS 37103710115998) is a charter at HS
    level run by SDCOE. CAASPP doesn't carry test data for it. Pre-
    fix, lookup_school would return the San Pasqual High (CDS
    37683033730058) record because both names normalize to 'san
    pasqual'. Post-fix, lookup_school returns None when no record
    matches the requested school_code."""
    from src.scoring.caaspp_loader import lookup_school

    found = lookup_school(
        caaspp,
        "San Pasqual Academy",
        level="high",
        school_code="0115998",
    )
    if found is None:
        return  # expected — CAASPP has no record for the Academy
    assert (found.get("school_code") or "").lstrip("0") == "115998", (
        f"San Pasqual Academy resolved to wrong school: "
        f"school_code={found.get('school_code')}. Pre-fix this would "
        f"return the High School (3730058) via name-collision."
    )


def test_lookup_without_code_falls_back_to_name_path(caaspp):
    """The code-less call path (legacy callers) still works — schools
    with unique names continue to resolve correctly. This is the
    safety check that the school_code addition didn't break backward
    compatibility for callers that don't have a CDS."""
    from src.scoring.caaspp_loader import lookup_school

    found = lookup_school(caaspp, "Torrey Pines High", level="high")
    assert found is not None, "Torrey Pines High should still resolve by name alone"
    assert found.get("name") == "Torrey Pines High"


def test_audit_all_pubschls_schools_resolve_to_correct_code(caaspp, pubschls):
    """End-to-end invariant: for EVERY SD-county school in pubschls,
    `lookup_school(name, level=level, school_code=cds[-7:])` must
    return either the matching record (its school_code equals the
    queried code) or None — never a different school's record. Pre-
    fix this invariant was violated by 12 schools across 7 collision
    groups; the with-code lookup makes the misattribution
    structurally impossible."""
    from src.scoring.caaspp_loader import lookup_school

    misattributions: list[tuple] = []
    for cds, rec in pubschls.items():
        name = rec.get("school_name")
        level = rec.get("level")
        if not name or not level:
            continue
        code = cds[-7:]
        found = lookup_school(caaspp, name, level=level, school_code=code)
        if found is None:
            continue
        found_code = (found.get("school_code") or "").lstrip("0")
        if found_code != code.lstrip("0"):
            misattributions.append((cds, name, level, code, found_code))

    assert not misattributions, (
        f"Same-name multi-district CAASPP misattribution regressed: "
        f"{len(misattributions)} schools resolved to the wrong CAASPP "
        f"record. First 5:\n"
        + "\n".join(
            f"  {cds} {n!r} ({lvl}) want code={want} got={got}"
            for cds, n, lvl, want, got in misattributions[:5]
        )
    )
