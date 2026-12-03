"""Tests for Φ3 (workstream C.0/C.1) charter classifier + pubschls extension.

Verifies:
- pubschls loader exposes the C.0 fields (doc, funding_type, eilcode, eilname)
- classify_charter routes DOC ∈ {00,02,03} → T4 and DOC ∈ {52,54,56} → T2
- Non-charters / non-comprehensive / unknown DOC → None
- build_charter_inventory keeps every CDS-coded campus separately
  (multi-campus charters don't collapse)
- access_set: countywide DOC-00 charters surface as T4 from any address;
  district-authorized (DOC 54) charters surface as T2 only for addresses
  whose assigned district matches the authorizer.
"""

from __future__ import annotations
from pathlib import Path

import pytest

from src.scoring.schools.charter_classifier import (
    build_charter_inventory,
    classify_charter,
    log_edge_cases,
)
from tests._school_data_helpers import school_data_loadable

PUBSCHLS = Path(".school_data_cache/pubschls.txt")
pytestmark = pytest.mark.skipif(
    not school_data_loadable(PUBSCHLS),
    reason="pubschls data not on disk",
)


# ---------------------------------------------------------------------------
# Pure classifier — no I/O dependencies
# ---------------------------------------------------------------------------


def _school(**overrides):
    """A minimal pubschls-shaped dict with sane defaults."""
    base = {
        "cds": "0000000000000",
        "school_name": "Test Charter",
        "district_name": "Test District",
        "charter": True,
        "doc": "00",
        "doc_type": "County Office of Education (COE)",
        "soc_type": "K-12 School",
        "level": "high",
    }
    base.update(overrides)
    return base


def test_classify_non_charter_returns_none():
    assert classify_charter(_school(charter=False)) is None


def test_classify_doc_00_returns_T4():
    assert classify_charter(_school(doc="00")) == "T4"


def test_classify_doc_02_returns_T4():
    assert classify_charter(_school(doc="02")) == "T4"


def test_classify_doc_03_returns_T4():
    assert classify_charter(_school(doc="03")) == "T4"


def test_classify_doc_52_returns_T2():
    assert classify_charter(_school(doc="52")) == "T2"


def test_classify_doc_54_returns_T2():
    assert classify_charter(_school(doc="54")) == "T2"


def test_classify_doc_56_returns_T2():
    assert classify_charter(_school(doc="56")) == "T2"


def test_classify_unknown_doc_returns_none():
    """An unrecognized DOC code drops the school from the inventory."""
    assert classify_charter(_school(doc="99")) is None
    assert classify_charter(_school(doc="")) is None


def test_classify_non_comprehensive_returns_none():
    """Continuation / alternative / special-ed / independent-study /
    community-day charters are not access-set candidates."""
    for soc in (
        "Continuation High School",
        "Alternative School of Choice",
        "Special Education School",
        "Independent Study School",
        "Community Day School",
    ):
        assert classify_charter(_school(soc_type=soc)) is None, soc


# ---------------------------------------------------------------------------
# Real-data integration — runs against the loaded pubschls
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def pubschls():
    from src.scoring.schools.pubschls_loader import load_pubschls
    return load_pubschls()


def test_pubschls_loader_exposes_c0_fields(pubschls):
    """C.0: every parsed school carries doc, funding_type, eilcode, eilname."""
    sample = next(iter(pubschls.values()))
    for field in ("doc", "doc_type", "funding_type", "eilcode", "eilname"):
        assert field in sample, f"pubschls entry missing {field!r}"


def test_canonical_T4_charters_classified_as_T4(pubschls):
    """Known SDCOE-authorized countywide charters classify as T4."""
    # HTH Chula Vista, HTH North County, HTH Mesa, Iftin etc. are DOC 00
    # (SDCOE-authorized). Pick a couple and assert.
    t4_names = []
    for s in pubschls.values():
        if classify_charter(s) == "T4":
            t4_names.append(s["school_name"])
    assert any("High Tech High North County" in n for n in t4_names), \
        f"HTH NC missing from T4; got: {t4_names[:10]}..."
    assert any("High Tech High Chula Vista" in n for n in t4_names), \
        f"HTH CV missing from T4"


def test_district_authorized_charters_classified_as_T2(pubschls):
    """DOC ∈ {52,54,56} charters that are NOT in the T4-override list
    classify as T2 in-district. We pick KIPP Adelante (SDUSD-authorized
    middle, doc=54) since the well-known countywide-lottery charters
    (HTH org, Preuss, Classical Academy) live in `_T4_OVERRIDE_CDS`."""
    t2_names = [s["school_name"] for s in pubschls.values()
                if classify_charter(s) == "T2"]
    assert "KIPP Adelante Preparatory Academy" in t2_names, \
        f"KIPP Adelante (DOC 54) missing from T2; sample={t2_names[:5]}"


def test_t4_override_forces_countywide_charters_to_T4(pubschls):
    """The per-CDS override list rescues focus-list countywide
    charters whose DOC code (52/54/56) would otherwise place them in
    T2. Without the override, families inside the authorizing district
    saw them as T2 (correct only by luck — they ARE accessible) while
    families outside the authorizing district saw them not at all
    (incorrect — they're countywide). The fix makes the access set
    address-independent for these schools."""
    # Original HTH (Liberty Station, doc=54, CDS 37683383731247)
    hth = pubschls["37683383731247"]
    assert classify_charter(hth) == "T4", \
        f"HTH Liberty Station should be T4 via override; doc={hth['doc']}"
    # Preuss School UCSD (doc=54, SDUSD-authorized but countywide lottery)
    preuss = pubschls["37683383731189"]
    assert classify_charter(preuss) == "T4", \
        f"Preuss UCSD should be T4 via override; doc={preuss['doc']}"
    # Classical Academy High (doc=56, Springfield-authorized, countywide)
    cah = pubschls["37681060111195"]
    assert classify_charter(cah) == "T4", \
        f"Classical Academy High should be T4 via override; doc={cah['doc']}"
    # Classical Academy K-8 (doc=52, Springfield-authorized, countywide)
    ca = pubschls["37680986116776"]
    assert classify_charter(ca) == "T4", \
        f"Classical Academy K-8 should be T4 via override; doc={ca['doc']}"


def test_t4_override_cds_all_resolve_to_pubschls(pubschls):
    """Every CDS in `_T4_OVERRIDE_CDS` must correspond to an active
    pubschls record. An override pointing at a CDS not in current
    pubschls is dead code — the school either closed or its CDS
    changed, both of which leave the override silently ineffective
    while preserving the false-sense-of-safety in the override list.

    This caught nothing on first add — provided as forward
    coverage so any future override addition is paired with an
    active pubschls cross-check, and so a future pubschls refresh
    that drops one of these CDSes surfaces the dead-override
    immediately rather than at the next focus-list audit."""
    from src.scoring.schools.charter_classifier import _T4_OVERRIDE_CDS

    missing = sorted(cds for cds in _T4_OVERRIDE_CDS if cds not in pubschls)
    assert not missing, (
        f"_T4_OVERRIDE_CDS contains {len(missing)} CDS(es) absent from "
        f"current pubschls — these overrides are dead code:\n"
        + "\n".join(f"  {cds}" for cds in missing)
    )

    # Sanity: every override entry is a charter in pubschls. A non-
    # charter in the override is a bug — the override path runs only
    # for `school.charter == True` callers, so listing a non-charter
    # CDS would be a no-op.
    non_charters = sorted(
        cds for cds in _T4_OVERRIDE_CDS
        if not pubschls[cds].get("charter")
    )
    assert not non_charters, (
        f"_T4_OVERRIDE_CDS contains {len(non_charters)} non-charter "
        f"CDS(es) — these are no-ops since classify_charter skips "
        f"`charter=False` schools:\n"
        + "\n".join(f"  {cds} ({pubschls[cds]['school_name']})"
                    for cds in non_charters)
    )


def test_t4_override_doesnt_leak_to_non_override_charters(pubschls):
    """The override is per-CDS — sibling charters in the same
    authorizing district stay T2 unless explicitly listed. This
    guards against a future refactor accidentally treating
    `_T4_OVERRIDE_CDS` as a district-wide flag."""
    # KIPP Adelante (also SDUSD-authorized, doc=54) is NOT in the
    # override → still T2.
    kipp = pubschls["37683380101345"]
    assert classify_charter(kipp) == "T2", \
        "KIPP Adelante (doc=54, not in override) should stay T2"


def test_inventory_keeps_multi_campus_charters_separate(pubschls):
    """Multi-campus charters (HTH organization) appear N times — one per CDS,
    not collapsed to a single org-level entry."""
    inv = build_charter_inventory(pubschls)
    hth_cdsids = [cds for cds, entry in inv.items()
                  if "High Tech High" in (entry["school_name"] or "")]
    assert len(hth_cdsids) >= 3, \
        f"expected ≥3 HTH campuses; got {len(hth_cdsids)}: {hth_cdsids}"


def test_inventory_excludes_non_comprehensive(pubschls):
    """The inventory drops continuation / alt / sped charters even if
    they have a valid DOC."""
    inv = build_charter_inventory(pubschls)
    for entry in inv.values():
        # The inventory entry doesn't carry soc_type, but we can
        # cross-check against the original pubschls row.
        s = pubschls[entry["cds"]]
        soc = (s.get("soc_type") or "").lower()
        assert "continuation" not in soc
        assert "alternative" not in soc
        assert "special education" not in soc
        assert "independent study" not in soc


def test_log_edge_cases_no_op_without_resolver(tmp_path):
    """No resolver → no edge cases written."""
    inv = {"X": {"cds": "X", "school_name": "Y", "district_name": "D",
                 "doc": "54", "doc_type": "Unified", "level": "high",
                 "lat": 32.7, "lon": -117.1, "charter_tier": "T2"}}
    written = log_edge_cases(inv, log_dir=tmp_path)
    assert written == []
    # No file written.
    assert not list(tmp_path.iterdir())


def test_log_edge_cases_flags_authorizer_vs_operating_mismatch(tmp_path):
    """When the operating district differs from the authorizing district,
    the entry is logged."""
    inv = {
        "A": {"cds": "A", "school_name": "Mismatch Charter",
              "district_name": "Authorizer Unified",
              "doc": "54", "doc_type": "Unified", "level": "high",
              "lat": 32.7, "lon": -117.1, "charter_tier": "T2"},
        "B": {"cds": "B", "school_name": "Match Charter",
              "district_name": "Authorizer Unified",
              "doc": "54", "doc_type": "Unified", "level": "high",
              "lat": 32.71, "lon": -117.11, "charter_tier": "T2"},
    }
    def resolver(lat, lon):
        # A's lat/lon → "Operating Unified" (mismatch). B's lat/lon → "Authorizer Unified".
        if lat == 32.7:
            return "Operating Unified"
        return "Authorizer Unified"

    written = log_edge_cases(inv, operating_district_resolver=resolver, log_dir=tmp_path)
    assert len(written) == 1
    assert written[0]["cds"] == "A"
    assert written[0]["authorizing_district"] == "Authorizer Unified"
    assert written[0]["operating_district"] == "Operating Unified"
    # File written.
    files = list(tmp_path.glob("*_charter_edge_cases.json"))
    assert len(files) == 1
