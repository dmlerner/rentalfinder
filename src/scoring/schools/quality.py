"""Per-school academic-outcomes quality score.

Composes available CDE signals into per-school floor/ceiling/trend
components and a single 0-100 quality score. Floor and ceiling are
exposed separately so the sheet can surface both — "is the average kid
safe here?" (floor) vs "can a high-achieving kid go far?" (ceiling).

Signals consumed (any subset; missing signals re-normalize their weight
to the others):

  Floor (do typical students hit a baseline?)
    - CAASPP ELA % met-or-above
    - CAASPP Math % met-or-above
    - ACGR regular-HS-diploma graduation rate (HS only)
    - ACGR A-G / UC-CSU completion rate (HS only)

  Ceiling (how high can high-achievers go?)
    - HS: 4-yr college enrollment rate (UC + CSU + in-state private +
      out-of-state 4yr) — shipped via cgr_loader
    - HS: UC + CSU enrollment rate — shipped via cgr_loader
    - ES: CAASPP "Standard Exceeded" top-quartile % — shipped via
      caaspp_loader.top_quartile_score (Φ17 / F.3)
    - MS: 8th-grade Algebra placement rate — future (Φ12 / F.2,
      blocked on CDE Course Enrollment loader)
    - HS: AP course count / enrollment rate — future (Φ12 / F.1,
      blocked on CDE-AP availability post-2022 discontinuation)

  Trend (3-year direction)
    - CAASPP ELA + Math slope, 2022/2023/2024 — shipped via
      caaspp_trend.lookup_trend

Levels without a ceiling signal (MS today, ES outside Φ17 coverage)
fall through to floor-only composite via the `_blend` re-normalization.
The interface + column shape on `SchoolQuality` is the stable contract
that the Φ1 / I.4 sheet-column wiring depends on.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, asdict
from typing import Literal

from src.scoring.acgr_loader import lookup_district_acgr, lookup_school_acgr
from src.scoring.caaspp_loader import (
    lookup_school,
    proficiency_score,
    top_quartile_score,
)
from src.scoring.schools.caaspp_trend import lookup_trend
from src.scoring.schools.cgr_loader import (
    lookup_district_cgr,
    lookup_school_cgr,
)

logger = logging.getLogger(__name__)

Level = Literal["elementary", "middle", "high"]


@dataclass(frozen=True)
class SchoolQuality:
    """Per-school quality scoring components, all in 0-100 (None = no signal).

    `composite` is the headline number. Floor and ceiling are exposed
    so the sheet can show both columns — they are not redundant.
    """

    school_name: str
    level: Level
    floor: float | None         # 0-100; baseline-attainment composite
    ceiling: float | None       # 0-100; top-end-attainment composite (often None today)
    trend: float | None         # 0-100; 50 = flat, >50 = improving (often None today)
    composite: float | None     # 0-100; headline score (weighted blend of above)

    # Diagnostic detail (so the sheet can show *why* a score is what it is)
    caaspp_ela_pct: float | None = None
    caaspp_math_pct: float | None = None
    caaspp_top_quartile_pct: float | None = None  # Φ17 / F.3 — elem ceiling signal
    grad_rate: float | None = None
    ag_rate: float | None = None
    college_going_rate: float | None = None       # 12-mo total CGR
    four_year_college_rate: float | None = None   # UC+CSU+private+OOS-4yr
    uc_csu_rate: float | None = None              # UC + CSU
    n_signals: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# Floor weights: when present, blended with these. Missing signals
# re-normalize the remaining weights. Floor for non-HS is just
# CAASPP (the only K-8 signal CDE publishes broadly).
_FLOOR_HS_WEIGHTS = {
    "caaspp": 0.40,    # CAASPP 11th grade, ELA + Math averaged
    "ag_rate": 0.45,   # A-G / UC-CSU — strongest college-readiness floor signal
    "grad_rate": 0.15, # graduation rate — true floor measure
}
_FLOOR_NONHS_WEIGHTS = {"caaspp": 1.0}

# Ceiling weights (HS only): 4-year-college rate dominates because it's
# the single best academic-trajectory signal among CDE-published metrics.
# UC+CSU rate is a more selective subset; we still weight it because
# UC+CSU is the canonical "competitive 4-year admit" benchmark in CA.
_CEILING_HS_WEIGHTS = {
    "four_year_rate": 0.70,
    "uc_csu_rate": 0.30,
}

# Φ17 / F.3 — Elementary ceiling is the CAASPP "Standard Exceeded" %
# averaged across ELA + Math. This is the share of students operating
# above proficient — i.e., the top-quartile rate. It is the **only**
# elementary ceiling signal CDE publishes broadly; AP / college-going
# don't exist at the elementary level. Single-input blend so the weight
# is trivially 1.0, but kept as a dict for symmetry with HS.
_CEILING_ES_WEIGHTS = {
    "top_quartile": 1.0,
}

# Composite weights. When ceiling is unavailable (no signal at this
# level / missing data), floor takes all the weight. ES and HS get the
# weighted blend; MS still falls through to floor-only until 8th-grade
# Algebra placement lands (workstream F.2 / Φ12).
_COMPOSITE_WEIGHTS_FLOOR_ONLY = {"floor": 1.0}
_COMPOSITE_WEIGHTS_HS = {"floor": 0.55, "ceiling": 0.35, "trend": 0.10}
_COMPOSITE_WEIGHTS_ES = {"floor": 0.55, "ceiling": 0.35, "trend": 0.10}


def _blend(values: dict[str, float | None], weights: dict[str, float]) -> float | None:
    """Combine values in [0, 100] using weights, re-normalizing for missing keys."""
    total_w = 0.0
    weighted = 0.0
    for k, w in weights.items():
        v = values.get(k)
        if v is None:
            continue
        weighted += w * v
        total_w += w
    if total_w <= 0:
        return None
    return weighted / total_w


def score_school(
    school_name: str,
    level: Level,
    *,
    caaspp: dict | None,
    acgr: dict | None,
    cgr: dict | None = None,
    caaspp_trend: dict | None = None,
    school_code: str | None = None,
) -> SchoolQuality:
    """Score a single school by name using CDE signals.

    Args:
        school_name: full name (e.g., "Del Norte High School" or
            "Del Norte High" — both work; loaders normalize).
        level: "elementary" | "middle" | "high".
        caaspp: parsed CAASPP dict from caaspp_loader.load_caaspp().
        acgr: parsed ACGR dict from acgr_loader.load_acgr() (HS only).
        cgr: parsed CGR dict from cgr_loader.load_cgr() (HS only).
        school_code: optional 7-digit CDS-suffix (the CAASPP/ACGR/CGR
            `school_code` field). When provided, disambiguates
            same-name schools across districts — the 4 SD-county
            "Central Elementary" schools, "Johnson Elementary" pair,
            "Montgomery Middle" pair, San Pasqual Academy vs High,
            etc. Without the hint, name-based lookup returns whichever
            record was parsed first under the bare normalized key,
            which silently misattributes CAASPP/ACGR/CGR data to the
            other same-name schools. Callers with a CDS-coded record
            (boundary inference, access_set's AccessOption, pubschls)
            should always pass `cds[-7:]`.

    Returns:
        SchoolQuality dataclass with floor/ceiling/trend/composite, plus
        diagnostic per-signal values.
    """
    ela = math = grad = ag = None
    college_going = four_year = uc_csu = None
    top_quartile: float | None = None
    n_signals = 0

    # CAASPP lookup runs first (when available) at every level. The
    # returned record's `school_code` field is the disambiguator that
    # downstream ACGR / CGR lookups pass through to avoid same-norm
    # phantom-attribution. Done once, reused across all three lookups.
    caaspp_rec = (
        lookup_school(caaspp, school_name, level=level, school_code=school_code)
        if caaspp is not None
        else None
    )
    # Prefer the caller-supplied code when present (authoritative for
    # cross-district disambiguation); otherwise fall back to the
    # lookup's resolved code. Both are 7-digit CDS suffixes.
    caaspp_code = (
        school_code
        if school_code
        else (caaspp_rec.get("school_code") if caaspp_rec else None)
    )

    if caaspp_rec is not None:
        ela = caaspp_rec.get("ela_pct")
        math = caaspp_rec.get("math_pct")
        if ela is not None: n_signals += 1
        if math is not None: n_signals += 1
        # Φ17 / F.3 — top-quartile (Standard Exceeded %) drives the
        # elementary ceiling signal. Computed even on non-ES levels
        # so the diagnostic column is populated everywhere CAASPP
        # has data, but only consumed into the ES ceiling blend.
        top_quartile = top_quartile_score(caaspp_rec)
        if top_quartile is not None and level == "elementary":
            n_signals += 1

    if level == "high" and acgr is not None:
        # Pass the CAASPP school_code (when available) so the ACGR
        # disambiguator picks the right school for same-name collision
        # pairs — currently just "San Pasqual Academy" (0115998) vs
        # "San Pasqual High" (3730058) in SD county. Without the code
        # hint, both names resolve to whichever record was first under
        # the bare "san pasqual" key, which is insertion-order
        # dependent and may attribute the wrong grad/A-G rates.
        rec = lookup_school_acgr(acgr, school_name, school_code=caaspp_code)
        if rec is None and caaspp_code and len(caaspp_code) >= 7:
            # District-fallback path: CAASPP record carries CDS school code;
            # first 7 digits are the district code which keys ACGR districts.
            rec = lookup_district_acgr(acgr, caaspp_code[:7])
        if rec is not None:
            grad = rec.get("grad_rate")
            ag = rec.get("ag_rate")
            if grad is not None: n_signals += 1
            if ag is not None: n_signals += 1

    if level == "high" and cgr is not None:
        # Same code-hint pattern as the ACGR lookup. Guards against
        # phantom-attribution where the normalizer collapses a
        # non-CGR school name (e.g., "San Pasqual Academy") onto a
        # different school's CGR key ("san pasqual" → San Pasqual
        # High). The code hint short-circuits that mis-attribution.
        rec = lookup_school_cgr(cgr, school_name, school_code=caaspp_code)
        if rec is None and caaspp_code and len(caaspp_code) >= 7:
            # District fallback via CAASPP school_code first 7 digits.
            rec = lookup_district_cgr(cgr, caaspp_code[:7])
        if rec is not None:
            college_going = rec.get("total_rate")
            four_year = rec.get("four_year_rate")
            uc_csu = rec.get("uc_csu_rate")
            if four_year is not None: n_signals += 1
            if uc_csu is not None: n_signals += 1

    # Floor composite
    caaspp_avg = proficiency_score({"ela_pct": ela, "math_pct": math})
    if level == "high":
        floor = _blend(
            {"caaspp": caaspp_avg, "ag_rate": ag, "grad_rate": grad},
            _FLOOR_HS_WEIGHTS,
        )
    else:
        floor = _blend({"caaspp": caaspp_avg}, _FLOOR_NONHS_WEIGHTS)

    # Ceiling composite: HS uses 4-yr / UC+CSU rates; ES uses CAASPP
    # top-quartile (Φ17 / F.3); MS still has no ceiling until 8th-grade
    # Algebra placement lands in Φ12 / F.2.
    ceiling: float | None = None
    if level == "high":
        ceiling = _blend(
            {"four_year_rate": four_year, "uc_csu_rate": uc_csu},
            _CEILING_HS_WEIGHTS,
        )
    elif level == "elementary":
        ceiling = _blend(
            {"top_quartile": top_quartile},
            _CEILING_ES_WEIGHTS,
        )

    # Trend from multi-year CAASPP slope (50 = flat). Reuses the
    # already-resolved caaspp_code from the top-of-function lookup.
    trend: float | None = None
    if caaspp_trend is not None and caaspp_code is not None:
        trend = lookup_trend(caaspp_trend, caaspp_code)
        if trend is not None:
            n_signals += 1

    # Pick composite weighting based on what we actually have. When
    # ceiling is unavailable at the school's level, fall back to the
    # floor-only blend so missing ceiling data doesn't blow weight onto
    # an absent signal (which `_blend` already re-normalizes for, but
    # being explicit keeps the intent legible).
    if level == "high" and ceiling is not None:
        weights = _COMPOSITE_WEIGHTS_HS
    elif level == "elementary" and ceiling is not None:
        weights = _COMPOSITE_WEIGHTS_ES
    else:
        weights = _COMPOSITE_WEIGHTS_FLOOR_ONLY
    composite = _blend(
        {"floor": floor, "ceiling": ceiling, "trend": trend},
        weights,
    )

    return SchoolQuality(
        school_name=school_name,
        level=level,
        floor=floor,
        ceiling=ceiling,
        trend=trend,
        composite=composite,
        caaspp_ela_pct=ela,
        caaspp_math_pct=math,
        caaspp_top_quartile_pct=top_quartile,
        grad_rate=grad,
        ag_rate=ag,
        college_going_rate=college_going,
        four_year_college_rate=four_year,
        uc_csu_rate=uc_csu,
        n_signals=n_signals,
    )
