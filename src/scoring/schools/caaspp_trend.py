"""Multi-year CAASPP loader for trend computation.

CDE publishes one CAASPP zip per school-year-end. Schema has shifted
across releases (2022/2023 lack School-Name in the row; 2024 added
School-Name + a different column layout), so the parser detects column
positions by header name rather than by fixed index.

For trend we need *per-school* met-or-above % across N years. Schools
match across years by CDS school code (3rd column / "School Code") —
that's stable when names change.

Trend signal: linear-regression slope across years, mapped to a 0-100
score where 50 = flat. Score = 50 + 5 * slope_per_year (clamped to
[0, 100]), so each +1 percentage point per year above flat adds 5 to
the trend score.
"""

from __future__ import annotations

import io
import json
import logging
import zipfile
from pathlib import Path

logger = logging.getLogger(__name__)

_ALL_STUDENTS = "1"
_ALL_GRADES = "13"
_TEST_ID_ELA = "1"
_TEST_ID_MATH = "2"


# Bump on any per-record shape change in the cache (fields added /
# removed / renamed, avg_pct formula change, year-key encoding change).
# A bump invalidates any cached file lacking this version sentinel so
# the loader re-parses against the current logic. The cache file is
# wrapped {"_schema_version": N, "by_school": <data>} on write and
# unwrapped to the flat by_school dict on read so downstream consumers
# (compute_trend_score / lookup_trend) keep the same iteration shape.
# Without this sentinel — pre-2026-05-19 behavior — a logic change in
# parse_year_zip silently served stale cache records because the only
# freshness check was mtime against the raw zips.
CACHE_SCHEMA_VERSION = 1


def _parse_pct(v: str) -> float | None:
    if not v or v == "*" or v == "":
        return None
    try:
        return float(v)
    except ValueError:
        return None


def parse_year_zip(zip_path: Path) -> dict[str, dict]:
    """Parse a single-year CAASPP zip into {school_code: {ela, math}}.

    Detects column positions from the header so 2022/2023/2024 layouts
    all work. Returns met-or-above % for All Students, All Grades.
    """
    schools: dict[str, dict] = {}
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        if not names:
            return schools
        with zf.open(names[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8", errors="replace") as f:
            header_line = f.readline().rstrip("\n")
            cols = header_line.split("^")
            idx = {c.strip(): i for i, c in enumerate(cols)}
            i_school = idx.get("School Code")
            i_group  = idx.get("Student Group ID")
            i_grade  = idx.get("Grade")
            i_test   = idx.get("Test Id") or idx.get("Test ID")
            i_pct    = idx.get("Percentage Standard Met and Above")
            if any(i is None for i in (i_school, i_group, i_grade, i_test, i_pct)):
                logger.warning(f"unexpected CAASPP header in {zip_path}: missing required cols")
                return schools
            for line in f:
                fields = line.rstrip("\n").split("^")
                if len(fields) <= i_pct:
                    continue
                if fields[i_group] != _ALL_STUDENTS:
                    continue
                if fields[i_grade] != _ALL_GRADES:
                    continue
                code = fields[i_school].strip()
                if not code or code == "0000000":
                    # County / district aggregates have zeroed school code
                    continue
                pct = _parse_pct(fields[i_pct])
                if pct is None:
                    continue
                rec = schools.setdefault(code, {"school_code": code, "ela_pct": None, "math_pct": None})
                test = fields[i_test]
                if test == _TEST_ID_ELA:
                    rec["ela_pct"] = pct
                elif test == _TEST_ID_MATH:
                    rec["math_pct"] = pct
    return schools


def load_caaspp_multi_year(
    years: tuple[int, ...] = (2022, 2023, 2024),
    cache_path: Path = Path(".school_data_cache/caaspp_multi_year.json"),
) -> dict[str, dict[str, dict]]:
    """Load CAASPP data for multiple years.

    Returns:
        {school_code: {year_str: {ela_pct, math_pct, avg_pct}}}
        where avg_pct = (ela + math) / 2 when both present (else
        whichever is present). Year keys are strings (not ints)
        because the cache round-trips through JSON, which can't
        serialize int dict keys; `compute_trend_score` handles the
        string→int parse on lookup.
    """
    # Check cache freshness against all source zips
    zip_paths = [Path(f".school_data_cache/sb_ca{y}_all_37_csv_v1.zip") for y in years]
    missing = [p for p in zip_paths if not p.exists()]
    if missing and not cache_path.exists():
        raise FileNotFoundError(
            f"CAASPP multi-year zips missing: {missing}. "
            f"Drop them in .school_data_cache/ to enable trend."
        )
    needs_rebuild = not cache_path.exists()
    if cache_path.exists():
        cache_mtime = cache_path.stat().st_mtime
        if any(p.exists() and p.stat().st_mtime > cache_mtime for p in zip_paths):
            needs_rebuild = True
    if not needs_rebuild:
        with open(cache_path) as f:
            cached = json.load(f)
        # Schema-version gate: a cache file lacking the current sentinel
        # is from a pre-versioning build or an older parser format; in
        # either case the records may not match what current consumers
        # expect, so re-parse rather than silently serve back. Honors
        # the same pattern as caaspp_loader / acgr_loader / cgr_loader.
        if isinstance(cached, dict) and cached.get("_schema_version") == CACHE_SCHEMA_VERSION:
            return cached["by_school"]
        logger.info(
            "CAASPP multi-year cache schema=%s != current %s; re-parsing",
            cached.get("_schema_version") if isinstance(cached, dict) else "legacy",
            CACHE_SCHEMA_VERSION,
        )

    by_school: dict[str, dict[int, dict]] = {}
    for year, zp in zip(years, zip_paths):
        if not zp.exists():
            logger.warning(f"missing CAASPP year {year} zip ({zp}) — skipping")
            continue
        logger.info(f"parsing CAASPP year {year} from {zp}")
        year_data = parse_year_zip(zp)
        for code, rec in year_data.items():
            ela = rec.get("ela_pct")
            math = rec.get("math_pct")
            if ela is None and math is None:
                continue
            if ela is not None and math is not None:
                avg = (ela + math) / 2.0
            else:
                avg = ela if ela is not None else math
            by_school.setdefault(code, {})[str(year)] = {
                "ela_pct": ela,
                "math_pct": math,
                "avg_pct": avg,
            }
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with open(cache_path, "w") as f:
        json.dump(
            {"_schema_version": CACHE_SCHEMA_VERSION, "by_school": by_school},
            f,
        )
    logger.info(f"cached multi-year CAASPP: {len(by_school)} schools")
    return by_school


def compute_trend_score(per_year: dict[str, dict]) -> float | None:
    """Compute a 0-100 trend score from per-year met-or-above %.

    Uses ordinary least squares of avg_pct vs year. The slope is in
    "percentage points per year". 50 = flat; +1 pp/yr → 55; -1 pp/yr → 45;
    +5 pp/yr → 75; -5 pp/yr → 25. Clamped to [0, 100].

    Returns None when fewer than 2 years are present.
    """
    points: list[tuple[int, float]] = []
    for year_str, rec in per_year.items():
        avg = rec.get("avg_pct")
        if avg is None:
            continue
        try:
            year = int(year_str)
        except ValueError:
            continue
        points.append((year, avg))
    if len(points) < 2:
        return None
    points.sort()
    n = len(points)
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(p[1] for p in points) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in points)
    den = sum((x - mean_x) ** 2 for x, y in points)
    if den == 0:
        return 50.0
    slope = num / den
    score = 50.0 + 5.0 * slope
    return max(0.0, min(100.0, score))


def lookup_trend(
    multi: dict[str, dict[str, dict]],
    school_code: str | None,
) -> float | None:
    """Return the trend score for a school by CDS school code."""
    if not school_code:
        return None
    rec = multi.get(school_code) or multi.get(school_code.strip())
    if not rec:
        return None
    return compute_trend_score(rec)
