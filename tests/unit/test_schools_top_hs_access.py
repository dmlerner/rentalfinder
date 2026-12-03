"""J.4 derived fields — top-HS reachability + summary string.

Tests `compute_top_hs_access()` and the `is_focus_list_hs()` helper
that drives it. Pure-function tests (no data files needed) + an
end-to-end integration test that runs through `score_house`.
"""

from __future__ import annotations
from pathlib import Path

import pytest

from src.scoring.schools.access_set import AccessOption
from src.scoring.schools.boundary import AssignedSchool
from src.scoring.schools.focus_list import (
    FOCUS_LIST,
    get_focus_list_entry,
    is_focus_list_hs,
)
from src.scoring.schools.top_hs_access import (
    DEFAULT_PADMIT_THRESHOLD,
    compute_top_hs_access,
)
from tests._school_data_helpers import school_data_loadable


# ---------------------------------------------------------------------------
# Focus-list membership.

def test_focus_list_has_22_entries():
    """v4.1 canonical count: 22 schools."""
    assert len(FOCUS_LIST) == 22


def test_focus_list_member_recognized_with_and_without_suffix():
    """SABS emits 'La Jolla High'; pubschls has 'La Jolla High School'. Both should match."""
    assert is_focus_list_hs("La Jolla High") is True
    assert is_focus_list_hs("La Jolla High School") is True
    assert is_focus_list_hs("La Jolla High") is True


def test_focus_list_handles_mt_carmel_period():
    """The SABS string is 'Mt. Carmel High' — period must not break the match."""
    assert is_focus_list_hs("Mt. Carmel High") is True


def test_non_focus_school_returns_false():
    assert is_focus_list_hs("Bonsall High") is False
    assert is_focus_list_hs("Oakdale High") is False
    assert is_focus_list_hs("Lincoln High") is False


def test_focus_list_handles_none_and_empty():
    assert is_focus_list_hs(None) is False
    assert is_focus_list_hs("") is False
    assert is_focus_list_hs("   ") is False


def test_get_focus_list_entry_returns_dataclass():
    e = get_focus_list_entry("Canyon Crest Academy")
    assert e is not None
    # Composite tracks the focus_list refresh; verify it's within the
    # Elite-band range (>=75) rather than pinning a specific integer.
    # The drift guard in test_focus_list.py keeps the integer within
    # 5 points of the live computation; pinning a specific number
    # here just forces dual-edits on every refresh.
    assert e.composite >= 75
    assert "T2" in e.tiers


# ---------------------------------------------------------------------------
# T1 reachability — zoned to a top-HS.

def _zoned(school_name: str, conf: str = "high") -> AssignedSchool:
    return AssignedSchool("high", school_name, None, None, "D", conf)


def test_t1_true_when_zoned_to_focus_list():
    out = compute_top_hs_access(_zoned("Canyon Crest Academy"), [])
    assert out.top_hs_reachable_T1 is True
    assert out.top_hs_best_padmit == 1.0
    assert out.top_hs_best_padmit_non_t4 == 1.0
    assert "Canyon Crest Academy (T1, 1.00)" in out.top_hs_access_summary


def test_t1_false_when_zoned_to_non_focus():
    out = compute_top_hs_access(_zoned("Bonsall High"), [])
    assert out.top_hs_reachable_T1 is False
    assert out.top_hs_best_padmit is None


def test_t1_false_when_assigned_h_is_none():
    out = compute_top_hs_access(None, [])
    assert out.top_hs_reachable_T1 is False


def test_t1_false_when_inferred_confidence_uncovered():
    """Inferred-school path with confidence='uncovered' should not credit T1."""
    out = compute_top_hs_access(_zoned("Bonsall High", conf="uncovered"), [])
    assert out.top_hs_reachable_T1 is False


def test_t1_false_when_inferred_low_confidence_even_if_focus_list():
    """A confidence='low' inferred match to a focus-list school is NOT T1.

    The plan §J.4 defines T1 as "zoned via attendance boundary". An
    inferred school (Φ14 nearest-school path) isn't really zoned — it's
    a low-confidence approximation. Even if the nearest school happens
    to be in the focus list, the T1 flag must stay False so the
    distinction between zoned and inferred is preserved.
    """
    out = compute_top_hs_access(_zoned("Canyon Crest Academy", conf="low"), [])
    assert out.top_hs_reachable_T1 is False
    # The school is in the focus list, just not strictly zoned —
    # falls through to other tiers if access set entries exist.


def test_t1_false_when_confidence_ambiguous():
    """§J.1 ambiguous overlay → T1 is False (we don't know which school)."""
    out = compute_top_hs_access(_zoned("Canyon Crest Academy", conf="ambiguous"), [])
    assert out.top_hs_reachable_T1 is False


# ---------------------------------------------------------------------------
# T4 reachability — countywide charter into a focus-list school.

def _opt(name: str, tier: str, p: float) -> AccessOption:
    return AccessOption(name, "cds", tier, p, 5.0, "D")


def test_t4_true_when_focus_list_charter_in_access_set():
    opts = [_opt("High Tech High North County", "T4_charter", 0.18)]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    assert out.top_hs_reachable_T4 is True
    assert "High Tech High North County (T4, 0.18)" in out.top_hs_access_summary


def test_t4_false_for_non_focus_charter():
    opts = [_opt("Some Other Charter", "T4_charter", 0.30)]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    assert out.top_hs_reachable_T4 is False


def test_t4_false_when_p_admit_below_threshold():
    """The §J.4 0.05 threshold: very-low odds don't count as reachable."""
    opts = [_opt("Preuss School UCSD", "T4_charter", 0.03)]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    assert out.top_hs_reachable_T4 is False


def test_t4_threshold_inclusive():
    """An option AT the threshold counts as reachable."""
    opts = [_opt("Preuss School UCSD", "T4_charter", DEFAULT_PADMIT_THRESHOLD)]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    assert out.top_hs_reachable_T4 is True


# ---------------------------------------------------------------------------
# T2 reachability — in-district lottery into focus-list HS.

def test_t2_true_for_focus_list_in_district_option():
    opts = [_opt("Canyon Crest Academy", "T2_district", 0.22)]
    out = compute_top_hs_access(_zoned("Torrey Pines High"), opts)
    assert out.top_hs_reachable_T2 is True
    assert "Canyon Crest Academy (T2, 0.22)" in out.top_hs_access_summary


def test_t2_false_when_only_non_focus_in_district():
    opts = [_opt("Some Other High", "T2_district", 0.40)]
    out = compute_top_hs_access(_zoned("Torrey Pines High"), opts)
    assert out.top_hs_reachable_T2 is False


# ---------------------------------------------------------------------------
# best_padmit_non_t4 — the v4.1 discriminating signal.

def test_best_padmit_non_t4_excludes_t4():
    """T4 reachability is near-tautological in the urbanized core — splitting
    isolates the high-signal flag for buyers choosing between zones."""
    opts = [
        _opt("High Tech High", "T4_charter", 0.18),       # T4 top-HS
        _opt("Canyon Crest Academy", "T2_district", 0.22),  # T2 top-HS
    ]
    # An address NOT zoned to a focus-list school.
    out = compute_top_hs_access(_zoned("Some Other High"), opts)
    assert out.top_hs_best_padmit == pytest.approx(0.22)  # T2 max
    assert out.top_hs_best_padmit_non_t4 == pytest.approx(0.22)


def test_best_padmit_non_t4_none_when_only_t4_reachable():
    """SITE-N case: T4 is the only top-HS access path → non_t4 must be None."""
    opts = [_opt("High Tech High North County", "T4_charter", 0.18)]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    assert out.top_hs_best_padmit == pytest.approx(0.18)
    assert out.top_hs_best_padmit_non_t4 is None


def test_best_padmit_includes_t1_at_1():
    """Zoned residents have effectively p_admit=1.0 for T1."""
    out = compute_top_hs_access(_zoned("Canyon Crest Academy"), [])
    assert out.top_hs_best_padmit == 1.0
    assert out.top_hs_best_padmit_non_t4 == 1.0


# ---------------------------------------------------------------------------
# Summary string formatting.

def test_summary_sorts_by_descending_padmit():
    opts = [
        _opt("Preuss School UCSD", "T4_charter", 0.06),
        _opt("High Tech High North County", "T4_charter", 0.20),
        _opt("Classical Academy", "T4_charter", 0.10),
    ]
    out = compute_top_hs_access(_zoned("Bonsall High"), opts)
    parts = out.top_hs_access_summary.split("; ")
    # Highest p_admit first.
    assert "High Tech High North County (T4, 0.20)" == parts[0]
    assert "Classical Academy (T4, 0.10)" == parts[1]
    assert "Preuss School UCSD (T4, 0.06)" == parts[2]


def test_summary_t3_renders_as_short_tier():
    """When Φ15 ships IDT modeling, T3_idt options must render as 'T3'
    (not 'T3_idt') in the summary string for visual consistency."""
    # Synthetic T3 entry pointing at a focus-list school (so it survives
    # the is_focus_list_hs filter inside compute_top_hs_access).
    t3_opt = AccessOption(
        school_name="Canyon Crest Academy",
        cds="cds",
        tier="T3_idt",
        p_admit=0.10,
        distance_mi=8.0,
        district_name="San Dieguito Union High",
    )
    out = compute_top_hs_access(_zoned("Bonsall High"), [t3_opt])
    # The summary entry uses the short tier label, not the verbose tier id.
    assert "(T3, 0.10)" in out.top_hs_access_summary
    assert "T3_idt" not in out.top_hs_access_summary


def test_summary_includes_t1_first():
    """T1 (zoned) leads the summary string even when its 'p_admit' is lower
    than other tiers — zoning is the headline access path."""
    opts = [_opt("High Tech High North County", "T4_charter", 0.20)]
    out = compute_top_hs_access(_zoned("Torrey Pines High"), opts)
    parts = out.top_hs_access_summary.split("; ")
    assert parts[0] == "Torrey Pines High (T1, 1.00)"


def test_empty_summary_when_nothing_reachable():
    """All-false case (Oakdale rural): summary is empty string."""
    out = compute_top_hs_access(_zoned("Oakdale High"), [])
    assert out.top_hs_access_summary == ""


# ---------------------------------------------------------------------------
# Projection into custom_scores shape.

def test_to_custom_scores_produces_expected_keys():
    out = compute_top_hs_access(_zoned("La Jolla High"), [])
    d = out.to_custom_scores()
    for k in (
        "school_top_hs_reachable_T1", "school_top_hs_reachable_T2",
        "school_top_hs_reachable_T3", "school_top_hs_reachable_T4",
        "school_top_hs_best_padmit", "school_top_hs_best_padmit_non_t4",
        "school_top_hs_access_summary",
    ):
        assert k in d, f"missing custom_scores key: {k}"


# ---------------------------------------------------------------------------
# End-to-end: score_house populates top_hs_access.

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])


@pytest.mark.skipif(not _have_data, reason="school data files not present")
def test_score_house_populates_top_hs_access():
    """End-to-end: score_house produces a non-None top_hs_access and
    flat_dict surfaces the J.4 keys for sheet rendering."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.house import score_house

    h = score_house(
        32.9281, -117.19765,  # Carmel Valley TP-zone
        caaspp=load_caaspp(),
        acgr=load_acgr(),
        cgr=load_cgr(),
    )
    assert h.top_hs_access is not None
    assert h.top_hs_access.top_hs_reachable_T1 is True  # zoned to TP

    flat = h.to_flat_dict()
    assert flat.get("school_top_hs_reachable_T1") is True
    assert flat.get("school_top_hs_access_summary"), \
        "summary should be non-empty for a TP-zoned address"


@pytest.mark.skipif(not _have_data, reason="school data files not present")
def test_hm_n_address_is_t4_only_top_hs_access():
    """SITE-N gets T4-only access (HTH NC reachable, no T1/T2/T3 top-HS)."""
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.house import score_house

    h = score_house(
        39.296, -105.176,  # SITE-N / Bonsall area
        caaspp=load_caaspp(), acgr=load_acgr(), cgr=load_cgr(),
    )
    assert h.top_hs_access is not None
    assert h.top_hs_access.top_hs_reachable_T1 is False
    assert h.top_hs_access.top_hs_reachable_T2 is False
    assert h.top_hs_access.top_hs_reachable_T4 is True
    # The non-T4 signal must be None — the discriminating decision flag
    # for SITE-N buyers (zero zoning/IDT access to any top-HS).
    assert h.top_hs_access.top_hs_best_padmit_non_t4 is None
