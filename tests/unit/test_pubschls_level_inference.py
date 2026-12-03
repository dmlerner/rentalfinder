"""Tests for the pubschls_loader categorization helpers.

Two pure functions categorize CDE pubschls rows for downstream
consumers (access_set enumeration, charter classifier, district
inference). Bugs in either would silently miscategorize schools across
every consumer, so both get full-matrix pinning here:

  `_level_from_grades(gs_served)` — maps the CDE GSserved string
    (e.g. 'K-6', '7-8', '9-12') to an elementary/middle/high bucket:
    - K-* / TK-* / P-* / PK-* → always elementary (K identity dominates)
    - 6-8 / 7-8 / 6-7 / 7 → middle
    - 9-12 / 9-11 / 10-12 / 9-10 → high
    - Generic numeric ranges follow the low/high heuristic
    - Empty / N/A / Adult / unrecognized → None

  `is_comprehensive(school)` — filters out non-comprehensive
    soc_types (continuation / alternative / special-ed /
    independent-study / community-day schools). Used by access_set,
    district_inference, charter_classifier, and the calibration
    template generator.
"""

from __future__ import annotations

import pytest

from src.scoring.schools.pubschls_loader import (
    NON_COMPREHENSIVE_SOC_SUBSTRINGS,
    _level_from_grades,
    is_comprehensive,
)


# ---------------------------------------------------------------------------
# is_comprehensive — shared school-type filter used by access_set,
# district_inference, and charter_classifier. Pre-2026-05-18 this list
# was duplicated across modules with inconsistent membership (3 vs 5
# substrings), letting independent-study and community-day schools
# leak through access_set + district_inference. Pinning the canonical
# set here.


def test_non_comprehensive_substrings_canonical_set():
    """Exact membership — drift here would silently change the access set.

    Expanded 2026-05-18 from 5 → 11 entries. The original list missed
    six institutional / alternative SOC types that should not appear
    in a typical family's access set: county community, juvenile court,
    adult education, preschool, opportunity, ROC/ROP. SD-county
    affected: San Pasqual Academy + San Diego County Court (juvenile
    court), 2 county-community, 15 adult ed, 9 preschool, 1
    opportunity, 1 ROC/ROP. Pinning the canonical set here.
    """
    assert set(NON_COMPREHENSIVE_SOC_SUBSTRINGS) == {
        "continuation",
        "alternative",
        "special education",
        "independent study",
        "community day",
        "county community",
        "juvenile court",
        "adult education",
        "preschool",
        "opportunity",
        "roc/rop",
    }


@pytest.mark.parametrize("soc_type", [
    "High Schools (Public)",
    "Elementary Schools (Public)",
    "Intermediate/Middle Schools (Public)",
    "K-12 Schools (Public)",
])
def test_is_comprehensive_true_for_regular_schools(soc_type):
    assert is_comprehensive({"soc_type": soc_type}) is True


@pytest.mark.parametrize("soc_type,reason", [
    ("Continuation High Schools", "continuation"),
    ("Alternative Schools of Choice", "alternative"),
    ("Special Education Schools (Public)", "special education"),
    ("County Community Day Schools", "community day"),
    ("District Community Day Schools", "community day"),
    ("County Community", "county community"),
    ("Special Ed Independent Study", "independent study"),
    ("Juvenile Court Schools", "juvenile court"),
    ("Adult Education Centers", "adult education"),
    ("Preschool", "preschool"),
    ("State Preschool", "preschool"),
    ("Opportunity Schools", "opportunity"),
    ("ROC/ROP", "roc/rop"),
])
def test_is_comprehensive_false_for_non_comprehensive_categories(soc_type, reason):
    """Every NON_COMPREHENSIVE_SOC_SUBSTRINGS category flags False."""
    assert is_comprehensive({"soc_type": soc_type}) is False, (
        f"{soc_type!r} should be filtered out as non-comprehensive ({reason})"
    )


def test_is_comprehensive_handles_missing_soc_type():
    """A record without soc_type defaults to comprehensive (no filter applies)."""
    assert is_comprehensive({}) is True
    assert is_comprehensive({"soc_type": None}) is True
    assert is_comprehensive({"soc_type": ""}) is True


def test_is_comprehensive_case_insensitive():
    """Substring match is lowercased — pubschls emits Title-Case strings."""
    assert is_comprehensive({"soc_type": "CONTINUATION HIGH SCHOOL"}) is False
    assert is_comprehensive({"soc_type": "Alternative Programs"}) is False


def test_per_cds_override_forces_comprehensive_for_mission_vista():
    """Mission Vista High (CDS 37684520118430) is in the focus-list of
    top SD-county HS but CDE classifies its SOC as 'Alternative
    Schools of Choice' because of its thematic-magnet format. The
    per-CDS override forces is_comprehensive=True so Mission Vista
    appears in Vista USD's HS access_set (it'd otherwise be silently
    filtered out by the 'alternative' substring match)."""
    mv = {
        "cds": "37684520118430",
        "school_name": "Mission Vista High",
        "soc_type": "Alternative Schools of Choice",
    }
    assert is_comprehensive(mv) is True


def test_comprehensive_soc_override_cds_all_resolve_to_pubschls():
    """Every CDS in `COMPREHENSIVE_SOC_OVERRIDE_CDS` must correspond to
    an active pubschls record. An override pointing at a CDS not in
    current pubschls is dead code — the school either closed or its
    CDS changed, both of which leave the override silently ineffective.

    The same forward-coverage pattern as
    test_t4_override_cds_all_resolve_to_pubschls (charter_classifier).
    Today the override holds a single entry (Mission Vista High); the
    test still pins it so any future addition is paired with an active
    pubschls cross-check, and a future pubschls refresh that drops the
    CDS surfaces the dead-override immediately."""
    import pytest
    from pathlib import Path
    from src.scoring.schools.pubschls_loader import (
        COMPREHENSIVE_SOC_OVERRIDE_CDS,
        load_pubschls,
    )

    if not Path(".school_data_cache/pubschls.txt").exists():
        pytest.skip("pubschls.txt not present on disk")

    pubschls = load_pubschls()
    missing = sorted(
        cds for cds in COMPREHENSIVE_SOC_OVERRIDE_CDS if cds not in pubschls
    )
    assert not missing, (
        f"COMPREHENSIVE_SOC_OVERRIDE_CDS contains {len(missing)} CDS(es) "
        f"absent from current pubschls — these overrides are dead code:\n"
        + "\n".join(f"  {cds}" for cds in missing)
    )


def test_per_cds_override_doesnt_apply_to_other_alternative_schools():
    """The CDS-override list is intentionally narrow. Schools genuinely
    in the 'alternative' (credit-recovery / virtual-academy / IS)
    bucket whose CDS isn't in the override list still flag False."""
    foothills_high = {
        "cds": "37737913730793",  # Foothills High, San Marcos USD
        "school_name": "Foothills High",
        "soc_type": "Alternative Schools of Choice",
    }
    assert is_comprehensive(foothills_high) is False


# ---------------------------------------------------------------------------
# K-* family — all map to elementary regardless of upper bound.

@pytest.mark.parametrize("gs", ["K-5", "K-6", "K-8", "K-12", "TK-5", "TK-6", "P-5", "PK-5"])
def test_k_prefix_always_elementary(gs):
    assert _level_from_grades(gs) == "elementary"


def test_k_prefix_with_unparseable_upper_returns_elementary():
    """The docstring guarantee: a K-* prefix → elementary even if hi parse fails."""
    assert _level_from_grades("K-Adult") == "elementary"
    assert _level_from_grades("K-") == "elementary"


@pytest.mark.parametrize("gs", ["K", "TK", "PK", "P"])
def test_bare_kindergarten_grade_is_elementary(gs):
    """Bare single-grade kindergarten / transitional / pre-K (no dash) —
    same semantics as the K-* prefix path. Pre-fix this returned None
    for at least one SD-county school ('Creekside Early Learning
    Center' gs_served='K')."""
    assert _level_from_grades(gs) == "elementary"


# ---------------------------------------------------------------------------
# Middle: 6-8 / 7-8 / 6-7 / 5-8 / single-grade 7.

@pytest.mark.parametrize("gs", ["6-8", "7-8", "6-7", "5-8", "7"])
def test_middle_school_patterns(gs):
    assert _level_from_grades(gs) == "middle"


def test_5_8_is_middle_for_kipp_adelante_and_la_mesa_arts():
    """Real SD-county schools that pre-fix were level=None and therefore
    silently absent from middle-level access_set enumeration:
      KIPP Adelante Preparatory Academy (gs=5-8, soc=Intermediate/Middle)
      College Preparatory Middle (gs=5-8, soc=Intermediate/Middle)
      La Mesa Arts Academy (gs=5-8, soc=Elementary)
    All three classify to 'middle' with the new logic."""
    assert _level_from_grades("5-8", "Intermediate/Middle Schools (Public)") == "middle"
    assert _level_from_grades("5-8", "Elementary Schools (Public)") == "middle"
    # No SOC hint: still middle (the 5-8 pattern is unambiguous now).
    assert _level_from_grades("5-8") == "middle"


def test_4_8_uses_soc_type_to_disambiguate():
    """4-8 spans elementary (4-6) and middle (7-8) almost equally and
    is genuinely ambiguous without SOC. With SOC hint:
      'Elementary' → elementary (e.g., Quantum Academy)
      'Intermediate/Middle' → middle
    Without SOC: default to middle (8th-grade exit emphasizes
    middle-school identity)."""
    assert _level_from_grades("4-8", "Elementary Schools (Public)") == "elementary"
    assert _level_from_grades("4-8", "Intermediate/Middle Schools (Public)") == "middle"
    assert _level_from_grades("4-8") == "middle"


def test_generic_middle_range():
    """A 6-grade range like '6-9' falls through the explicit set but the
    generic parse: hi=9, lo=6 — both >=6, hi>=9 → high (not middle).
    Documents the conservative high-bias for 6-9 ranges."""
    assert _level_from_grades("6-9") == "high"


# ---------------------------------------------------------------------------
# High: 9-12 / 9-11 / 10-12 / 9-10.

@pytest.mark.parametrize("gs", ["9-12", "9-11", "10-12", "9-10"])
def test_high_school_patterns(gs):
    assert _level_from_grades(gs) == "high"


def test_generic_high_range():
    """11-12 isn't in the explicit set but generic parse: lo>=9 → high."""
    assert _level_from_grades("11-12") == "high"


def test_generic_6_12_high():
    """6-12 (combined MS+HS) → high (per the comment 'small middle wing
    is dominated' in the original code)."""
    assert _level_from_grades("6-12") == "high"


# ---------------------------------------------------------------------------
# Generic numeric-range parse.

def test_generic_1_5_elementary():
    """1-5 (grade-only elementary) → elementary via hi <= 6."""
    assert _level_from_grades("1-5") == "elementary"


# ---------------------------------------------------------------------------
# None / empty / sentinel / unrecognized.

def test_none_input():
    assert _level_from_grades(None) is None


def test_empty_string():
    assert _level_from_grades("") is None
    assert _level_from_grades("   ") is None


def test_n_a_sentinel():
    assert _level_from_grades("N/A") is None


def test_adult_sentinel():
    """'Adult' schools (adult education) — not K-12, not classified."""
    assert _level_from_grades("Adult") is None


def test_unrecognized_string_returns_none():
    """Random string doesn't match any pattern."""
    assert _level_from_grades("Vocational") is None


def test_case_insensitive_normalization():
    """Lowercased input still works — function uppercases internally."""
    assert _level_from_grades("k-6") == "elementary"
    assert _level_from_grades("9-12") == "high"
    assert _level_from_grades("n/a") is None


# ---------------------------------------------------------------------------
# EILName-first level inference (loader-level integration test)
# ---------------------------------------------------------------------------


class TestEilnameDisambiguation:
    """Verify `_level_from_eilname_then_grades` prefers CDE's explicit
    EILName field over the grade-range parse. This catches the edge
    cases where gs_served alone gives the wrong answer — Granger Junior
    High (7-9 maps to 'high' by grade range but is plainly a middle
    school), Quantum Academy (4-8 SOC tiebreak put it as elementary
    when CDE says middle), and similar.
    """

    def _f(self, eilname, gs, soc=None):
        from src.scoring.schools.pubschls_loader import (
            _level_from_eilname_then_grades,
        )
        return _level_from_eilname_then_grades(eilname, gs, soc)

    def test_eilname_high_school_returns_high(self):
        assert self._f("High School", "9-12") == "high"

    def test_eilname_elementary_returns_elementary(self):
        assert self._f("Elementary", "K-6") == "elementary"

    def test_eilname_middle_returns_middle(self):
        assert self._f("Intermediate/Middle/Junior High", "6-8") == "middle"

    def test_granger_junior_high_resolves_middle_not_high(self):
        """gs_served=7-9 alone returns 'high' (hi==9 triggers HS); EILName
        rescues the classification to middle. The bug counter-example."""
        assert self._f("Intermediate/Middle/Junior High", "7-9") == "middle"

    def test_quantum_academy_resolves_middle_via_eilname(self):
        """4-8 SOC-elementary tiebreak previously returned elementary;
        EILName='Intermediate/Middle/Junior High' overrides to middle."""
        assert self._f(
            "Intermediate/Middle/Junior High",
            "4-8",
            "Elementary Schools (Public)",
        ) == "middle"

    def test_santa_margarita_academy_single_grade_resolves_middle(self):
        """gs_served='8' wasn't in the explicit middle dict — but
        EILName='Intermediate/Middle/Junior High' supplies the level."""
        assert self._f("Intermediate/Middle/Junior High", "8") == "middle"

    def test_eilname_elementary_high_combination_falls_back_to_grades(self):
        """K-12 / 6-12 combo schools (60 SD-county schools incl. Olive
        Peirce Middle, Altus Schools Coastal, Preuss UCSD) have an
        ambiguous EILName. The function falls back to gs_served logic,
        leaving combo-school classification unchanged."""
        # Preuss-like 6-12: existing rule says high.
        assert self._f("Elementary-High Combination", "6-12") == "high"
        # K-12 combo: K-* rule wins, elementary.
        assert self._f("Elementary-High Combination", "K-12") == "elementary"

    def test_adult_eilname_falls_back_to_grades_yields_none(self):
        """Adult / Preschool / Ungraded EILName values defer to
        gs_served, which usually yields None — these aren't K-12
        access options anyway."""
        assert self._f("Adult", "Adult") is None
        assert self._f("Preschool", "P") == "elementary"

    def test_blank_eilname_falls_back_cleanly(self):
        assert self._f("", "9-12") == "high"
        assert self._f(None, "K-6") == "elementary"


class TestComboEilnameNameTiebreaker:
    """Combo-EILName schools whose name carries an unambiguous level
    suffix should resolve via the name. Pre-fix, Olive Peirce Middle
    (gs=6-12, EILName='Elementary-High Combination') resolved to
    'high' via the 6-12 → high rule, even though its name plainly
    says it's a middle school. The combo-tiebreaker walks the name's
    suffix and overrides the gs_served path when the name supplies
    a clear signal.
    """

    def _f(self, eilname, gs, school_name=None):
        from src.scoring.schools.pubschls_loader import (
            _level_from_eilname_then_grades,
        )
        return _level_from_eilname_then_grades(eilname, gs, None, school_name)

    def test_olive_peirce_middle_resolves_via_name(self):
        """gs=6-12 + EILName=combo → grade rule would say high.
        Name 'Olive Peirce Middle' → tiebreaker says middle."""
        assert self._f(
            "Elementary-High Combination",
            "6-12",
            "Olive Peirce Middle",
        ) == "middle"

    def test_preuss_falls_through_to_grades(self):
        """Preuss School UCSD: gs=6-12, EILName=combo, name has no
        level suffix → falls through to gs_served path → high."""
        assert self._f(
            "Elementary-High Combination",
            "6-12",
            "Preuss School UCSD",
        ) == "high"

    def test_combo_school_with_high_suffix_stays_high(self):
        """A combo school named 'X High' should resolve to high
        whether gs_served or name path is taken. Belt-and-suspenders."""
        assert self._f(
            "Elementary-High Combination",
            "6-12",
            "Mission Hills High",
        ) == "high"

    def test_combo_school_with_elementary_suffix_resolves_elementary(self):
        """K-N combo school named 'X Elementary' → elementary."""
        # The gs=K-N path also returns elementary, so this checks the
        # name tiebreaker doesn't interfere when both agree.
        assert self._f(
            "Elementary-High Combination",
            "K-8",
            "Foo Elementary",
        ) == "elementary"

    def test_combo_school_no_suffix_falls_through(self):
        """A combo-school whose name is just 'X Academy' or 'X
        Charter' (no level marker) falls back to gs_served."""
        assert self._f(
            "Elementary-High Combination",
            "K-12",
            "Mt. Everest Academy",
        ) == "elementary"  # K-* dominates → elementary
        assert self._f(
            "Elementary-High Combination",
            "6-12",
            "Health Sciences Academy",
        ) == "high"  # 6-12 with lo>=6, hi>=9 → high

    def test_eilname_explicit_wins_over_name_suffix(self):
        """When EILName explicitly says (e.g.) 'High School', a name
        suffix saying 'Middle' should NOT override — CDE's authoritative
        classification wins over name heuristics."""
        # Hypothetical: a school CDE says is HS but the name has 'Middle'
        # somewhere (interior). The endswith-only suffix check would not
        # match it anyway, but verify EILName precedence regardless.
        assert self._f("High School", "9-12", "Middle Mountain Charter") == "high"
