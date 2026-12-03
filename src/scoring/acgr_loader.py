"""Load California Adjusted Cohort Graduation Rate (ACGR) data.

ACGR is the canonical high-school outcome dataset from CDE. Two signals
matter for our scoring:

- Regular HS Diploma Graduate Rate (the "graduation rate" most people mean)
- Met UC/CSU Grad Req's Rate (a.k.a. A-G completion rate — % of cohort
  graduates who completed the UC/CSU prerequisite course sequence).
  This is the strongest free college-readiness signal CDE still
  publishes after they discontinued the SAT and AP reports in 2022.

Source: https://www3.cde.ca.gov/demo-downloads/acgr/acgr{YY}.txt
Format: tab-delimited, ~16 MB, school + district + county + state rows.
We retain school-level (AggregateLevel=S) + district-level (D)
Total-All (ReportingCategory=TA) rows; district aggregates serve as
the fallback when `lookup_school_acgr` can't find a school by name
(`quality.py:181-194` looks up the district via CAASPP school_code →
first 7 digits CDS code). County + state rows are dropped.

**Same-name collision handling.** ACGR carries only HS-level rows, so
the cross-level corruption pattern from `caaspp_loader` doesn't apply.
But two distinct HS in SD county DO share a normalized name today:
"San Pasqual Academy" (T4 SDCOE-charter, code 0115998) and "San
Pasqual High" (T2 EUHSD-charter, code 3730058) both normalize to
"san pasqual". The pre-fix loader keyed by normalized name alone,
silently overwriting one school's grad / A-G rates with the other's
depending on file iteration order. The fix mirrors caaspp_loader:
the first-encountered school keeps the bare normalized key;
subsequent same-name schools get a school-code-suffixed key
(`"san pasqual::code-0115998"`). `lookup_school_acgr` accepts an
optional `school_code` hint and tries the code-suffixed key first,
falling back to bare-name. Callers without a code (legacy callers)
still get a self-consistent record, but it may be either school.

Same caching pattern as caaspp_loader: parses to a JSON file and skips
re-parsing on subsequent runs.
"""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from src.scoring.schools.name_normalizer import normalize_school_name

logger = logging.getLogger(__name__)

# ACGR columns we care about (matching the file's header names).
_C_AGG_LEVEL = "AggregateLevel"
_C_COUNTY_CODE = "CountyCode"
_C_SCHOOL_CODE = "SchoolCode"
_C_DISTRICT_CODE = "DistrictCode"
_C_SCHOOL_NAME = "SchoolName"
_C_DISTRICT_NAME = "DistrictName"
_C_REPORTING = "ReportingCategory"
_C_COHORT_N = "CohortStudents"
_C_GRAD_RATE = "Regular HS Diploma Graduates (Rate)"
_C_UC_CSU_RATE = "Met UC/CSU Grad Req's (Rate)"

_REPORTING_TOTAL_ALL = "TA"
_AGG_SCHOOL = "S"
_AGG_DISTRICT = "D"
_SAN_DIEGO_COUNTY = "37"

# Cache-schema version. Mirrors caaspp_loader / cgr_loader: bumped when
# the parse output's key scheme changes so a pre-fix cache is rejected
# and re-built rather than served back with corrupted (overwritten)
# same-name school records.
#   v1 (implicit) = legacy keyed by normalized name only; "San Pasqual
#                   Academy" silently overwrote (or was overwritten by)
#                   "San Pasqual High".
#   v2 = code-suffixed collision keys + school_code field preserved on
#        every record. Stored under the `_schema_version` sentinel key
#        in the cached dict.
CACHE_SCHEMA_VERSION = 2


def _parse_pct(value: str) -> float | None:
    """ACGR uses '*' for masked small-N cells and bare numbers otherwise."""
    if not value or value == "*":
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


def parse_acgr_file(
    path: Path,
    county_code: str = _SAN_DIEGO_COUNTY,
) -> dict:
    """Parse ACGR file, returning:
        {
            "schools": {normalized_name: {grad_rate, ag_rate, cohort_n,
                                          district_code, school_name}},
            "districts": {district_code: {grad_rate, ag_rate, cohort_n,
                                          district_name}}
        }
    `districts` is the cohort-weighted average across all the district's
    schools, used as a fallback when an individual school isn't found.
    """
    schools: dict[str, dict] = {}
    # Build district aggregates from the district-level rows directly
    # (the file already includes them — preferable to recomputing from
    # potentially partial school-level data).
    districts: dict[str, dict] = {}

    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            if row.get(_C_COUNTY_CODE) != county_code:
                continue
            if row.get(_C_REPORTING) != _REPORTING_TOTAL_ALL:
                continue
            agg = row.get(_C_AGG_LEVEL)
            if agg == _AGG_SCHOOL:
                name = (row.get(_C_SCHOOL_NAME) or "").strip()
                if not name:
                    continue
                school_code = row.get(_C_SCHOOL_CODE, "")
                norm = normalize_school_name(name)
                key = norm
                existing = schools.get(norm)
                if existing is not None and existing.get("school_code") != school_code:
                    # Same-norm collision (e.g., "San Pasqual Academy" and
                    # "San Pasqual High" — two distinct SD-county HS that
                    # collide on "san pasqual"). Use a code-suffix key so
                    # both schools' records survive intact. lookup_school_acgr
                    # accepts an optional school_code hint to read them back.
                    key = f"{norm}::code-{school_code}"
                schools[key] = {
                    "school_name": name,
                    "school_code": school_code,
                    "district_code": row.get(_C_DISTRICT_CODE, ""),
                    "cohort_n": _parse_int(row.get(_C_COHORT_N, "")),
                    "grad_rate": _parse_pct(row.get(_C_GRAD_RATE, "")),
                    "ag_rate": _parse_pct(row.get(_C_UC_CSU_RATE, "")),
                }
            elif agg == _AGG_DISTRICT:
                district_code = row.get(_C_DISTRICT_CODE, "")
                if not district_code:
                    continue
                districts[district_code] = {
                    "district_name": (row.get(_C_DISTRICT_NAME) or "").strip(),
                    "cohort_n": _parse_int(row.get(_C_COHORT_N, "")),
                    "grad_rate": _parse_pct(row.get(_C_GRAD_RATE, "")),
                    "ag_rate": _parse_pct(row.get(_C_UC_CSU_RATE, "")),
                }

    return {
        "_schema_version": CACHE_SCHEMA_VERSION,
        "schools": schools,
        "districts": districts,
    }


def load_acgr(
    txt_path: Path = Path(".school_data_cache/acgr24.txt"),
    cache_path: Path = Path(".school_data_cache/acgr_parsed.json"),
    county_code: str = _SAN_DIEGO_COUNTY,
) -> dict:
    """Load parsed ACGR data with JSON caching.

    Returns the parse_acgr_file() shape. Raises FileNotFoundError when
    neither the raw zip nor the cache exists.
    """
    if not txt_path.exists() and not cache_path.exists():
        raise FileNotFoundError(
            f"ACGR data missing: neither {txt_path} nor {cache_path}"
        )
    if (
        cache_path.exists()
        and txt_path.exists()
        and cache_path.stat().st_mtime >= txt_path.stat().st_mtime
    ):
        with open(cache_path) as f:
            cached = json.load(f)
        if cached.get("_schema_version") == CACHE_SCHEMA_VERSION:
            logger.debug(f"Loading ACGR from cache: {cache_path}")
            return cached
        logger.info(
            "ACGR cache schema=%s != current %s; re-parsing %s",
            cached.get("_schema_version"), CACHE_SCHEMA_VERSION, txt_path,
        )
    if not txt_path.exists():
        # Have cache but no raw file — return cache without freshness check.
        # The schema sentinel is still honored: a stale-format cache
        # served alone (no raw file to re-parse from) is the operator's
        # responsibility to refresh, but at least the cached records'
        # `school_code` field stays accessible to consumers.
        with open(cache_path) as f:
            return json.load(f)
    logger.info(f"Parsing ACGR {txt_path} (slow path)")
    parsed = parse_acgr_file(txt_path, county_code=county_code)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(parsed, f)
    logger.info(
        f"Cached ACGR: {len(parsed['schools'])} schools + "
        f"{len(parsed['districts'])} districts"
    )
    return parsed


def lookup_school_acgr(
    acgr: dict,
    school_name: str,
    *,
    school_code: str | None = None,
) -> dict | None:
    """Look up a school's ACGR record by name.

    Args:
        acgr: parsed ACGR dict from `load_acgr`.
        school_name: school name in any common form. Normalized via
            the shared `name_normalizer.normalize_school_name`.
        school_code: optional 7-digit CDS school code. When supplied,
            the lookup tries the code-suffixed key first — the
            disambiguator that distinguishes "San Pasqual Academy"
            (code 0115998) from "San Pasqual High" (code 3730058),
            which share normalized name "san pasqual". When the code
            is supplied but no matching record exists, return None
            instead of falling through to the bare-norm record (the
            phantom-attribution guard that lookup_school_cgr already
            had — this keeps the three loaders' code-strict semantics
            aligned).

    Returns:
        The matching record dict, or None when not found.
    """
    schools = acgr.get("schools", {})
    norm = normalize_school_name(school_name)
    if school_code:
        direct = schools.get(f"{norm}::code-{school_code}")
        if direct is not None:
            return direct
        # The bare-norm record might be THIS school (the first
        # encountered during parse held the unsuffixed key). Match
        # against its school_code to confirm before returning.
        bare = schools.get(norm)
        if bare is not None:
            target = school_code.lstrip("0") or "0"
            bare_code = (bare.get("school_code") or "").lstrip("0") or "0"
            if bare_code == target:
                return bare
        # Code-only sweep, in case a parsed record landed under a
        # different normalized name (e.g., focus_list canonical form
        # differs from ACGR's exact spelling).
        target = school_code.lstrip("0") or "0"
        for rec in schools.values():
            rec_code = (rec.get("school_code") or "").lstrip("0") or "0"
            if rec_code == target:
                return rec
        return None
    return schools.get(norm)


def lookup_district_acgr(acgr: dict, district_code: str) -> dict | None:
    """Look up a district's ACGR aggregate by CDE district code."""
    return acgr.get("districts", {}).get(district_code)
