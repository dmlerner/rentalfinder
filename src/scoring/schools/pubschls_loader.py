"""Load + categorize the CDE Public Schools directory (pubschls.txt).

The directory is the authoritative roster of every public school in
California: CDS code, NCES IDs, district, lat/lon, charter/magnet flag,
grades served, status. We use it for access-set enumeration (T2
in-district choice + T4 charters within range).

Cached as a JSON dict keyed by CDS code. ~18k rows, parses fast (~1s).

Exposes two public categorization helpers used by downstream consumers:
- `is_comprehensive(school)` — filters out continuation /
  alternative / special-ed / independent-study / community-day
  schools. Single source of truth used by access_set, district_inference,
  charter_classifier, and the calibration template generator.
- `NON_COMPREHENSIVE_SOC_SUBSTRINGS` — the underlying substring tuple
  (importable for tests / introspection).
"""

from __future__ import annotations

import csv
import json
import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)


# soc_type substrings that mark a school as non-comprehensive — these
# are alternative-format / institutional schools whose enrollment isn't
# equivalent to a regular comprehensive K-12 placement for a generic
# family address. Consumers (access_set, district_inference,
# charter_classifier) filter these out using `is_comprehensive` so the
# same filter list is enforced consistently. A divergence here would
# silently inflate the access set / mis-anchor district inference.
#
# Membership notes:
#   "continuation"      — Continuation High Schools (court / probation /
#                         credit-recovery placement).
#   "alternative"       — Alternative Schools of Choice (district-level
#                         alt-format placement).
#   "special education" — Special Education Schools (district-run SDC).
#   "independent study" — Independent Study programs.
#   "community day"     — District + County Community Day Schools
#                         (custody / probation placement).
#   "county community"  — County Community (court community catch-all
#                         not always paired with "day schools").
#   "juvenile court"    — Juvenile Court Schools (foster / court
#                         custody — e.g., San Pasqual Academy, San
#                         Diego County Court). Two SD-county schools
#                         currently in pubschls.
#   "adult education"   — Adult Education Centers (not K-12).
#   "preschool"         — Preschool programs (not part of K-12
#                         boundary-assignment system).
#   "opportunity"       — Opportunity Schools (alternative behavior /
#                         attendance placement).
#   "roc/rop"           — Regional Occupational Centers / Programs
#                         (vocational ed, not a K-12 grad path).
NON_COMPREHENSIVE_SOC_SUBSTRINGS: tuple[str, ...] = (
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
)


# Per-CDS overrides that force `is_comprehensive` → True regardless of
# soc_type. The "Alternative Schools of Choice" SOC is too broad — it
# covers genuinely-alternative schools (credit recovery, virtual
# academies, independent study) AND real comprehensive magnet HS with
# thematic focus. The substring filter can't distinguish the two, so
# operator-blessed entries (focus_list HS that CDE categorized as
# "alternative") are listed here as exceptions.
#
#   37684520118430 — Mission Vista High (Vista Unified, focus_list
#                    HS with composite 66, magnet=True). CDE
#                    soc_type='Alternative Schools of Choice' because
#                    of its thematic-magnet format; substantively a
#                    comprehensive 9-12 HS with full A-G coursework.
#                    Without this override Mission Vista was silently
#                    absent from Vista-USD T2 access_set enumeration.
COMPREHENSIVE_SOC_OVERRIDE_CDS: frozenset[str] = frozenset({
    "37684520118430",
})


@lru_cache(maxsize=64)
def _is_comprehensive_soc(soc_type: str) -> bool:
    """Inner predicate over the raw SOCType string, memoized.

    pubschls has ~30 distinct soc_type values; caching the bool result
    skips the lowercase + 5 substring checks on hot paths. Called
    43k+ times per pipeline run pre-cache (300 listings × 3 levels ×
    ~48 schools per access_set enumeration pass per the v4.1
    enumerator), profile-driven win.
    """
    return not any(s in soc_type for s in NON_COMPREHENSIVE_SOC_SUBSTRINGS)


def is_comprehensive(school: dict) -> bool:
    """True when the school's SOCType doesn't match a non-comprehensive marker.

    Args:
        school: a pubschls record (must carry `soc_type`; `cds` is
            consulted for the per-CDS override path).

    Returns:
        False for continuation / alternative / special-ed / independent-
        study / community-day / juvenile-court / adult-ed / preschool /
        opportunity / ROC-ROP / county-community schools; True otherwise.

    Per-CDS override: schools in `COMPREHENSIVE_SOC_OVERRIDE_CDS` are
    forced True regardless of soc_type. Used for focus-list entries
    that CDE classified under a broad "Alternative Schools of Choice"
    SOC but that are substantively comprehensive — e.g., Mission Vista
    High (magnet-thematic 9-12 HS in Vista Unified).
    """
    cds = school.get("cds")
    if cds and cds in COMPREHENSIVE_SOC_OVERRIDE_CDS:
        return True
    return _is_comprehensive_soc((school.get("soc_type") or "").lower())


def _is_active(row: dict) -> bool:
    return (row.get("StatusType") or "").strip() == "Active"


def _level_from_grades(
    gs_served: str | None,
    soc_type: str | None = None,
) -> str | None:
    """Map GSserved (e.g. 'K-6', '7-8', '9-12') to a level bucket.

    Returns 'elementary' | 'middle' | 'high' | None.
    Schools spanning multiple bands (K-8, K-12) are mapped to their
    PRIMARY level by enrollment-pattern heuristic: K-* → elementary,
    *-12 with low end >=7 → high, anything 6-8 / 7-8 / 6-9 → middle.

    `soc_type` (optional) is consulted only as a tiebreak for ambiguous
    grade ranges that aren't covered by the explicit patterns —
    notably "5-8" (which the original logic returned None for) and
    "4-8" (multi-band span with no clean primary level). When the SOC
    type carries an explicit level signal ("Elementary Schools",
    "Intermediate/Middle Schools", "High Schools"), the function uses
    it to disambiguate. Without a SOC hint, ambiguous ranges still
    return None.

    Previously this function returned None for 5 SD-county schools
    with valid gs_served strings — KIPP Adelante (5-8 charter),
    College Preparatory Middle (5-8 charter), La Mesa Arts Academy
    (5-8), Quantum Academy (4-8), Creekside Early Learning Center
    (bare K). The None result meant those schools were silently
    omitted from the access set at every level; this fix gives them
    correct level classification so middle-level access-set
    enumeration includes them for SDUSD and countywide-charter users.
    """
    if not gs_served:
        return None
    g = gs_served.strip().upper()
    if not g or g in ("N/A", "ADULT"):
        return None
    # Common cases. K-* / TK-* / PK-* / P-* always classify as
    # elementary — the K-identity dominates regardless of the upper
    # bound (K-5, K-8, K-12 all default to elementary per the
    # docstring's "primary level" heuristic). The original code had
    # three if-branches that all returned "elementary"; consolidated
    # here since the result is invariant under the upper bound.
    if g.startswith(("K-", "TK-", "PK-", "P-")):
        return "elementary"
    # Bare single-grade kindergarten / transitional / pre-K. Same
    # semantics as the K-* prefix path above (elementary level).
    if g in ("K", "TK", "PK", "P"):
        return "elementary"
    if g in ("7-8", "6-8", "5-8", "7", "6-7"):
        return "middle"
    if g in ("9-12", "9-11", "10-12", "9-10"):
        return "high"
    # Generic parse of low-high range
    try:
        lo, hi = (int(x) for x in g.split("-", 1))
        if hi <= 6:
            return "elementary"
        if hi <= 8 and lo >= 6:
            return "middle"
        if lo >= 9:
            return "high"
        if lo >= 6 and hi >= 9:
            # 6-12 / 7-12 — treat as high (a small middle wing is dominated)
            return "high"
        # Multi-band range with lo<6 and hi between 7-8 (e.g. "4-8" —
        # Quantum Academy). The grade-range alone is ambiguous; defer
        # to the school's SOC type when present.
        if hi >= 7 and hi <= 8 and lo < 6:
            soc_l = (soc_type or "").lower()
            if "elementary" in soc_l and "special" not in soc_l:
                return "elementary"
            if "intermediate" in soc_l or "middle" in soc_l:
                return "middle"
            # Default for an ambiguous lower-elementary-to-middle range
            # when SOC doesn't clarify: middle, because the upper bound
            # in middle-school territory typically dominates the
            # school's identity (students attend through 8th grade).
            return "middle"
    except (ValueError, AttributeError):
        pass
    return None


# `_level_from_name_suffix` re-exports the shared
# `name_normalizer.infer_level_from_name` so the combo-EILName
# tiebreaker uses the same suffix table as the CAASPP loader's
# `_infer_level_from_name`. Inference logic lives in
# `name_normalizer` (single source of truth for the suffix mapping).
from src.scoring.schools.name_normalizer import (
    infer_level_from_name as _level_from_name_suffix,  # noqa: F401
)


def _level_from_eilname_then_grades(
    eilname: str | None,
    gs_served: str | None,
    soc_type: str | None = None,
    school_name: str | None = None,
) -> str | None:
    """Prefer CDE's explicit `EILName` field, fall back to grade-range parse.

    EILName ("Educational Instruction Level Name") is CDE's own
    school-level classification, populated for every active school in
    pubschls. It's more reliable than gs_served parsing for edge cases:

    - "Granger Junior High" (gs=7-9) — generic parse maps to "high"
      because hi==9 enters HS territory; EILName="Intermediate/Middle/
      Junior High" correctly says middle.
    - "Quantum Academy" (gs=4-8) — gs_served's 4-8 SOC tiebreak picked
      elementary via the "elementary" SOC type; EILName="Intermediate/
      Middle/Junior High" reflects how CDE actually classifies it.
    - "Santa Margarita Academy" (gs="8" — single-grade) — gs_served's
      explicit dict doesn't carry "8" alone; EILName="Intermediate/
      Middle/Junior High" gives middle.

    For schools with EILName="Elementary-High Combination" (60
    SD-county K-N or 6-12 schools), the EILName is ambiguous — but
    the school NAME often carries an explicit level suffix that
    disambiguates. "Olive Peirce Middle" (gs=6-12) is a real example:
    EILName says combo and gs_served=6-12 maps to "high" by the
    multi-band rule, but the name plainly says it's a middle school.
    `_level_from_name_suffix` extracts this signal when present;
    schools whose name doesn't carry a level marker (Preuss UCSD,
    Altus Schools Coastal, Health Sciences High and Middle College
    — names ending in "UCSD" / "Coastal" / "College") fall through
    to the grade-range heuristic unchanged.

    Adult / Preschool / Ungraded EILName values fall through to
    grade-range parse, which usually yields None — matching the
    "not a K-12 access option" filter that downstream consumers
    already apply.
    """
    eil = (eilname or "").strip()
    if eil == "Elementary":
        return "elementary"
    if eil == "Intermediate/Middle/Junior High":
        return "middle"
    if eil == "High School":
        return "high"
    # "Elementary-High Combination" — try the name suffix first; it
    # disambiguates the "school named X Middle but spans grades 6-12"
    # edge case. None when the name doesn't carry a level marker.
    if eil == "Elementary-High Combination":
        name_level = _level_from_name_suffix(school_name)
        if name_level is not None:
            return name_level
    # "Elementary-High Combination" without a name marker, or
    # "Adult" / "Preschool" / "Ungraded" — defer to gs_served.
    return _level_from_grades(gs_served, soc_type)


def parse_pubschls(
    txt_path: Path = Path(".school_data_cache/pubschls.txt"),
    county: str = "San Diego",
) -> dict[str, dict]:
    """Parse pubschls.txt to {CDS_code: {fields}} for active schools in one county.

    Each record exposes the fields we care about for access-set work:
    school_name, district_name, district_code, cds_code, lat, lon,
    charter (bool), magnet (bool), level ("elementary"|"middle"|"high"),
    gs_served (raw grades-served string).
    """
    out: dict[str, dict] = {}
    with open(txt_path, encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            if (row.get("County") or "").strip() != county:
                continue
            if not _is_active(row):
                continue
            cds = (row.get("CDSCode") or "").strip()
            if not cds or len(cds) < 14:
                continue
            # Skip district-aggregate placeholder rows. Pubschls includes
            # one row per district with CDS ending in "0000000" (the
            # school portion of the CDS is zeroed) and School="No Data".
            # These aren't real schools — they're district-level summary
            # entries. Filtering them at parse time means downstream
            # consumers don't need to defensively check for "No Data".
            school_name = (row.get("School") or "").strip()
            if school_name == "No Data" or cds.endswith("0000000"):
                continue
            try:
                lat = float(row.get("Latitude") or "")
                lon = float(row.get("Longitude") or "")
            except ValueError:
                lat = lon = None
            charter = (row.get("Charter") or "").strip().lower() == "y"
            magnet = (row.get("Magnet") or "").strip().lower() == "y"
            level = _level_from_eilname_then_grades(
                row.get("EILName"),
                row.get("GSserved"),
                row.get("SOCType"),
                school_name,
            )
            district = (row.get("District") or "").strip()
            district_code = row.get("NCESDist") or ""
            # Skip "Elementary" branch of a unified district for HS-level
            # disambiguation by name pattern? Keep raw — caller chooses.
            out[cds] = {
                "cds": cds,
                "ncessch": row.get("NCESSchool") or "",
                "district_code": district_code,
                "school_name": school_name,
                "district_name": district,
                "city": (row.get("City") or "").strip(),
                "zip": (row.get("Zip") or "").strip().split("-")[0],
                "lat": lat,
                "lon": lon,
                "charter": charter,
                "magnet": magnet,
                "level": level,
                "gs_served": (row.get("GSserved") or "").strip(),
                "soc_type": (row.get("SOCType") or "").strip(),
                # C.0 (Φ3) — verified pubschls.txt column names. `doc` is the
                # numeric District-of-Charter code that drives the charter
                # classifier (see classify_charter); `doc_type` is the
                # human-readable label retained for diagnostic columns.
                "doc": (row.get("DOC") or "").strip(),
                "doc_type": (row.get("DOCType") or "").strip(),
                "funding_type": (row.get("FundingType") or "").strip(),
                "eilcode": (row.get("EILCode") or "").strip(),
                "eilname": (row.get("EILName") or "").strip(),
            }
    return out


# Cache-schema version. Mirrors caaspp_loader / acgr_loader / cgr_loader:
# bumped when the parse output's key scheme or per-record field set
# changes so a pre-fix cache is rejected and re-built rather than served
# back with corrupted (out-of-date) records.
#   v1 (implicit, no sentinel) = Φ3 C.0-field record schema, flat
#       dict[cds, record] on disk. Pre-fix record set had None level
#       for 5 schools whose gs_served patterns weren't handled by
#       _level_from_grades ('K', '5-8', '4-8').
#   v2 = wrapped on-disk shape {"_schema_version": 2, "schools":
#       {cds: record}}. load_pubschls unwraps; downstream consumers
#       see the same flat dict[cds, record] as before. Bumped after
#       the level-inference expansion + SOC-aware tiebreak so the
#       newly-classified KIPP Adelante / College Preparatory Middle /
#       La Mesa Arts / Quantum Academy / Creekside ELC records get
#       picked up automatically by stale-cache invalidation.
#   v3 = drop district-aggregate "No Data" placeholder rows at parse
#       time (CDS ending in "0000000", School="No Data"). Affected
#       record count drops by ~47 SD-county entries; consumers no
#       longer need defensive school_name == "No Data" guards.
#   v4 = prefer CDE's explicit `EILName` field over gs_served parsing
#       for level inference. 5 SD schools get more accurate levels:
#       Granger Junior High (gs=7-9 had wrongly resolved to high),
#       Quantum Academy (4-8 had picked elementary via SOC tiebreak),
#       Santa Margarita Academy (single-grade "8" wasn't handled),
#       Empower (gs=3-8 had wrongly resolved to middle), Lemon Grove
#       Early Childhood Education Center (No Data gs_served now gets
#       elementary from EILName). Forces re-parse of v3 caches.
#   v5 = combo-EILName name-suffix tiebreaker. For schools with
#       EILName="Elementary-High Combination" (60 SD-county K-N or
#       6-12 schools), use the school name's level suffix as a
#       tiebreaker before falling through to gs_served. Fixes Olive
#       Peirce Middle (gs=6-12, EILName=combo, gs_served maps to
#       "high" but name plainly says middle — middle is correct).
CACHE_SCHEMA_VERSION = 5


def _cache_has_current_schema(cached: dict) -> bool:
    """Check that the cached JSON matches the loader's current schema.

    Accepts both the wrapped v2 shape (`{"_schema_version": N,
    "schools": {cds: record}}`) and rejects the legacy v1 flat shape
    (no version sentinel — corresponds to the pre-level-inference-fix
    cache). When a v2 wrapper is present its version must equal
    `CACHE_SCHEMA_VERSION`; otherwise we force a re-parse.

    Field-presence check kept as a belt-and-suspenders against a v2
    file whose records somehow lack the Φ3 C.0 fields (e.g., manual
    edit). The newer schema-version check is the load-bearing path
    in practice.
    """
    if not cached:
        return True  # empty parse is degenerate but legal — let it through
    if not isinstance(cached, dict):
        return False
    if cached.get("_schema_version") != CACHE_SCHEMA_VERSION:
        return False
    schools = cached.get("schools")
    if not isinstance(schools, dict) or not schools:
        return False
    sample = next(iter(schools.values()))
    return all(k in sample for k in ("doc", "funding_type", "eilcode", "eilname"))


@lru_cache(maxsize=4)
def load_pubschls(
    txt_path: Path = Path(".school_data_cache/pubschls.txt"),
    cache_path: Path = Path(".school_data_cache/pubschls_parsed.json"),
    county: str = "San Diego",
) -> dict[str, dict]:
    """Load active SD-county schools from pubschls.txt with JSON caching.

    Cache file is a wrapper dict `{"_schema_version": N, "schools":
    {cds: record}}`. Consumers receive the inner `schools` sub-dict
    so their iteration semantics (`for s in pubschls.values()`) are
    unchanged across the wrapping refactor.

    @lru_cache pins the parsed dict in memory for the process lifetime.
    score_house calls this once per listing (via house.py's inference
    path); pre-cache that meant a fresh ~2.6ms JSON-parse per listing.
    maxsize=4 lets tests with different fixture paths coexist.
    """
    if (
        cache_path.exists()
        and txt_path.exists()
        and cache_path.stat().st_mtime >= txt_path.stat().st_mtime
    ):
        with open(cache_path) as f:
            cached = json.load(f)
        if _cache_has_current_schema(cached):
            return cached["schools"]
        logger.info(
            "pubschls cache schema out of date (got %r, expected v%d) — re-parsing %s",
            cached.get("_schema_version") if isinstance(cached, dict) else None,
            CACHE_SCHEMA_VERSION, txt_path,
        )
    if not txt_path.exists() and cache_path.exists():
        # Have cache but no raw file — return cache (best-effort). If the
        # cache is v2-wrapped, unwrap; if it's the legacy flat shape, hand
        # it back as-is so downstream code that depended on the unwrapped
        # dict pre-versioning still works (graceful degradation).
        with open(cache_path) as f:
            data = json.load(f)
        if isinstance(data, dict) and "schools" in data and "_schema_version" in data:
            return data["schools"]
        return data
    if not txt_path.exists():
        raise FileNotFoundError(f"pubschls.txt missing at {txt_path}")
    parsed = parse_pubschls(txt_path, county=county)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(
            {"_schema_version": CACHE_SCHEMA_VERSION, "schools": parsed},
            f,
        )
    logger.info(f"Cached {len(parsed)} active {county} schools to {cache_path}")
    return parsed
