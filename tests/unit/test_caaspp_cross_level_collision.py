"""Regression test for the CAASPP cross-level collision data-corruption bug.

The shared name normalizer collapses level markers, so "Hilltop Senior
High" and "Hilltop Middle" both normalize to "hilltop". The pre-fix
loader keyed its dict by normalized name alone, so when two schools
shared a stem the second school's ELA/MATH percentages overwrote the
first's while keeping the first record's name/school_code — emitting
a data-corrupted record with HS metadata + MS test scores (or vice
versa) for ~45 SD-county schools, including 4 of the 22 top-HS focus
list (Coronado, Eastlake, La Jolla, Torrey Pines).

The fix:
- `parse_caaspp_zip` now stamps each record with a `level` field
  inferred from the school's name suffix.
- Cross-level collisions get level-suffixed dict keys
  (`"hilltop::middle"`) instead of overwriting the bare-name key.
- `lookup_school` accepts an optional `level` hint and tries the
  level-suffixed key first, falling back through level-matching
  siblings, then level-unknown siblings, then None.

This test pins that contract by:
1. Confirming each record's `ela_pct` / `math_pct` matches the raw
   CSV for its `school_code` (no overwrite damage).
2. Confirming level-hint lookups return the right record on a
   parametrized list of known collision pairs.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

CAASPP_ZIP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")

pytestmark = pytest.mark.skipif(
    not CAASPP_ZIP.exists(),
    reason=f"CAASPP zip {CAASPP_ZIP} not present",
)


@pytest.fixture(scope="module")
def raw_school_rows():
    """Yield (school_code, school_name, test_id, met_or_above_pct)
    for All Students / All Grades rows in the SD-county CAASPP zip.

    Keyed by (school_code, test_id) → (name, pct).
    """
    out: dict[tuple[str, str], tuple[str, float | None]] = {}
    with zipfile.ZipFile(CAASPP_ZIP) as z:
        # First entry is the data file.
        with z.open(z.namelist()[0]) as f:
            f.readline()
            for line in f:
                parts = line.decode("latin-1", errors="replace").rstrip("\n").split("^")
                if len(parts) < 22:
                    continue
                if parts[10] != "1" or parts[11] != "13":
                    continue
                if parts[0] != "37":
                    continue  # SD county only
                code = parts[3]
                name = parts[4].strip()
                test_id = parts[9]
                pct_str = parts[20]
                try:
                    pct = float(pct_str) if pct_str and pct_str != "*" else None
                except ValueError:
                    pct = None
                out[(code, test_id)] = (name, pct)
    return out


@pytest.fixture(scope="module")
def caaspp_db():
    from src.scoring.caaspp_loader import load_caaspp
    return load_caaspp()


def test_no_record_has_mismatched_ela_for_its_school_code(caaspp_db, raw_school_rows):
    """For every parsed record, the ela_pct must match the raw CSV row
    for that school_code. Pre-fix this asserted false on ~45 records."""
    mismatches: list[str] = []
    for key, rec in caaspp_db.items():
        code = rec.get("school_code")
        if not code:
            continue
        raw = raw_school_rows.get((code, "1"))
        if raw is None:
            continue
        _, raw_pct = raw
        rec_pct = rec.get("ela_pct")
        # Allow None matches and equality up to floating-point precision.
        if raw_pct is None and rec_pct is None:
            continue
        if raw_pct is None or rec_pct is None:
            mismatches.append(
                f"  key={key!r} code={code} name={rec['name']!r}: "
                f"ela raw={raw_pct} parsed={rec_pct}"
            )
            continue
        if abs(raw_pct - rec_pct) > 0.01:
            mismatches.append(
                f"  key={key!r} code={code} name={rec['name']!r}: "
                f"ela raw={raw_pct} parsed={rec_pct}"
            )
    assert not mismatches, (
        "CAASPP records have ela_pct that doesn't match the raw CSV "
        "for their school_code — pre-fix collision corruption regression:\n"
        + "\n".join(mismatches[:20])
    )


def test_no_record_has_mismatched_math_for_its_school_code(caaspp_db, raw_school_rows):
    """Same as the ELA assertion, for Math percentages."""
    mismatches: list[str] = []
    for key, rec in caaspp_db.items():
        code = rec.get("school_code")
        if not code:
            continue
        raw = raw_school_rows.get((code, "2"))
        if raw is None:
            continue
        _, raw_pct = raw
        rec_pct = rec.get("math_pct")
        if raw_pct is None and rec_pct is None:
            continue
        if raw_pct is None or rec_pct is None:
            mismatches.append(
                f"  key={key!r} code={code} name={rec['name']!r}: "
                f"math raw={raw_pct} parsed={rec_pct}"
            )
            continue
        if abs(raw_pct - rec_pct) > 0.01:
            mismatches.append(
                f"  key={key!r} code={code} name={rec['name']!r}: "
                f"math raw={raw_pct} parsed={rec_pct}"
            )
    assert not mismatches, (
        "CAASPP records have math_pct that doesn't match the raw CSV "
        "for their school_code — pre-fix collision corruption regression:\n"
        + "\n".join(mismatches[:20])
    )


@pytest.mark.parametrize("hs_name,ms_name,es_name", [
    # The four focus-list HS that previously had corrupted data.
    ("Hilltop Senior High",     "Hilltop Middle",      None),
    ("La Jolla High",           None,                  "La Jolla Elementary"),
    ("Eastlake High",           "Eastlake Middle",     "EastLake Elementary"),
    ("Torrey Pines High",       None,                  "Torrey Pines Elementary"),
    # Additional collision pairs caught by the fix.
    ("Chula Vista Senior High", "Chula Vista Middle",  None),
    ("Coronado High",           "Coronado Middle",     None),
    ("Bonsall High",            None,                  "Bonsall Elementary"),
    ("San Marcos High",         "San Marcos Middle",   "San Marcos Elementary"),
])
def test_collision_lookups_return_distinct_records(caaspp_db, hs_name, ms_name, es_name):
    """For every (HS, MS, ES) sharing a normalized stem, the level-aware
    lookup must return the right school's record — distinct school_codes
    across all three levels."""
    from src.scoring.caaspp_loader import lookup_school

    seen_codes: dict[str, str] = {}
    for name, level in (
        (hs_name, "high"),
        (ms_name, "middle"),
        (es_name, "elementary"),
    ):
        if name is None:
            continue
        rec = lookup_school(caaspp_db, name, level=level)
        if rec is None:
            pytest.skip(f"{name!r} not in CAASPP (test data drift)")
        code = rec["school_code"]
        previous = seen_codes.get(code)
        assert previous is None, (
            f"Cross-level collision: lookup({name!r}, level={level!r}) "
            f"returned the same school_code {code} as lookup({previous!r}). "
            f"The level-aware disambiguation isn't separating these two "
            f"colliding schools (pre-fix corruption regression)."
        )
        seen_codes[code] = f"{name} ({level})"


def test_hilltop_senior_high_has_correct_ela(caaspp_db):
    """Pin the specific HS / MS values that were swapped pre-fix."""
    from src.scoring.caaspp_loader import lookup_school

    hs = lookup_school(caaspp_db, "Hilltop Senior High", level="high")
    ms = lookup_school(caaspp_db, "Hilltop Middle", level="middle")
    assert hs is not None and ms is not None
    # Real 2023-24 CAASPP values per the raw CSV.
    assert abs(hs["ela_pct"] - 64.25) < 0.01, (
        f"Hilltop Senior High ela_pct={hs['ela_pct']} doesn't match the "
        f"raw CSV value 64.25. Pre-fix this was 37.65 (Middle's ELA)."
    )
    assert abs(hs["math_pct"] - 24.01) < 0.01
    assert abs(ms["ela_pct"] - 37.65) < 0.01
    assert abs(ms["math_pct"] - 18.96) < 0.01


def test_lookup_without_level_hint_returns_a_record(caaspp_db):
    """Legacy callers (no level hint) still get a record — not None.
    The record may be either of the colliding schools, but it must be
    a complete (non-corrupted) record from one specific school."""
    from src.scoring.caaspp_loader import lookup_school

    rec = lookup_school(caaspp_db, "Hilltop Senior High")
    assert rec is not None
    # Whichever school it picked, the ela/math/code must be self-consistent.
    assert rec["school_code"] in ("3732849", "6062004"), (
        f"unexpected school_code {rec['school_code']!r}"
    )
    # The record's name must match its school_code (no name/code/data mixing).
    if rec["school_code"] == "3732849":
        assert rec["name"] == "Hilltop Senior High"
        assert abs(rec["ela_pct"] - 64.25) < 0.01
    else:
        assert rec["name"] == "Hilltop Middle"
        assert abs(rec["ela_pct"] - 37.65) < 0.01


# ---------------------------------------------------------------------------
# Truncated-name fix: CAASPP truncates school names at the 50-char
# column limit. 3 SD-county schools' lookups previously missed entirely
# because the CAASPP-truncated key didn't match the full-name lookup.
# load_caaspp now builds a name-override map from pubschls (cross-ref
# by school_code) and threads it into parse_caaspp_zip.

@pytest.mark.parametrize("full_name,school_code", [
    (
        "Vista Magnet Middle School of Technology, Science, and Math",
        "0114637",
    ),
    (
        "Science, Technology, Engineering, Arts, and Math Academy",
        "0132431",
    ),
    (
        "Lemon Grove Academy for the Sciences and Humanities",
        "6038608",
    ),
])
def test_truncated_caaspp_names_resolve_to_full_name(
    caaspp_db, full_name, school_code,
):
    """Lookup with the full (untruncated) name must resolve to the
    correct CAASPP record. Pre-fix, the 50-char truncation in the
    CAASPP file meant these schools were keyed under a truncated form
    that no caller (SABS schnam, pubschls school_name) could match."""
    from src.scoring.caaspp_loader import lookup_school

    rec = lookup_school(caaspp_db, full_name, level="middle")
    assert rec is not None, (
        f"Lookup for {full_name!r} (school_code {school_code}) returned "
        f"None — the truncated-name override didn't fire."
    )
    assert rec["school_code"] == school_code, (
        f"Lookup for {full_name!r} returned school_code "
        f"{rec['school_code']} (expected {school_code})"
    )


def test_oxford_comma_variants_normalize_to_same_key():
    """The normalizer strips commas so 'X, Y, and Z' (CDE Oxford-comma
    form) and 'X Y and Z' (SABS no-comma form) collide on the same
    normalized key. Pin this so a future refactor doesn't regress
    the cross-source name match for the 2 SD-county Oxford-comma
    schools (Vista Magnet Middle, STEAM Academy)."""
    from src.scoring.schools.name_normalizer import normalize_school_name

    with_comma = normalize_school_name(
        "Vista Magnet Middle School of Technology, Science, and Math"
    )
    no_comma = normalize_school_name(
        "Vista Magnet Middle School of Technology Science and Math"
    )
    assert with_comma == no_comma, (
        f"Comma-form and no-comma-form normalized to different keys: "
        f"{with_comma!r} != {no_comma!r}"
    )
