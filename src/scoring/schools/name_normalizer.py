"""Single source of truth for school-name normalization.

Strips common school-name suffixes ("High School", "Elementary", etc.)
so name strings emitted by different data sources (Zillow's
`assignedSchools.name`, CDE's CAASPP/ACGR/CGR, NCES SABS's `schnam`)
collide on lookup.

Pre-consolidation this logic was duplicated across five places —
`caaspp_loader._normalize_name`, `acgr_loader._normalize_name`,
`cgr_loader._normalize_name`, `focus_list._normalize`, and
`scripts/validate_school_boundaries._normalize`. They agreed in
the common cases but diverged on edge cases: cgr_loader additionally
split " - Campus of Applied Science" descriptors and stripped extra
suffix tokens (" hs", " ms", " es", " junior high"), leaving "Del
Lago Academy - Campus of Applied Science" keyed as "del lago" in
CGR but "del lago academy - campus of applied science" everywhere
else. The validation script's local copy was missing " senior high"
and only single-pass (so "Pacific Academy School" normalized to
"pacific academy" instead of "pacific"). This module is now the
single source for all five; cgr_loader migrated in v2 of its cache
schema (a stale pre-v2 cache is auto-invalidated and re-parsed).

Suffixes are checked in longest-first order so that " high school"
matches before " high" — without that ordering, " high" would
incorrectly catch the first half of " high school". The full set is
sorted programmatically (longest-first) rather than hand-maintained
so adding a new variant doesn't risk an ordering regression.

Intentional non-features:
- No " - Descriptor" splitting. The shared key keeps the full
  hyphenated suffix because that's how CAASPP / ACGR / pubschls /
  focus_list all store schools like "Del Lago Academy - Campus of
  Applied Science" — preserving the descriptor is what makes the
  cross-source keys collide.
- No bare " hs" / " ms" / " es" stripping. None of those tokens
  appear in any data source we cross-reference.
"""

from __future__ import annotations


# Strictly longest-first ordering, sorted by descending length. The
# longest-prefix-wins invariant prevents a shorter suffix (e.g.,
# " school") from stealing the match from a longer one (e.g.,
# " elementary school"). Sorted programmatically rather than
# hand-maintained so adding a new variant doesn't risk an ordering
# regression.
_SUFFIXES: tuple[str, ...] = tuple(sorted(
    (
        " senior high school",
        " senior high",
        " elementary school",
        " middle school",
        " high school",
        " elementary",
        " academy",
        " middle",
        " school",
        " high",
    ),
    key=len,
    reverse=True,
))


def normalize_school_name(name: str | None) -> str:
    """Normalize a school name for cross-source lookup.

    Lowercases, strips leading/trailing whitespace, removes commas (so
    "X, Y, and Z" matches "X Y and Z" across data sources), then
    iteratively removes matching suffixes from `_SUFFIXES` until none
    remain. Returns an empty string for None / blank input.

    Comma stripping covers the SABS/CAASPP/pubschls naming divergence
    for the 2 SD-county schools whose CDE name uses Oxford commas
    ("Vista Magnet Middle School of Technology, Science, and Math",
    "Science, Technology, Engineering, Arts, and Math Academy") while
    the NCES SABS schnam drops the commas. Without this step, those
    schools' SABS-zoned residents got score_school called with the
    no-comma SABS form, the normalize collapsed to a different key
    than the CDE-side data, and CAASPP lookup missed entirely.

    Iteration matters: "Pacific Academy School" needs ' school' stripped
    first (→ "pacific academy"), then ' academy' on the next pass (→
    "pacific"). Without iteration, the single-pass result would mismatch
    "Pacific Academy" → "pacific". With iteration, both forms collide
    on "pacific".

    Examples:
        >>> normalize_school_name("La Jolla High School")
        'la jolla'
        >>> normalize_school_name("Mt. Carmel High")
        'mt. carmel'
        >>> normalize_school_name("Canyon Crest Academy")
        'canyon crest'
        >>> normalize_school_name("Pacific Academy School")
        'pacific'
        >>> normalize_school_name("Vista Magnet Middle School of Technology, Science, and Math")
        'vista magnet middle school of technology science and math'
        >>> normalize_school_name(None)
        ''
    """
    s = (name or "").strip().lower()
    if not s:
        return s
    # Strip commas (collapse with adjacent whitespace if present) so
    # Oxford-comma variants match. Done once before suffix iteration —
    # commas don't recur after stripping.
    if "," in s:
        s = s.replace(",", " ")
        # Collapse any runs of whitespace that result from comma removal.
        s = " ".join(s.split())
    # Iterate until no suffix matches. The loop terminates because each
    # iteration strictly shortens `s` (any matching suffix is at least
    # 5 chars long).
    while True:
        stripped = False
        for suffix in _SUFFIXES:
            if s.endswith(suffix):
                s = s[: -len(suffix)].strip()
                stripped = True
                break
        if not stripped:
            return s


# Suffix → level mapping for the consolidated name-based level
# inference. Two consumers use this:
#   - caaspp_loader._infer_level_from_name (level field on each
#     parsed CAASPP record, used to disambiguate cross-level
#     normalized-name collisions like "Hilltop Senior High" vs
#     "Hilltop Middle").
#   - pubschls_loader._level_from_name_suffix (combo-EILName
#     tiebreaker for "X Middle" 6-12 schools like Olive Peirce).
#
# Single source of truth — both modules import this so a future
# rename / suffix-variant addition doesn't have to be made in two
# places. Order matters: longer suffixes must match first
# (" senior high school" must win over a nested " high school" /
# " high"). The dict-style sorting below keys on len descending so
# the loader's `for suffix, level in NAME_LEVEL_SUFFIXES:` pattern
# finds the longest match first.
NAME_LEVEL_SUFFIXES: tuple[tuple[str, str], ...] = tuple(sorted(
    (
        (" senior high school",  "high"),
        (" senior high",         "high"),
        (" junior high school",  "middle"),
        (" junior high",         "middle"),
        (" jr high",             "middle"),
        (" middle school",       "middle"),
        (" high school",         "high"),
        (" elementary school",   "elementary"),
        (" middle",              "middle"),
        (" elementary",          "elementary"),
        (" high",                "high"),
    ),
    key=lambda kv: len(kv[0]),
    reverse=True,
))


def infer_level_from_name(name: str | None) -> str | None:
    """Return 'elementary' | 'middle' | 'high' from a school name's suffix.

    Returns None when no level marker is present (e.g., "Preuss
    School UCSD", "Canyon Crest Academy", "High Tech High North
    County" — the trailing "County" preempts " High"). Endswith-only
    so a name with an interior level word (e.g., "Middle Creek
    Charter") falls through.
    """
    if not name:
        return None
    s = name.strip().lower()
    for suffix, lvl in NAME_LEVEL_SUFFIXES:
        if s.endswith(suffix):
            return lvl
    return None
