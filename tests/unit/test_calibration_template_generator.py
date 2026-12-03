"""Tests for scripts/generate_calibration_templates.py.

Verifies the calibration-template generator produces structurally
correct skeletons for Φ4/Φ5/Φ6, merges idempotently, and preserves
operator-filled entries on re-run.
"""

from __future__ import annotations
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from generate_calibration_templates import (
    FOCUS_LIST_HS,
    _empty_entry,
    _merge_preserving_filled,
    build_charter_padmit_skeleton,
    build_t2_padmit_skeleton,
    build_top_hs_padmit_skeleton,
)
from tests._school_data_helpers import school_data_loadable


@pytest.fixture
def synthetic_pubschls():
    """Minimal pubschls dict covering enough schools to exercise the builders."""
    return {
        "37683380107219": {
            "cds": "37683380107219",
            "school_name": "San Diego High",
            "district_name": "San Diego Unified",
            "level": "high",
            "soc_type": "High Schools (Public)",
            "charter": False,
            "magnet": True,
            "doc": "54",
            "doc_type": "Unified School District",
        },
        "37683383731189": {
            "cds": "37683383731189",
            "school_name": "Preuss School UCSD",
            "district_name": "San Diego Unified",
            "level": "high",
            "soc_type": "High Schools (Public)",
            "charter": True,
            "magnet": False,
            "doc": "54",
            "doc_type": "Unified School District",
        },
        "37103710114694": {
            "cds": "37103710114694",
            "school_name": "High Tech High North County",
            "district_name": "San Diego County Office of Education",
            "level": "high",
            "soc_type": "High Schools (Public)",
            "charter": True,
            "magnet": False,
            "doc": "00",
            "doc_type": "County Office of Education (COE)",
        },
        "37683386039606": {
            "cds": "37683386039606",
            "school_name": "Franklin Elementary",
            "district_name": "San Diego Unified",
            "level": "elementary",
            "soc_type": "Elementary Schools (Public)",
            "charter": False,
            "magnet": True,
            "doc": "54",
            "doc_type": "Unified School District",
        },
        "37999999999999": {
            "cds": "37999999999999",
            "school_name": "Independent Study Continuation",
            "district_name": "San Diego Unified",
            "level": "high",
            "soc_type": "Continuation Schools",
            "charter": False,
            "magnet": False,
            "doc": "54",
            "doc_type": "Unified School District",
        },
        "37888888888888": {
            "cds": "37888888888888",
            "school_name": "Out-of-district School",
            "district_name": "Made Up District",  # not in P1/P2/P3
            "level": "high",
            "soc_type": "High Schools (Public)",
            "charter": False,
            "magnet": False,
            "doc": "54",
            "doc_type": "Unified School District",
        },
    }


# ---------------------------------------------------------------------------
# Empty-entry shape.

def test_empty_entry_has_required_calibration_fields():
    """Every calibration entry carries the fields the staleness audit reads."""
    e = _empty_entry()
    for k in ("p_admit", "source", "source_published_date", "year",
              "confidence", "note"):
        assert k in e, f"missing required field {k}"
    assert e["p_admit"] is None
    assert e["confidence"] == "low"


# ---------------------------------------------------------------------------
# Top-HS skeleton.

def test_top_hs_skeleton_has_one_entry_per_focus_list_tier_pair(synthetic_pubschls):
    """Focus-list HS yield (school, tier) entries — multi-tier HS multi-row."""
    out = build_top_hs_padmit_skeleton(synthetic_pubschls)
    assert out["_workstream"] == "Φ4 / J.2 — top-HS p_admit calibration"
    by_school = out["by_school"]
    # Preuss participates in T4 only — exactly 1 row.
    preuss_rows = [k for k in by_school if "Preuss" in k]
    assert len(preuss_rows) == 1
    assert "(T4)" in preuss_rows[0]
    # CCA participates in T2 + T3 — exactly 2 rows.
    cca_rows = [k for k in by_school if "Canyon Crest" in k]
    assert len(cca_rows) == 2


def test_top_hs_skeleton_resolves_cds_when_known(synthetic_pubschls):
    """When the focus-list school appears in pubschls, the CDS is wired in."""
    out = build_top_hs_padmit_skeleton(synthetic_pubschls)
    preuss = out["by_school"]["Preuss School UCSD (T4)"]
    assert preuss["cds"] == "37683383731189"
    # HTH NC also a charter — wire CDS.
    hth = out["by_school"]["High Tech High North County (T4)"]
    assert hth["cds"] == "37103710114694"


def test_top_hs_skeleton_propagates_eligibility_filter_note():
    """Schools with the eligibility filter (Preuss) surface it inline."""
    out = build_top_hs_padmit_skeleton({})
    preuss = out["by_school"]["Preuss School UCSD (T4)"]
    assert "income + first-gen" in preuss.get("eligibility_filter", "")


# ---------------------------------------------------------------------------
# Charter skeleton.

def test_charter_skeleton_excludes_focus_list(synthetic_pubschls):
    """Focus-list charters (Preuss, HTH NC) belong in top_hs_padmit, not here."""
    out = build_charter_padmit_skeleton(
        synthetic_pubschls,
        focus_list_names={hs["school"] for hs in FOCUS_LIST_HS},
    )
    by_cds = out["by_cds"]
    assert "37683383731189" not in by_cds, "Preuss should be in focus-list file"
    assert "37103710114694" not in by_cds, "HTH NC should be in focus-list file"


def test_charter_skeleton_only_includes_t4_charters(synthetic_pubschls):
    """The charter file is T4 (countywide) only — T2 district-internal charters
    belong in t2_padmit.json."""
    # All synthetic charters are SDCOE (T4) or SDUSD (T2/edge). The
    # only T4 entry that's NOT in the focus list is... none, given our
    # fixture. So the skeleton should be empty.
    out = build_charter_padmit_skeleton(
        synthetic_pubschls,
        focus_list_names={hs["school"] for hs in FOCUS_LIST_HS},
    )
    assert out["by_cds"] == {}


# ---------------------------------------------------------------------------
# T2 skeleton.

def test_t2_skeleton_includes_non_charter_p1p2p3_schools(synthetic_pubschls):
    out = build_t2_padmit_skeleton(synthetic_pubschls)
    by_cds = out["by_cds"]
    # San Diego High (SDUSD non-charter HS) → included.
    assert "37683380107219" in by_cds
    # Franklin Elementary (SDUSD ES) → included.
    assert "37683386039606" in by_cds


def test_t2_skeleton_excludes_charters(synthetic_pubschls):
    out = build_t2_padmit_skeleton(synthetic_pubschls)
    # Preuss is a charter → excluded from T2 file.
    assert "37683383731189" not in out["by_cds"]


def test_t2_skeleton_excludes_continuation(synthetic_pubschls):
    out = build_t2_padmit_skeleton(synthetic_pubschls)
    # Continuation school → excluded.
    assert "37999999999999" not in out["by_cds"]


def test_t2_skeleton_excludes_out_of_scope_districts(synthetic_pubschls):
    out = build_t2_padmit_skeleton(synthetic_pubschls)
    # Not in P1/P2/P3 list → excluded.
    assert "37888888888888" not in out["by_cds"]


# ---------------------------------------------------------------------------
# Idempotent merge.

def test_merge_preserves_filled_p_admit():
    """Re-running the generator must NOT clobber operator-filled values."""
    existing = {
        "by_cds": {
            "abc": {
                "school_name": "Test",
                "cds": "abc",
                "p_admit": 0.22,
                "source": "https://district.edu/lottery-2024.pdf",
                "source_published_date": "2024-10-15",
                "year": 2024,
                "confidence": "high",
                "note": "from district choice report",
            }
        }
    }
    fresh = {
        "by_cds": {
            "abc": _empty_entry(reason="re-emitted"),
            "def": _empty_entry(reason="new school"),
        }
    }
    fresh["by_cds"]["abc"]["school_name"] = "Test"
    merged = _merge_preserving_filled(existing, fresh, "by_cds")
    # Filled entry survived intact.
    assert merged["by_cds"]["abc"]["p_admit"] == 0.22
    assert merged["by_cds"]["abc"]["source"] == "https://district.edu/lottery-2024.pdf"
    # New school added.
    assert "def" in merged["by_cds"]
    assert merged["by_cds"]["def"]["p_admit"] is None


def test_merge_keeps_existing_entries_not_in_fresh():
    """If pubschls re-parse drops a school, the operator's prior entry stays."""
    existing = {
        "by_cds": {
            "abc": {"p_admit": 0.18, "source": "report.pdf",
                    "source_published_date": "2024-10-01", "school_name": "X"},
        }
    }
    fresh = {"by_cds": {}}  # nothing new
    merged = _merge_preserving_filled(existing, fresh, "by_cds")
    assert "abc" in merged["by_cds"]
    assert merged["by_cds"]["abc"]["p_admit"] == 0.18


def test_merge_replaces_unfilled_existing_with_fresh():
    """An existing empty-skeleton entry gets refreshed by the fresh skeleton."""
    existing = {
        "by_cds": {
            "abc": _empty_entry(reason="OLD note"),
        }
    }
    existing["by_cds"]["abc"]["school_name"] = "X"
    fresh = {
        "by_cds": {
            "abc": _empty_entry(reason="NEW note"),
        }
    }
    fresh["by_cds"]["abc"]["school_name"] = "X"
    merged = _merge_preserving_filled(existing, fresh, "by_cds")
    assert merged["by_cds"]["abc"]["note"] == "NEW note"


# ---------------------------------------------------------------------------
# Real-pubschls smoke test.

PUBSCHLS_FILE = Path(".school_data_cache/pubschls.txt")

@pytest.mark.skipif(
    not school_data_loadable(PUBSCHLS_FILE),
    reason="pubschls.txt not present",
)
def test_skeletons_emit_against_real_pubschls():
    """End-to-end: generator runs against real pubschls and emits the expected
    rough counts.

    Lower bounds (will grow as schools open) — the test catches a regression
    where the generator silently empties out.
    """
    from src.scoring.schools.pubschls_loader import load_pubschls
    pubschls = load_pubschls()
    top_hs = build_top_hs_padmit_skeleton(pubschls)
    charter = build_charter_padmit_skeleton(
        pubschls,
        focus_list_names={hs["school"] for hs in FOCUS_LIST_HS},
    )
    t2 = build_t2_padmit_skeleton(pubschls)
    # Focus list has 22 schools; each contributes 1-2 (school, tier) rows.
    # Expected total in roughly 30-50 range per the v4.1 spec.
    assert 25 <= len(top_hs["by_school"]) <= 60
    # ~25 non-focus T4 charters expected.
    assert 10 <= len(charter["by_cds"]) <= 40
    # T2 skeleton spans every non-charter school in P1/P2/P3 districts —
    # at least 200, probably <500.
    assert 200 <= len(t2["by_cds"]) <= 600
