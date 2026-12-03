"""Load California College-Going Rate (CGR) data — the ceiling signal.

CDE publishes per-school 12-month CGR (% of high-school completers
enrolled in college within 12 months of graduation), broken down by
destination type: UC, CSU, CCC, in-state private (2- and 4-year),
out-of-state 4-year, out-of-state 2-year.

For our ceiling score we care about **4-year-college rate** — the
strongest single signal that distinguishes between schools whose
graduates pursue rigorous degree paths vs schools whose graduates
default to community college (which has its own value but is a
different outcome). UC, CSU, in-state private 4yr, and out-of-state
4yr are summed; CCC and out-of-state 2yr are excluded.

Source: https://www3.cde.ca.gov/demo-downloads/cgr/cgr12mo23.txt
Tab-delimited, ~52 MB, includes state/county/district/school rows.
Retain school-level + district-level Total-All / Year-end-Adjusted-
Graduates rows; district rows serve as the fallback when an
individual school isn't found by name in `lookup_school_cgr` (via
CAASPP `school_code` → first 7 digits district CDS code).

Caching mirrors caaspp_loader / acgr_loader, including the
`CACHE_SCHEMA_VERSION` sentinel — bumped when the parse output's
shape (keys / key normalization / field set) changes, so a cache
from an earlier loader version is rejected and re-built rather
than served back with stale keys.
"""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from src.scoring.schools.name_normalizer import normalize_school_name

logger = logging.getLogger(__name__)

# Cache-schema version. Bumped when the parse output's shape or key
# normalization changes so a stale cache is auto-invalidated.
#   v1 = legacy cgr-local _normalize_name (stripped " - Campus..." +
#        more aggressive suffix list, including " hs"/" ms"/" es").
#   v2 = unified with `name_normalizer.normalize_school_name` so
#        cross-source lookups (CAASPP/ACGR/CGR/pubschls/focus_list)
#        all collide on the same key.
CACHE_SCHEMA_VERSION = 2

# Columns we use (matching the file's header).
_C_ACADEMIC_YEAR = "AcademicYear"
_C_AGG_LEVEL = "AggregateLevel"
_C_COUNTY_CODE = "CountyCode"
_C_DISTRICT_CODE = "DistrictCode"
_C_SCHOOL_CODE = "SchoolCode"
_C_SCHOOL_NAME = "SchoolName"
_C_DISTRICT_NAME = "DistrictName"
_C_CHARTER = "CharterSchool"
_C_REPORTING = "ReportingCategory"
_C_COMPLETER_TYPE = "CompleterType"

_C_COMPLETERS = "High School Completers"
_C_TOTAL_ENROLLED = "Enrolled In College - Total (12 Months)"
_C_TOTAL_RATE = "College Going Rate - Total (12 Months)"
_C_UC = "Enrolled UC (12 Months)"
_C_CSU = "Enrolled CSU (12 Months)"
_C_CCC = "Enrolled CCC (12 Months)"
_C_INSTATE_PRIVATE = "Enrolled In-State Private (2 and 4 Year) (12 Months)"
_C_OUTOFSTATE_4YR = "Enrolled Out-of-State 4-Year College (Public/Private) (12 Months)"
_C_OUTOFSTATE_2YR = "Enrolled Out-of-State 2-Year College (Public/Private) (12 Months)"
_C_NOT_ENROLLED = "Not Enrolled In College (12 Months)"

# AggregateLevel codes
_AGG_SCHOOL = "S"
_AGG_DISTRICT = "D"
# ReportingCategory: TA = Total All (race/gender/program collapsed)
_REPORTING_TOTAL_ALL = "TA"
# CompleterType: AGY = Year-end Adjusted Graduates (the regular graduating
# class — what we want for "college outcomes for kids who finish here").
# AGN = non-graduates, TA = both combined.
_COMPLETER_REGULAR = "AGY"

_SAN_DIEGO_COUNTY = "37"


# Name normalization is delegated to the shared `name_normalizer`. The
# legacy local helper had additional " - Campus..." splitting + an
# expanded suffix list (" hs", " ms", " es", " junior high"), but those
# tokens never appear in the SD-county CGR file or in any focus-list /
# pubschls / SABS name we look up. The shared normalizer's stripping
# of " elementary school" / " middle school" / " high school" / " high"
# / " middle" / " elementary" / " academy" / " school" is what every
# other loader uses, so unifying here removes cross-source key drift.


def _parse_int(v: str) -> int | None:
    if not v or v == "*":
        return None
    try:
        return int(v)
    except ValueError:
        return None


def _parse_pct(v: str) -> float | None:
    if not v or v == "*":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def parse_cgr_file(path: Path, county_code: str = _SAN_DIEGO_COUNTY) -> dict:
    """Parse the CGR file into per-school + per-district records.

    Returns:
        {
            "schools": {normalized_name: {school_name, school_code,
                                           district_code, completers,
                                           total_rate, four_year_rate,
                                           uc_csu_rate, uc_rate, csu_rate,
                                           ccc_rate}},
            "districts": {district_code: {...same shape, aggregated...}}
        }
    All rates are 0-100. Missing → None.
    """
    schools: dict[str, dict] = {}
    districts: dict[str, dict] = {}

    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            if row.get(_C_COUNTY_CODE) != county_code:
                continue
            if row.get(_C_REPORTING) != _REPORTING_TOTAL_ALL:
                continue
            if row.get(_C_COMPLETER_TYPE) != _COMPLETER_REGULAR:
                continue
            agg = row.get(_C_AGG_LEVEL)
            if agg not in (_AGG_SCHOOL, _AGG_DISTRICT):
                continue

            completers = _parse_int(row.get(_C_COMPLETERS, ""))
            if not completers or completers < 10:
                # Small-N rows are unreliable; CDE often masks them too.
                continue

            uc = _parse_int(row.get(_C_UC, "")) or 0
            csu = _parse_int(row.get(_C_CSU, "")) or 0
            ccc = _parse_int(row.get(_C_CCC, "")) or 0
            insp = _parse_int(row.get(_C_INSTATE_PRIVATE, "")) or 0
            oos4 = _parse_int(row.get(_C_OUTOFSTATE_4YR, "")) or 0
            oos2 = _parse_int(row.get(_C_OUTOFSTATE_2YR, "")) or 0
            total_rate = _parse_pct(row.get(_C_TOTAL_RATE, ""))

            # 4-year enrollment = UC + CSU + in-state private + out-of-state 4yr
            # (In-state private "2 and 4 year" is mostly 4-year — Loyola/USC/
            # Stanford/etc. The mix-up is small enough to keep as-is.)
            four_year_count = uc + csu + insp + oos4
            four_year_rate = 100.0 * four_year_count / completers if completers else None
            uc_csu_rate = 100.0 * (uc + csu) / completers if completers else None
            uc_rate = 100.0 * uc / completers if completers else None
            csu_rate = 100.0 * csu / completers if completers else None
            ccc_rate = 100.0 * ccc / completers if completers else None

            rec = {
                "school_name": (row.get(_C_SCHOOL_NAME) or "").strip(),
                "district_name": (row.get(_C_DISTRICT_NAME) or "").strip(),
                "school_code": row.get(_C_SCHOOL_CODE, ""),
                "district_code": row.get(_C_DISTRICT_CODE, ""),
                "completers": completers,
                "total_rate": total_rate,
                "four_year_rate": four_year_rate,
                "uc_csu_rate": uc_csu_rate,
                "uc_rate": uc_rate,
                "csu_rate": csu_rate,
                "ccc_rate": ccc_rate,
                "academic_year": row.get(_C_ACADEMIC_YEAR, ""),
            }

            if agg == _AGG_SCHOOL:
                name = rec["school_name"]
                if name:
                    schools[normalize_school_name(name)] = rec
            elif agg == _AGG_DISTRICT:
                code = rec["district_code"]
                if code:
                    districts[code] = rec

    return {
        "_schema_version": CACHE_SCHEMA_VERSION,
        "schools": schools,
        "districts": districts,
    }


def _cache_has_current_schema(cached: dict) -> bool:
    """True if the cached parse matches `CACHE_SCHEMA_VERSION`.

    A cache written by an earlier loader (pre-v2: keys produced by the
    cgr-local `_normalize_name`) returns False and triggers re-parse.
    Caches without the `_schema_version` sentinel are treated as v1
    legacy and rejected.
    """
    return cached.get("_schema_version") == CACHE_SCHEMA_VERSION


def load_cgr(
    txt_path: Path = Path(".school_data_cache/cgr12mo23.txt"),
    cache_path: Path = Path(".school_data_cache/cgr12mo23_parsed.json"),
    county_code: str = _SAN_DIEGO_COUNTY,
) -> dict:
    """Load parsed CGR data, JSON-cached.

    Cache invalidation: stale-by-mtime OR stale-by-schema-version
    triggers a re-parse. A cache without `_schema_version` is treated
    as the pre-v2 legacy format (cgr-local normalizer keys) and
    rejected.
    """
    if not txt_path.exists() and not cache_path.exists():
        raise FileNotFoundError(
            f"CGR data missing: neither {txt_path} nor {cache_path}"
        )
    if (
        cache_path.exists()
        and txt_path.exists()
        and cache_path.stat().st_mtime >= txt_path.stat().st_mtime
    ):
        with open(cache_path) as f:
            cached = json.load(f)
        if _cache_has_current_schema(cached):
            logger.debug(f"Loading CGR from cache: {cache_path}")
            return cached
        logger.info(
            "CGR cache schema out of date (got %r, expected v%d) — re-parsing %s",
            cached.get("_schema_version"), CACHE_SCHEMA_VERSION, txt_path,
        )
    if not txt_path.exists():
        # Have cache but no raw file — return cache even if schema is
        # old (graceful degradation, matching acgr_loader/caaspp_loader).
        with open(cache_path) as f:
            return json.load(f)
    logger.info(f"Parsing CGR {txt_path} (slow path)")
    parsed = parse_cgr_file(txt_path, county_code=county_code)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(parsed, f)
    logger.info(
        f"Cached CGR: {len(parsed['schools'])} schools + "
        f"{len(parsed['districts'])} districts"
    )
    return parsed


def lookup_school_cgr(
    cgr: dict,
    school_name: str,
    *,
    school_code: str | None = None,
) -> dict | None:
    """Look up a school's CGR record by name.

    Args:
        cgr: parsed CGR dict from `load_cgr`.
        school_name: school name in any common form.
        school_code: optional 7-digit CDS school code. When supplied,
            two protections fire:
            1. Phantom-attribution guard: if the bare-name record
               exists but its school_code differs from the caller's,
               return None instead of mis-attributing the other
               school's college-going stats (e.g., "San Pasqual
               Academy" name-lookup would otherwise return the "San
               Pasqual High" record via the shared normalizer's
               "san pasqual" key collapse).
            2. Code-only sweep fallback: when the bare-name lookup
               returns None but the school exists in CGR under a
               DIFFERENT name (rename drift — 3 Altus campuses in SD
               county are recorded in CGR under their pre-org-merger
               names like "Sweetwater Secondary" / "Grossmont
               Secondary" / "Charter School of San Diego", but
               pubschls has renamed them to "Altus Schools X"). The
               sweep finds the record by school_code regardless of
               the stored name.

    Returns:
        The matching record dict, or None when not found.
    """
    schools = cgr.get("schools", {})
    norm = normalize_school_name(school_name)
    rec = schools.get(norm)
    if rec is None and school_code:
        # Code-only sweep — handles the rename-drift case where the
        # school exists in CGR under a different name.
        target = school_code.lstrip("0") or "0"
        for v in schools.values():
            rec_code = (v.get("school_code") or "").lstrip("0") or "0"
            if rec_code == target:
                return v
        return None
    if rec is None:
        return None
    if school_code and rec.get("school_code") != school_code:
        # Caller knows the school_code and the bare-key record points
        # at a different school. Don't return data for the wrong school.
        # Fall through to code-only sweep so the right record is
        # returned when CGR carries the same school under a different
        # name elsewhere.
        target = school_code.lstrip("0") or "0"
        for v in schools.values():
            rec_code = (v.get("school_code") or "").lstrip("0") or "0"
            if rec_code == target:
                return v
        return None
    return rec


def lookup_district_cgr(cgr: dict, district_code: str) -> dict | None:
    return cgr.get("districts", {}).get(district_code)
