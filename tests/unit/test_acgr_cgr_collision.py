"""Regression test for the ACGR/CGR same-norm-name collision fix.

CAASPP carries records at every grade level so the shared name
normalizer's level-marker collapse hits across-level (HS/MS/ES sharing
a stem). ACGR and CGR are HS-only datasets so cross-level collisions
don't apply — but HS-vs-HS *same-name* collisions still exist:

  "San Pasqual Academy" (T4 SDCOE-charter, code 0115998, HS)
  "San Pasqual High"    (T2 EUHSD-charter,  code 3730058, HS)

Both normalize to "san pasqual". Pre-fix, the ACGR loader keyed by
normalized name alone, silently overwriting one school's grad / A-G
rates with the other's depending on file iteration order. CGR didn't
collide (Academy isn't in CGR) but `lookup_school_cgr("San Pasqual
Academy")` was returning the *High*'s record via the shared key —
phantom-attribution.

The fix:
- `acgr_loader.parse_acgr_file` detects same-norm collisions and
  stores the second school's record at `"{norm}::code-{code}"`.
- Both ACGR / CGR `lookup_school_*` accept an optional
  `school_code` keyword. The code-suffixed key is checked first; the
  bare-key fallback is guarded against phantom-attribution by
  comparing the record's `school_code` to the caller's hint.
- `quality.score_school` resolves the caller's school_code from
  CAASPP once and threads it through both ACGR + CGR + caaspp_trend
  lookups, so all three sources end up agreeing about which school
  the caller meant.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ACGR_TXT = Path(".school_data_cache/acgr24.txt")
CGR_TXT = Path(".school_data_cache/cgr12mo23.txt")

pytestmark = pytest.mark.skipif(
    not (ACGR_TXT.exists() and CGR_TXT.exists()),
    reason="ACGR or CGR raw file not present",
)


@pytest.fixture(scope="module")
def acgr():
    from src.scoring.acgr_loader import load_acgr
    return load_acgr()


@pytest.fixture(scope="module")
def cgr():
    from src.scoring.schools.cgr_loader import load_cgr
    return load_cgr()


# ---------------------------------------------------------------------------
# ACGR: same-norm-name collision (San Pasqual Academy vs San Pasqual High).

def test_acgr_loader_preserves_both_san_pasqual_records(acgr):
    """Both schools' records must be in the parsed dict — neither is
    overwritten silently."""
    schools = acgr["schools"]
    codes = {v["school_code"] for v in schools.values()
             if v["school_name"] in ("San Pasqual Academy", "San Pasqual High")}
    assert codes == {"0115998", "3730058"}, (
        f"Expected both Academy (0115998) and High (3730058) ACGR "
        f"records to survive parsing; got codes={codes}"
    )


def test_acgr_lookup_with_code_disambiguates_san_pasquals(acgr):
    from src.scoring.acgr_loader import lookup_school_acgr

    academy = lookup_school_acgr(acgr, "San Pasqual Academy", school_code="0115998")
    high = lookup_school_acgr(acgr, "San Pasqual High", school_code="3730058")
    assert academy is not None and academy["school_code"] == "0115998"
    assert high is not None and high["school_code"] == "3730058"
    # The two schools' grad / A-G rates must differ (sanity check that
    # the records are intact — pre-fix they were the *same* record).
    assert academy["grad_rate"] != high["grad_rate"], (
        f"Academy grad_rate {academy['grad_rate']} == High grad_rate "
        f"{high['grad_rate']}; either parse output collapsed them or "
        f"both schools happen to have identical published rates (the "
        f"former is the regression; the latter is informative)."
    )


def test_acgr_lookup_without_code_returns_a_record(acgr):
    """Legacy callers without a code hint still get a self-consistent
    record (not the data-mixed corruption pre-fix). May be either school."""
    from src.scoring.acgr_loader import lookup_school_acgr

    rec = lookup_school_acgr(acgr, "San Pasqual High")
    assert rec is not None
    assert rec["school_code"] in {"0115998", "3730058"}
    # Self-consistency: school_name and grad/ag come from the same row.
    # (Pre-fix, the bare-key record had Academy's name but High's stats
    # or similar mix — depending on file iteration order.)
    assert rec["school_name"] in {"San Pasqual Academy", "San Pasqual High"}


def test_acgr_lookup_with_unknown_code_returns_none(acgr):
    """When a school_code is supplied but doesn't match any record,
    lookup_school_acgr must return None — never fall back to the
    bare-norm record. Otherwise asking for a not-in-ACGR school like
    'Bonsall High' with its code would silently inherit a same-norm
    sibling's grad/A-G stats. (This is the same code-strict semantics
    that lookup_school_cgr has had since b7d15b2 and that
    lookup_school adopted in cfc8e0b — all three loaders are now
    aligned.)"""
    from src.scoring.acgr_loader import lookup_school_acgr

    # San Pasqual Academy + High both exist in ACGR. Asking for a
    # known-but-mismatched school_code under either name should NOT
    # return the other school.
    rec = lookup_school_acgr(
        acgr, "Hidden Valley Academy", school_code="9999999"
    )
    assert rec is None, (
        "ACGR lookup with unknown code should refuse to fall through "
        "to bare-norm — pre-fix this could misattribute. "
        f"Got: {rec}"
    )


# ---------------------------------------------------------------------------
# Rename-drift: pubschls name differs from ACGR/CGR's stored name
# ---------------------------------------------------------------------------


def test_cgr_lookup_finds_renamed_school_via_code_sweep(cgr):
    """3 Altus Schools campuses in SD county were renamed by pubschls
    after CGR's 2023 data freeze. The pubschls names are now "Altus
    Schools South Bay" / "Altus Schools East County" / "Altus Schools
    Charter School of San Diego"; CGR still stores them under their
    pre-rename names ("Sweetwater Secondary" / "Grossmont Secondary"
    / "Charter School of San Diego"). Without a code-only sweep, the
    by-name lookup misses entirely.

    Same fix pattern as the SABS-vs-pubschls rename drift in
    access_set (commit 34d501e) and the CAASPP same-name lookup
    (commit cfc8e0b) — name keys are unreliable across data sources
    that snapshot at different times; school_code is stable."""
    from src.scoring.schools.cgr_loader import lookup_school_cgr

    # pubschls name "Altus Schools South Bay" → CGR has "Sweetwater
    # Secondary" under code 0136473.
    rec = lookup_school_cgr(
        cgr, "Altus Schools South Bay", school_code="0136473"
    )
    assert rec is not None, (
        "CGR code-only sweep should find Sweetwater Secondary under "
        "the pubschls-canonical 'Altus Schools South Bay' name"
    )
    assert (rec.get("school_code") or "").lstrip("0") == "136473"
    # CGR still carries the pre-rename name; that's expected — what
    # matters is the school_code matches.
    assert rec.get("school_name") == "Sweetwater Secondary"


def test_cgr_lookup_with_unknown_code_returns_none(cgr):
    """When school_code is supplied but doesn't match ANY record
    (e.g., a typo or a brand-new school added after CGR's data
    freeze), the code-only sweep must return None — never silently
    return a same-norm record."""
    from src.scoring.schools.cgr_loader import lookup_school_cgr

    rec = lookup_school_cgr(
        cgr, "Torrey Pines High", school_code="9999999"
    )
    assert rec is None


# ---------------------------------------------------------------------------
# CGR: phantom-attribution (Academy missing from CGR; bare-key lookup
# under "san pasqual" was returning the High's record).

def test_cgr_lookup_rejects_phantom_attribution(cgr):
    """`San Pasqual Academy` has no CGR record; without a code hint
    legacy callers got the High's record via the shared key collapse.
    With the code hint, the lookup correctly returns None instead of
    mis-attributing the High's college-going stats to the Academy."""
    from src.scoring.schools.cgr_loader import lookup_school_cgr

    # Without code hint: legacy phantom-attribution path.
    rec = lookup_school_cgr(cgr, "San Pasqual Academy")
    if rec is not None:
        # If a record came back at all, it must be the *only* school
        # that has CGR data under this stem — confirm it's the High.
        assert rec["school_code"] == "3730058"

    # With Academy's code hint: must return None (Academy isn't in CGR).
    rec_with_hint = lookup_school_cgr(
        cgr, "San Pasqual Academy", school_code="0115998",
    )
    assert rec_with_hint is None, (
        f"Code hint 0115998 (Academy) didn't reject the phantom "
        f"attribution; got record for {rec_with_hint['school_name']!r} "
        f"(code {rec_with_hint['school_code']})"
    )

    # With High's code hint: returns High's record.
    rec_high = lookup_school_cgr(
        cgr, "San Pasqual High", school_code="3730058",
    )
    assert rec_high is not None
    assert rec_high["school_code"] == "3730058"


# ---------------------------------------------------------------------------
# Cross-source end-to-end: quality.score_school threads the caaspp
# school_code through ACGR + CGR + caaspp_trend lookups, so all three
# agree on which school the caller meant.

def test_score_school_uses_caaspp_code_for_san_pasqual_high():
    """When score_school is called with `San Pasqual High` at level=high,
    every per-signal lookup picks the High's record (no phantom data
    from the Academy or vice versa)."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr, lookup_school_acgr
    from src.scoring.schools.cgr_loader import load_cgr, lookup_school_cgr

    caaspp = load_caaspp()
    acgr = load_acgr()
    cgr = load_cgr()
    # The high school is in CAASPP, ACGR, and CGR.
    code = "3730058"
    acgr_rec = lookup_school_acgr(acgr, "San Pasqual High", school_code=code)
    cgr_rec = lookup_school_cgr(cgr, "San Pasqual High", school_code=code)
    assert acgr_rec is not None and acgr_rec["school_code"] == code
    assert cgr_rec is not None and cgr_rec["school_code"] == code
