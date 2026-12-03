"""Tests for the shared school-name normalizer.

Pre-consolidation this logic was duplicated in caaspp_loader,
acgr_loader, and focus_list with subtly different suffix sets.
The consolidated `normalize_school_name` must handle every case
each of the three originals handled, plus the cross-case
collisions they relied on.
"""

from __future__ import annotations

import pytest

from src.scoring.schools.name_normalizer import normalize_school_name


def test_strips_high_school_suffix():
    assert normalize_school_name("La Jolla High School") == "la jolla"


def test_strips_bare_high_suffix():
    assert normalize_school_name("La Jolla High") == "la jolla"


def test_high_school_and_high_collide():
    """The CAASPP/ACGR cross-source assumption — both forms must collide."""
    assert normalize_school_name("La Jolla High School") == normalize_school_name("La Jolla High")


def test_strips_senior_high_school_suffix():
    """ACGR sometimes emits 'Lincoln Senior High School' — must match
    'Lincoln High School' which CAASPP emits."""
    assert normalize_school_name("Lincoln Senior High School") == "lincoln"
    assert normalize_school_name("Lincoln Senior High") == "lincoln"


def test_strips_elementary_school_suffix():
    assert normalize_school_name("Carmel Creek Elementary School") == "carmel creek"
    assert normalize_school_name("Carmel Creek Elementary") == "carmel creek"


def test_strips_middle_school_suffix():
    assert normalize_school_name("Carmel Valley Middle School") == "carmel valley"
    assert normalize_school_name("Carmel Valley Middle") == "carmel valley"


def test_strips_academy_suffix():
    """Focus-list schools like Canyon Crest Academy are looked up by stem."""
    assert normalize_school_name("Canyon Crest Academy") == "canyon crest"


def test_handles_period_in_name():
    """Mt. Carmel High — the period must survive normalization."""
    assert normalize_school_name("Mt. Carmel High") == "mt. carmel"
    assert normalize_school_name("Mt. Carmel High School") == "mt. carmel"


def test_handles_none_and_empty():
    assert normalize_school_name(None) == ""
    assert normalize_school_name("") == ""
    assert normalize_school_name("   ") == ""


def test_handles_no_suffix():
    """A name without any of the known suffixes returns lowercased + stripped."""
    assert normalize_school_name("Some Unique Name") == "some unique name"


def test_longest_suffix_wins():
    """Longest-suffix-first ordering: ' high school' matches before ' high'."""
    # If ' high' were checked first, we'd strip it and leave ' school' behind.
    out = normalize_school_name("Foo Bar High School")
    assert out == "foo bar"
    assert "school" not in out


def test_suffixes_sorted_strictly_longest_first():
    """The _SUFFIXES tuple invariant: every suffix is at least as long as
    the next. A future contributor adding a new variant out of order
    would break the longest-prefix-wins property in subtle ways."""
    from src.scoring.schools.name_normalizer import _SUFFIXES
    lengths = [len(s) for s in _SUFFIXES]
    assert lengths == sorted(lengths, reverse=True), (
        f"_SUFFIXES not in longest-first order: {_SUFFIXES}"
    )


def test_academy_school_normalizes_consistently():
    """'X Academy' and 'X Academy School' normalize to the same key.

    Cross-source pairs where one side has the compound 'Academy School'
    and the other has just 'Academy' would otherwise silently fail to
    collide. The iterated normalizer strips both suffixes.
    """
    a = normalize_school_name("Pacific Academy")
    b = normalize_school_name("Pacific Academy School")
    assert a == b == "pacific"


def test_iterated_strips_multiple_suffixes():
    """A compound-suffix name (Academy School) strips down via two passes."""
    assert normalize_school_name("Foo Bar Academy School") == "foo bar"


def test_iterated_terminates():
    """A name that ends with no suffix terminates the loop immediately."""
    assert normalize_school_name("Solana Pacific") == "solana pacific"


def test_idempotent():
    """Normalizing an already-normalized name is a no-op."""
    once = normalize_school_name("Canyon Crest Academy")
    twice = normalize_school_name(once)
    assert once == twice


@pytest.mark.parametrize("name,expected", [
    ("Del Norte High", "del norte"),
    ("DEL NORTE HIGH SCHOOL", "del norte"),
    ("Westview High School", "westview"),
    ("Torrey Pines High", "torrey pines"),
    ("Bonsall High", "bonsall"),
    ("Oakdale High", "oakdale"),
    # "Preuss School UCSD" doesn't end with any known suffix — kept whole.
    # The focus-list lookup keys on this same full form so the collision works.
    ("Preuss School UCSD", "preuss school ucsd"),
    # Similarly, "High Tech High North County" doesn't end with a suffix.
    ("High Tech High North County", "high tech high north county"),
])
def test_canonical_focus_list_normalizations(name, expected):
    """Spot-check normalizations of every common focus-list pattern.

    Note: 'High Tech High North County' does NOT match any suffix
    (' north county' isn't in the suffix list), so it stays full-name.
    """
    assert normalize_school_name(name) == expected


# ---------------------------------------------------------------------------
# infer_level_from_name — shared by caaspp_loader and pubschls_loader
# ---------------------------------------------------------------------------

from src.scoring.schools.name_normalizer import infer_level_from_name


@pytest.mark.parametrize("name,expected", [
    # Explicit suffixes
    ("Torrey Pines High School",       "high"),
    ("Mira Mesa High",                 "high"),
    ("Granger Junior High",            "middle"),  # endswith " junior high"
    ("Lincoln Senior High",            "high"),    # endswith " senior high"
    ("Oak Crest Middle School",        "middle"),
    ("La Jolla Middle",                "middle"),
    ("Sunset Elementary School",       "elementary"),
    ("Crown Point Elementary",         "elementary"),
    # " jr high" defensive fallback (no actual SD-county example today
    # but kept for variation tolerance).
    ("Acme Jr High",                   "middle"),
    # Names without level markers → return None.
    ("Preuss School UCSD",             None),
    ("Canyon Crest Academy",           None),
    ("High Tech High North County",    None),  # trailing 'County' preempts
    ("Olive Peirce Middle",            "middle"),
])
def test_infer_level_from_name(name, expected):
    """The shared suffix table maps school names to their level.

    Two consumers depend on this — `caaspp_loader._infer_level_from_name`
    (level field on each parsed CAASPP record) and
    `pubschls_loader._level_from_name_suffix` (combo-EILName
    tiebreaker for "X Middle" 6-12 schools like Olive Peirce). Both
    re-export the shared helper so the suffix table can't drift
    between modules."""
    assert infer_level_from_name(name) == expected


def test_infer_level_handles_none_and_empty():
    assert infer_level_from_name(None) is None
    assert infer_level_from_name("") is None
    assert infer_level_from_name("   ") is None


def test_infer_level_longest_suffix_wins():
    """`senior high school` (19 chars) wins over a nested `high
    school` (12) or `high` (5). The table is sorted by descending
    length so the first match in iteration order is the right one."""
    assert infer_level_from_name("Foo Senior High School") == "high"
    # 'junior high school' (19) > 'junior high' (12) > 'high school' (12) > 'high' (5)
    assert infer_level_from_name("Foo Junior High School") == "middle"


def test_caaspp_and_pubschls_share_the_inference():
    """Both loader-private aliases (`_infer_level_from_name` in
    caaspp_loader and `_level_from_name_suffix` in pubschls_loader)
    point at the same shared `infer_level_from_name` so the two
    can't drift on suffix patterns. Verify by identity."""
    from src.scoring.caaspp_loader import _infer_level_from_name as caaspp_fn
    from src.scoring.schools.pubschls_loader import (
        _level_from_name_suffix as pubschls_fn,
    )
    assert caaspp_fn is infer_level_from_name
    assert pubschls_fn is infer_level_from_name
