"""Φ16 / workstream E — magnet p_admit override regression tests.

Magnets currently flow through the same T2_district path as boundary
schools, which is correct architecturally — but without an override
they inherit the district default p_admit (e.g. 0.40 for SDUSD),
which over-credits the access set for high-demand magnets like
Mission Bay HS or Language Academy. Φ16 wires the per-magnet
overrides from `.school_data_cache/magnet_padmit.json`.

Cross-references J.3 (Φ8): audition-required magnets still get
`p_admit × audition_skill_discount` from the eligibility module;
this file tests the underlying p_admit before that discount.
"""

from __future__ import annotations
import json
from pathlib import Path

import pytest

from src.scoring.schools.access_set import enumerate_access_set
from src.scoring.schools.magnet_loader import (
    MagnetDB,
    MagnetEntry,
    load_magnet_db,
)
from tests._school_data_helpers import school_data_loadable

PUBSCHLS = Path(".school_data_cache/pubschls.txt")
MAGNET_DATA = Path(".school_data_cache/magnet_padmit.json")
_have_data = school_data_loadable(PUBSCHLS) and MAGNET_DATA.exists()


def test_load_magnet_db_real_file():
    """The shipped curation file loads without error and contains SDUSD entries."""
    db = load_magnet_db()
    assert len(db.by_cds) > 0
    # Mission Bay HS is a known SDUSD International Baccalaureate magnet.
    mb = db.by_cds.get("37683383734431")
    assert mb is not None, "Mission Bay HS missing from magnet curation"
    assert 0.10 <= mb.p_admit <= 0.30


def test_load_magnet_db_missing_returns_empty(tmp_path):
    """Missing file produces an empty DB, not a crash."""
    db = load_magnet_db(tmp_path / "nope.json")
    assert db.by_cds == {}


def test_lookup_returns_none_for_unknown_cds():
    db = MagnetDB(by_cds={
        "00000000000001": MagnetEntry(school_name="X", cds="00000000000001", p_admit=0.30),
    })
    assert db.lookup(None) is None
    assert db.lookup("99999999999999") is None
    assert db.lookup("00000000000001") is not None


# ---------------------------------------------------------------------------
# Defense-in-depth: MagnetEntry.p_admit clamp.
#
# The hand-curated magnet_padmit.json is at a system boundary —
# operator typos (e.g., `1.5` where `0.15` was meant) shouldn't
# silently inflate the envelope score downstream.


def test_magnet_entry_clamps_p_admit_above_one():
    e = MagnetEntry(school_name="Typo", cds="00", p_admit=1.5)
    assert e.p_admit == 1.0


def test_magnet_entry_clamps_p_admit_below_zero():
    e = MagnetEntry(school_name="Typo", cds="00", p_admit=-0.3)
    assert e.p_admit == 0.0


def test_magnet_entry_passes_through_in_range():
    e = MagnetEntry(school_name="OK", cds="00", p_admit=0.20)
    assert e.p_admit == 0.20


def test_magnet_entry_p_admit_nan_clamps_to_zero():
    import math
    e = MagnetEntry(school_name="NaN", cds="00", p_admit=math.nan)
    assert e.p_admit == 0.0


def test_magnet_entry_p_admit_non_numeric_clamps_to_zero():
    e = MagnetEntry(school_name="Bad", cds="00", p_admit="bogus")  # type: ignore[arg-type]
    assert e.p_admit == 0.0


@pytest.mark.skipif(not _have_data, reason="pubschls + magnet data not on disk")
def test_sdusd_address_sees_magnet_override():
    """A SDUSD-zoned address enumerates Mission Bay HS at the magnet override,
    not the SDUSD district default of 0.40.
    """
    # UC/UTC area — well inside SDUSD.
    opts = enumerate_access_set(
        lat=32.8654, lon=-117.2231,
        assigned_district="San Diego Unified",
        level="high",
    )
    mb_opts = [o for o in opts if "Mission Bay" in o.school_name]
    if not mb_opts:
        # Mission Bay may not appear in the access set if it's beyond
        # the 8mi commute filter from UC; test from a closer point.
        pytest.skip("Mission Bay HS not within commute of UC test point")
    o = mb_opts[0]
    assert "magnet" in o.notes.lower(), f"Magnet flag should be surfaced: {o.notes}"
    # Override is in the conservative range 0.10–0.30 — strictly below
    # the SDUSD district default of 0.40.
    assert o.p_admit < 0.40, (
        f"Mission Bay HS p_admit should be magnet-override (~0.20) not "
        f"district default (0.40); got {o.p_admit}"
    )


@pytest.mark.skipif(not _have_data, reason="pubschls + magnet data not on disk")
def test_non_magnet_school_uses_district_default():
    """A non-magnet SDUSD school keeps the district default 0.40 p_admit."""
    opts = enumerate_access_set(
        lat=32.8654, lon=-117.2231,
        assigned_district="San Diego Unified",
        level="high",
    )
    # La Jolla HS is a regular boundary school in SDUSD — non-magnet.
    lj = [o for o in opts if "La Jolla" in o.school_name]
    if not lj:
        pytest.skip("La Jolla HS not in access set from this point")
    assert lj[0].p_admit == 0.40
    # And the notes should NOT mention magnet.
    assert "magnet" not in lj[0].notes.lower()


@pytest.mark.skipif(not _have_data, reason="pubschls + magnet data not on disk")
def test_magnet_with_no_override_falls_back_to_district_default(tmp_path):
    """When the magnet override file is empty, magnets keep the district
    default but the access set surfaces a 'magnet (no override)' note
    so the user can tell.
    """
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"by_cds": {}}))
    db = load_magnet_db(empty)

    opts = enumerate_access_set(
        lat=32.8654, lon=-117.2231,
        assigned_district="San Diego Unified",
        level="high",
        magnet_db=db,
    )
    mb = [o for o in opts if "Mission Bay" in o.school_name]
    if not mb:
        pytest.skip("Mission Bay HS not in access set from this point")
    assert mb[0].p_admit == 0.40, "Without override, magnet inherits district default"
    assert "no override" in mb[0].notes.lower()


def test_magnet_override_does_not_break_when_magnet_db_kwarg_supplied():
    """The magnet_db kwarg threads cleanly into enumerate_access_set."""
    out = enumerate_access_set(
        lat=32.9, lon=-117.2,
        assigned_district="San Diego Unified",
        level="high",
        pubschls={},  # empty — no schools, just confirm kwarg is accepted
        magnet_db=MagnetDB(by_cds={}),
    )
    assert out == []
