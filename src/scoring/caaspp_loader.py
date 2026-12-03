"""Load California CAASPP (Smarter Balanced) test results for school scoring.

Parses the CDE-published San Diego County research file into per-school
academic-outcome metrics, for All Students, All Grades:

- "Percentage Standard Met and Above" (ELA + Math) — the floor signal:
  what share of students hit a baseline level of proficiency. Surfaced
  via `proficiency_score()`.
- "Percentage Standard Exceeded" (ELA + Math) — the top-quartile
  signal (Φ17 / F.3): what share of students exceed proficient. Used
  as the elementary ceiling signal in `schools/quality.py`. Surfaced
  via `top_quartile_score()`.

**Cross-level collision handling.** The shared name normalizer collapses
"Hilltop Senior High" and "Hilltop Middle" to the same stem ("hilltop"),
which is fine for cross-source matching within a level but would silently
overwrite records if we keyed the CAASPP dict by normalized name alone.
The pre-fix loader did exactly that: when both a HS and a MS sharing a
stem were parsed, the second school's ELA/MATH percentages overwrote the
first's while keeping the first record's name/school_code — emitting a
data-corrupted record that mixed HS metadata with MS test scores (or vice
versa). 45 SD-county schools collided in the 2023-24 dataset, including
4 of the 22 top-HS focus list (Coronado, Eastlake, La Jolla, Torrey Pines).

The current loader keeps each school's record intact by appending a
level suffix (`"::high"` / `"::middle"` / `"::elementary"`) to the
normalized key whenever a collision is detected. The first-encountered
school keeps the bare normalized key; subsequent collisions get
level-suffixed keys. `lookup_school` accepts an optional `level` hint
and tries the level-suffixed key first, falling back to the bare key —
correct regardless of file-iteration order. Callers that don't pass a
level still get a deterministic (insertion-first) record; callers that
do pass a level get the correct school.

Caches the parsed dict as JSON to avoid re-parsing the 75 MB CSV on
every run. The cache schema is versioned (`CACHE_SCHEMA_VERSION`) so
a pre-Φ17 cache (without exceeded fields) is rejected and rebuilt
rather than served back with missing keys.

Source file pattern (free, public, ~12 MB zipped):
    https://caaspp-elpac.ets.org/caaspp/researchfiles/sb_ca{YEAR}_all_{COUNTY}_csv_v1.zip
where YEAR is the school-year-end (e.g. 2024 = 2023-24) and COUNTY is the
two-digit CA county code (San Diego = 37).

This is academic outcomes only — no equity-gap weighting. Demographics is
a separate, per-user scorer in user_scorer.py and stays separate.
"""

from __future__ import annotations

import io
import json
import logging
import zipfile
from pathlib import Path

from src.scoring.schools.name_normalizer import (
    infer_level_from_name as _infer_level_from_name,
    normalize_school_name,
)

logger = logging.getLogger(__name__)

# CAASPP CSV columns (caret-delimited). Indices are 0-based. Verified
# against the 2023-24 SD County research file header.
COL_SCHOOL_CODE = 3
COL_SCHOOL_NAME = 4
COL_TEST_ID = 9         # 1 = ELA, 2 = Math
COL_GROUP_ID = 10       # 1 = All Students
COL_GRADE = 11          # 13 = All Grades summary
COL_PCT_STANDARD_EXCEEDED = 16   # Φ17 / F.3 — top-quartile ceiling signal
COL_PCT_MET_OR_ABOVE = 20
COL_N_TESTED = 14

ALL_STUDENTS = "1"
ALL_GRADES = "13"
TEST_ID_ELA = "1"
TEST_ID_MATH = "2"

# Cache-schema version. Bumped when a new column starts being parsed so
# any caaspp_parsed.json written by an earlier loader version is
# rejected and re-built rather than served back with missing fields.
# Stored under the `_schema_version` sentinel key in the cached dict
# (alongside the per-key record values; the sentinel is filtered out
# at every key-iteration site that walks records).
#   v2 = adds ela_exceeded_pct + math_exceeded_pct (Φ17 / F.3 ceiling)
#   v3 = adds `level` field + per-level collision disambiguation in
#        the bucketed key scheme. A v2 cache lacks `level` and has
#        corrupted records for the ~45 SD-county collisions, so we
#        reject and re-parse rather than serve back the bad data.
#   v4 = normalizer strips commas (so SABS's "Vista Magnet ... Science
#        and Math" matches CAASPP's "...Technology, Science, and
#        Math"). Two SD-county records' keys move from comma-form to
#        no-comma-form; a v3 cache served back unchanged would have
#        stale keys that lookup_school can't find.
CACHE_SCHEMA_VERSION = 4


# Trailing level-marker patterns we use to infer a school's level from
# its name. Matched in longest-first order so " senior high" wins over
# " high". Schools without any of these suffixes get level=None (e.g.,
# "Preuss School UCSD", "Canyon Crest Academy") and are stored under
# their bare normalized key — they don't collide with anything since
# the name itself is unique.
# `_infer_level_from_name` re-exports the shared
# `name_normalizer.infer_level_from_name` so external callers (none
# today, but the symbol used to live here) keep the local alias.
# Inference logic lives in `name_normalizer` to keep the caaspp and
# pubschls loaders from drifting on suffix patterns.


def _parse_pct(value: str) -> float | None:
    if not value or value == "*" or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _parse_int(value: str) -> int | None:
    if not value or value == "*":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_caaspp_zip(
    zip_path: Path,
    *,
    name_overrides: dict[str, str] | None = None,
) -> dict[str, dict]:
    """Parse a CAASPP county zip into per-school score records.

    Each record contains:
        - name / school_code: original CDE identifiers
        - level: inferred from the school's name suffix ('elementary' /
          'middle' / 'high'), or None when the name has no level marker
          (e.g., "Preuss School UCSD"). Used by `lookup_school` to pick
          the right record when multiple schools share a normalized name.
        - ela_pct / math_pct: Standard Met and Above (floor signal)
        - ela_exceeded_pct / math_exceeded_pct: Standard Exceeded only
          (Φ17 / F.3 top-quartile ceiling signal)
        - n_ela / n_math: total tested counts

    Args:
        zip_path: CAASPP research-file zip on disk.
        name_overrides: optional `{school_code: full_name}` map for
            schools whose CAASPP-emitted name is truncated at the 50-
            char CDE column limit. Three SD-county schools are
            affected:
              0114637 Vista Magnet Middle School of Technology, Science, and Math
              0132431 Science, Technology, Engineering, Arts, and Math Academy
              6038608 Lemon Grove Academy for the Sciences and Humanities
            Without overrides, these get keyed under their truncated
            form and downstream lookups by SABS / pubschls name miss.
            `load_caaspp` builds the map from pubschls (cross-ref by
            school_code = last 7 of CDS) and threads it through.

    Collision handling: when two schools share a normalized stem (e.g.,
    "Hilltop Senior High" and "Hilltop Middle" both normalize to
    "hilltop"), the first-encountered school keeps the bare normalized
    key and subsequent collisions get level-suffixed keys
    (`"hilltop::middle"`). `lookup_school` reads back via level hint so
    both schools are recoverable regardless of file-iteration order.

    Only retains rows where Group=All Students and Grade=All Grades summary.
    Schools missing both ELA and Math met-or-above are dropped (consistent
    with pre-Φ17 behavior).
    """
    schools: dict[str, dict] = {}
    overrides = name_overrides or {}
    # Track each (norm_key, school_code) → key-in-dict mapping so the
    # ELA pass and the MATH pass for the same school find the same
    # record (avoids creating two rows on a per-test-id basis).
    school_to_dict_key: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        if not names:
            raise ValueError(f"empty zip: {zip_path}")
        with zf.open(names[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8", errors="replace") as f:
            header = f.readline()  # skip header
            del header
            for line in f:
                fields = line.rstrip("\n").split("^")
                if len(fields) <= COL_PCT_MET_OR_ABOVE:
                    continue
                if fields[COL_GROUP_ID] != ALL_STUDENTS:
                    continue
                if fields[COL_GRADE] != ALL_GRADES:
                    continue
                school_name = fields[COL_SCHOOL_NAME].strip()
                if not school_name:
                    continue
                school_code = fields[COL_SCHOOL_CODE]
                # CAASPP truncates school names at the 50-char column
                # limit, so 3 SD-county schools with longer names get
                # stored at truncated normalized keys (e.g., "Vista
                # Magnet Middle School of Technology, Science," instead
                # of the full "...Science, and Math"). When a caller
                # supplies a name_overrides map, swap to the canonical
                # full name from pubschls before normalizing.
                if school_code in overrides:
                    school_name = overrides[school_code]
                norm = normalize_school_name(school_name)
                level = _infer_level_from_name(school_name)
                # Resolve where to store this school's record. The (norm,
                # school_code) tuple disambiguates ELA-vs-MATH passes for
                # the same school; the collision check below handles the
                # cross-school-same-norm case.
                dict_key = school_to_dict_key.get((norm, school_code))
                if dict_key is None:
                    existing = schools.get(norm)
                    if existing is None:
                        dict_key = norm
                    elif existing.get("school_code") == school_code:
                        # Same school re-encountered (different test_id) but the
                        # ELA-pass mapping wasn't recorded yet — retry path on
                        # the first MATH row when ELA had no record. Reuse.
                        dict_key = norm
                    else:
                        # Cross-school collision. Pick a level-suffixed key.
                        # When level inference fails, fall back to the
                        # school_code suffix so the record is still recoverable
                        # by lookup_school's level-hint path.
                        suffix = level or f"code-{school_code}"
                        dict_key = f"{norm}::{suffix}"
                        # SAME-level multi-district collision (e.g., four
                        # "Central Elementary" schools across SD county
                        # districts). The level-suffixed key is already
                        # taken by a different school — fall through to
                        # the unambiguous code-suffix key. lookup_school
                        # without a school_code hint can only return ONE
                        # of these, which is the irreducible limit of
                        # name-based lookup; but the records themselves
                        # are no longer being overwritten.
                        if (
                            dict_key in schools
                            and schools[dict_key].get("school_code") != school_code
                        ):
                            dict_key = f"{norm}::code-{school_code}"
                    school_to_dict_key[(norm, school_code)] = dict_key
                rec = schools.setdefault(
                    dict_key,
                    {
                        "name": school_name,
                        "school_code": school_code,
                        "level": level,
                        "ela_pct": None,
                        "math_pct": None,
                        "ela_exceeded_pct": None,
                        "math_exceeded_pct": None,
                        "n_ela": None,
                        "n_math": None,
                    },
                )
                pct = _parse_pct(fields[COL_PCT_MET_OR_ABOVE])
                exceeded = _parse_pct(fields[COL_PCT_STANDARD_EXCEEDED])
                n = _parse_int(fields[COL_N_TESTED])
                test_id = fields[COL_TEST_ID]
                if test_id == TEST_ID_ELA:
                    rec["ela_pct"] = pct
                    rec["ela_exceeded_pct"] = exceeded
                    rec["n_ela"] = n
                elif test_id == TEST_ID_MATH:
                    rec["math_pct"] = pct
                    rec["math_exceeded_pct"] = exceeded
                    rec["n_math"] = n

    return {k: v for k, v in schools.items() if v["ela_pct"] is not None or v["math_pct"] is not None}


def _cache_has_current_schema(cached: dict) -> bool:
    """Confirm the cached parse matches the loader's current schema.

    Cache format (v4): wrapped `{"_schema_version": 4, "schools":
    {key: record}}` on disk. load_caaspp unwraps the schools sub-dict
    before returning, so downstream consumers see a flat
    `dict[norm_key, record]` (iteration semantics preserved).

    Schema history:
      v2: Φ17 / F.3 added `ela_exceeded_pct` / `math_exceeded_pct`.
      v3: Cross-level-collision fix added `level` + level-suffixed
          collision keys.
      v4: Wrap with `_schema_version` sentinel + normalizer strips
          commas (re-keys 2 SD-county Oxford-comma names; a v3 cache
          would serve those at stale comma-form keys).
    Legacy flat caches (no wrapper) get rejected; v3 → v4 forced re-parse.
    """
    if not cached:
        return True  # empty parse is legal — let it through
    if not isinstance(cached, dict):
        return False
    if cached.get("_schema_version") != CACHE_SCHEMA_VERSION:
        return False
    schools = cached.get("schools")
    if not isinstance(schools, dict) or not schools:
        return True  # version-correct empty parse is allowed
    sample = next(iter(schools.values()))
    if not isinstance(sample, dict):
        return False
    return all(
        k in sample
        for k in ("ela_pct", "math_pct", "ela_exceeded_pct", "math_exceeded_pct", "level")
    )


def load_caaspp(
    zip_path: Path = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip"),
    cache_path: Path = Path(".school_data_cache/caaspp_parsed.json"),
) -> dict[str, dict]:
    """Load parsed CAASPP data, using a JSON cache to skip re-parsing the CSV.

    Cache file is a wrapper dict `{"_schema_version": N, "schools":
    {key: record}}`. Consumers receive the inner `schools` sub-dict
    so their iteration semantics (`for v in caaspp.values()`,
    `for k, v in caaspp.items()`) are unchanged across the wrap.
    """
    if not zip_path.exists() and not cache_path.exists():
        raise FileNotFoundError(
            f"CAASPP data missing: neither {zip_path} nor {cache_path}"
        )
    if cache_path.exists() and zip_path.exists() and (
        cache_path.stat().st_mtime >= zip_path.stat().st_mtime
    ):
        with open(cache_path) as f:
            cached = json.load(f)
        if _cache_has_current_schema(cached):
            logger.debug(f"Loading CAASPP from cache: {cache_path}")
            return cached.get("schools") or {}
        logger.info("CAASPP cache schema out of date — re-parsing %s", zip_path)
    if not zip_path.exists():
        # Have cache but no raw zip — return cache (best-effort). Unwrap
        # if v4+ wrapped; else hand back legacy flat shape as-is so a
        # raw-file-deleted operator state still loads.
        logger.debug(f"CAASPP raw zip missing; serving stale cache: {cache_path}")
        with open(cache_path) as f:
            data = json.load(f)
        if isinstance(data, dict) and "schools" in data and "_schema_version" in data:
            return data["schools"]
        return data
    logger.info(f"Parsing CAASPP zip {zip_path} (slow path)")
    # Build the truncated-name override map from pubschls so the 3
    # SD-county schools with names > 50 chars get stored under their
    # full-name normalized keys. Pubschls is optional — if it can't be
    # loaded, the parse runs with the raw (sometimes-truncated) names.
    name_overrides: dict[str, str] = {}
    try:
        from src.scoring.schools.pubschls_loader import load_pubschls
        pubschls = load_pubschls()
        for cds, row in pubschls.items():
            name = row.get("school_name", "")
            # Pubschls's school_code is the last 7 chars of the 14-char CDS.
            if name and len(cds) >= 7 and len(name) > 49:
                name_overrides[cds[-7:]] = name
    except (FileNotFoundError, ImportError):
        pass
    parsed = parse_caaspp_zip(zip_path, name_overrides=name_overrides)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(
            {"_schema_version": CACHE_SCHEMA_VERSION, "schools": parsed},
            f,
        )
    logger.info(f"Cached {len(parsed)} schools to {cache_path}")
    return parsed


def lookup_school(
    caaspp: dict[str, dict],
    school_name: str,
    *,
    level: str | None = None,
    school_code: str | None = None,
) -> dict | None:
    """Look up a school's CAASPP record by Zillow-style name.

    Args:
        caaspp: parsed CAASPP dict from `load_caaspp`.
        school_name: school name in any common form (e.g.,
            "La Jolla High School" / "La Jolla High" / SABS schnam).
        level: optional 'elementary' / 'middle' / 'high' hint. When the
            normalized name collides with another school (HS/MS/ES
            sharing a stem like "hilltop"), passing the level ensures
            the right school is returned. Without a level hint, the
            lookup returns whichever record was inserted first under
            the bare normalized key — fine for unique names but
            insertion-order-dependent for collisions. Callers that
            know the level (e.g., `quality.score_school`) should
            always pass it.
        school_code: optional 7-digit CAASPP `school_code` (last 7
            chars of CDS). When supplied, it disambiguates same-name
            same-level schools across districts — e.g., the 4 SD-county
            "Central Elementary" schools (Encinitas / EUSD / National /
            SDUSD / South Bay). Without this hint, lookup returns
            whichever record was inserted first under the bare key,
            silently misattributing CAASPP data to 3 of the 4 schools.
            Strongly recommended when the caller has a CDS-coded record
            (boundary inference, access_set, pubschls); a no-op when
            the school name is already unique. Strips any leading
            zeros to tolerate caller variation (CAASPP stores the code
            without padding in the source CSV; some pubschls fields
            zero-pad to 7 chars).

    Returns:
        The matching record dict, or None when not found.

    Resolution order:
      0. When `school_code` is given, find ANY record whose
         `school_code` matches — bypasses name normalization
         collisions entirely. This is the most-specific path and
         wins over the level-hint heuristics.
      1. `"{norm}::{level}"` direct hit (when level is hinted).
      2. Among all candidates (bare + level-suffixed siblings), any
         record whose `level` field equals the hint.
      3. Any candidate whose `level` is None (schools whose name
         doesn't carry a level marker, e.g., "Classical Academy" or
         "Mar Vista Academy" — could be the right level, the loader
         couldn't infer from the name alone).
      4. None — better to return no record than a wrong-level one.
    """
    norm = normalize_school_name(school_name)
    if school_code:
        target = school_code.lstrip("0") or "0"
        prefix = f"{norm}::"
        for k, v in caaspp.items():
            if k != norm and not k.startswith(prefix):
                continue
            rec_code = (v.get("school_code") or "").lstrip("0") or "0"
            if rec_code == target:
                return v
        # No name+code match — try a code-only sweep so a name
        # variation (e.g., focus_list canonical form vs CAASPP's
        # exact spelling) doesn't silently drop the lookup. The
        # caller's school_code is authoritative when present.
        for v in caaspp.values():
            rec_code = (v.get("school_code") or "").lstrip("0") or "0"
            if rec_code == target:
                return v
        # The code is authoritative — if no record matched, the
        # caller asked for a school CAASPP does not have. Return
        # None instead of falling through to the name-based path,
        # which would silently return a sibling under the same
        # normalized name (e.g., "San Pasqual Academy" without a
        # CAASPP record would otherwise resolve to "San Pasqual
        # High"'s record via the bare-norm bucket).
        return None
    if not level:
        return caaspp.get(norm)
    direct = caaspp.get(f"{norm}::{level}")
    if direct is not None:
        return direct
    bare = caaspp.get(norm)
    prefix = f"{norm}::"
    siblings = [v for k, v in caaspp.items() if k.startswith(prefix)]
    candidates = [bare, *siblings] if bare is not None else siblings
    if not candidates:
        return None
    # Exact-level match wins.
    for v in candidates:
        if v.get("level") == level:
            return v
    # Level-unknown match (school name doesn't carry level marker).
    for v in candidates:
        if v.get("level") is None:
            return v
    # Only wrong-level records present — refuse to return a misleading one.
    return None


def proficiency_score(record: dict) -> float | None:
    """Combine ELA + Math met-or-above % into a 0-100 academic-outcome score.

    Returns None if both are missing. Equal weight when both present.
    """
    ela = record.get("ela_pct")
    math = record.get("math_pct")
    if ela is None and math is None:
        return None
    if ela is None:
        return math
    if math is None:
        return ela
    return (ela + math) / 2.0


def top_quartile_score(record: dict) -> float | None:
    """Φ17 / F.3 — combine ELA + Math 'Standard Exceeded' % into 0-100.

    "Standard Exceeded" is the top-quartile signal: it isolates the
    share of students operating above proficient, which distinguishes
    schools where strong students *excel* from schools where merely
    "proficient" is the ceiling. Used as the elementary ceiling signal
    by quality.py.

    Equal-weight average of ELA and Math (matching `proficiency_score`).
    Returns None when both are missing.
    """
    ela = record.get("ela_exceeded_pct")
    math = record.get("math_exceeded_pct")
    if ela is None and math is None:
        return None
    if ela is None:
        return math
    if math is None:
        return ela
    return (ela + math) / 2.0
