"""Tests for the v4.1 canonical top-HS focus list lookup.

The normalizer strips level suffixes uniformly (so "La Jolla High" and
"La Jolla Elementary" both normalize to "la jolla"). The focus-list
lookup must reject inputs that carry an explicit non-HS level marker
even though their normalized stem matches a focus-list entry — see
docstring on `is_focus_list_hs` for the failure mode this guards.
"""
from __future__ import annotations

import pytest

from src.scoring.schools.focus_list import (
    FOCUS_LIST,
    get_focus_list_entry,
    is_focus_list_hs,
)


class TestIsFocusListHs:
    @pytest.mark.parametrize("name", [
        "La Jolla High",
        "Canyon Crest Academy",
        "Del Norte High",
        "Torrey Pines High",
        "Mt. Carmel High",
        "Carlsbad High",
        "Coronado High",
        "Preuss School UCSD",
        "High Tech High",
        "Classical Academy",
        "Del Lago Academy - Campus of Applied Science",
    ])
    def test_known_focus_hs_resolves_true(self, name):
        assert is_focus_list_hs(name) is True

    @pytest.mark.parametrize("name", [
        "La Jolla High School",  # with full suffix
        "Torrey Pines High School",
    ])
    def test_full_suffix_form_resolves_true(self, name):
        assert is_focus_list_hs(name) is True

    @pytest.mark.parametrize("name", [
        # These would false-positive without the _NON_HS_LEVEL_MARKERS
        # guard: their normalized stem collides with a focus-list HS.
        "La Jolla Elementary",
        "La Jolla Elementary School",
        "Torrey Pines Elementary",
        "Coronado Middle",
        "Coronado Middle School",
        "EastLake Elementary",
        "Eastlake Middle",
        "Carlsbad Middle",
    ])
    def test_non_hs_level_markers_resolve_false(self, name):
        assert is_focus_list_hs(name) is False, (
            f"{name!r} should not match the top-HS focus list — "
            "explicit non-HS level marker"
        )

    @pytest.mark.parametrize("name", [
        None,
        "",
        "   ",
        "Some Other School",
        "Not A Real HS",
    ])
    def test_empty_or_unknown_returns_false(self, name):
        assert is_focus_list_hs(name) is False

    def test_all_focus_entries_self_resolve(self):
        """Every FOCUS_LIST entry's own school_name must resolve True."""
        for entry in FOCUS_LIST:
            assert is_focus_list_hs(entry.school_name) is True, (
                f"focus-list entry {entry.school_name!r} doesn't self-resolve"
            )


class TestGetFocusListEntry:
    def test_returns_correct_entry_for_hs(self):
        entry = get_focus_list_entry("La Jolla High")
        assert entry is not None
        assert entry.school_name == "La Jolla High"
        assert entry.district_name == "San Diego Unified"

    def test_returns_none_for_elementary_collision(self):
        # Bug guard: La Jolla Elementary should NOT return the La Jolla High entry.
        assert get_focus_list_entry("La Jolla Elementary") is None
        assert get_focus_list_entry("Torrey Pines Elementary") is None

    def test_returns_none_for_unknown(self):
        assert get_focus_list_entry("Some Random School") is None
        assert get_focus_list_entry(None) is None
        assert get_focus_list_entry("") is None

    def test_handles_full_suffix(self):
        entry = get_focus_list_entry("La Jolla High School")
        assert entry is not None
        assert entry.school_name == "La Jolla High"


class TestFocusListPubschlsAlignment:
    """Every FOCUS_LIST entry must resolve to pubschls.txt by (name, district).

    This is the forward-coverage gate for focus-list drift: pubschls is
    the source-of-truth roster, and the focus-list integers + districts
    are operator-curated against it. If pubschls renames a school or
    district (e.g. "Canyon Hills High" being the current name of what
    SABS still calls "Serra High"), the focus_list.py entry can silently
    point at a non-existent (school_name, district) pair while the test
    suite remains green — until a per-listing audit happens to surface
    it. Adding this test means a focus-list ↔ pubschls divergence
    surfaces at the next test run instead.

    Same forward-coverage pattern (every curated reference resolves
    to pubschls) as:
    - test_t4_override_cds_all_resolve_to_pubschls (charter_classifier)
    - test_comprehensive_soc_override_cds_all_resolve_to_pubschls
    - TestMagnetPubschlsAlignment::test_every_cds_exists_in_pubschls
    - TestEligibilityByCdsAlignment::test_every_cds_exists_in_pubschls
    - test_district_t2_padmit_keys_resolve_to_pubschls (access_set)
    - test_countywide_charter_padmit_keys_resolve_to_pubschls (access_set)

    The inverse-direction audits (catching missing curation when
    pubschls grows) are
    test_every_pubschls_magnet_has_curated_padmit (curation) and
    test_every_audition_required_school_has_curated_rate (curation).
    """

    def test_every_focus_entry_resolves_to_pubschls(self):
        from pathlib import Path
        if not Path(".school_data_cache/pubschls.txt").exists():
            pytest.skip("pubschls.txt not present on disk")
        from src.scoring.schools.pubschls_loader import load_pubschls
        pubschls = load_pubschls()
        name_district_set = {
            (r["school_name"], r["district_name"])
            for r in pubschls.values()
            if r.get("school_name") and r.get("district_name")
        }
        unmatched = [
            entry for entry in FOCUS_LIST
            if (entry.school_name, entry.district_name) not in name_district_set
        ]
        assert not unmatched, (
            f"{len(unmatched)} FOCUS_LIST entries don't resolve to "
            f"pubschls by (name, district). This usually means a "
            f"pubschls refresh renamed a school or its district — the "
            f"focus_list.py entry needs to be updated:\n"
            + "\n".join(
                f"  {e.school_name!r} (focus list says district={e.district_name!r})"
                for e in unmatched
            )
        )


class TestFocusListCompositeFreshness:
    """The integer `composite` on each FocusListSchool is a documentation
    reference (band-membership and rough quality snapshot). It MUST stay
    within ~5 points of `quality.score_school(...).composite` so the
    reference doesn't drift from reality after CAASPP/ACGR/CGR refresh
    or upstream parser fixes. Drift outside 5 points is the signal that
    the focus_list integers need an annual refresh."""

    @pytest.fixture(scope="class")
    def computed_composites(self):
        from pathlib import Path
        from tests._school_data_helpers import school_data_loadable
        caaspp_zip = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
        acgr_txt = Path(".school_data_cache/acgr24.txt")
        cgr_txt = Path(".school_data_cache/cgr12mo23.txt")
        pubschls_txt = Path(".school_data_cache/pubschls.txt")
        if not school_data_loadable(caaspp_zip, acgr_txt, cgr_txt, pubschls_txt):
            pytest.skip("CAASPP/ACGR/CGR/pubschls data not all present")
        from src.scoring.caaspp_loader import load_caaspp
        from src.scoring.acgr_loader import load_acgr
        from src.scoring.schools.cgr_loader import load_cgr
        from src.scoring.schools.caaspp_trend import load_caaspp_multi_year
        from src.scoring.schools.pubschls_loader import load_pubschls
        from src.scoring.schools.quality import score_school
        caaspp, acgr, cgr = load_caaspp(), load_acgr(), load_cgr()
        pubschls = load_pubschls()
        # Multi-year CAASPP for the trend signal — production
        # score_house always passes this, so the drift check has to
        # too. Without it, trend stays None and the composite loses
        # the 10% trend contribution — for declining schools (trend
        # < 50), the no-trend composite is ~5 points higher than
        # production, blowing the 5-point drift tolerance falsely.
        # Optional: if multi-year data is missing on disk, skip the
        # trend path (matches production's graceful fallback).
        try:
            trend = load_caaspp_multi_year()
        except FileNotFoundError:
            trend = None
        # Build name -> CDS map for HS focus-list schools so the drift
        # check uses the SAME school_code path that production scoring
        # uses (via house._resolve_assigned_cds). Without this, the
        # drift test would skip the code-only sweep — masking cases
        # where the name-only lookup hits a rename-drift or same-name
        # sibling that production would never see.
        name_to_cds = {
            rec["school_name"]: cds
            for cds, rec in pubschls.items()
            if rec.get("level") == "high" and rec.get("school_name")
        }
        out = {}
        for entry in FOCUS_LIST:
            cds = name_to_cds.get(entry.school_name)
            code = cds[-7:] if cds else None
            q = score_school(entry.school_name, "high",
                             caaspp=caaspp, acgr=acgr, cgr=cgr,
                             caaspp_trend=trend,
                             school_code=code)
            if q.composite is not None:
                out[entry.school_name] = q.composite
        return out

    def test_focus_list_integers_close_to_computed(self, computed_composites):
        """Each focus-list `composite` integer should be within 5 points
        of the dynamically-computed composite. Larger drift means the
        focus-list reference has gone stale and should be refreshed
        from the per-listing scoring path."""
        TOLERANCE = 5
        drifts = []
        for entry in FOCUS_LIST:
            computed = computed_composites.get(entry.school_name)
            if computed is None:
                continue
            diff = abs(entry.composite - computed)
            if diff > TOLERANCE:
                drifts.append(
                    f"  {entry.school_name!r}: focus_list says {entry.composite}, "
                    f"score_school says {computed:.2f} (drift {diff:.2f} > {TOLERANCE})"
                )
        assert not drifts, (
            "Focus-list composite integers drifted too far from the dynamic "
            "scoring computation — refresh per the docstring on FOCUS_LIST in "
            "src/scoring/schools/focus_list.py:\n" + "\n".join(drifts)
        )
