"""Scoring calculations for listings."""

import logging
from pathlib import Path

from config import get_config
from src.models.analysis import ListingAnalysis
from src.models.listing import Listing
from src.pipeline.output.helpers import calc_effective_rent

logger = logging.getLogger(__name__)

# Lazy-loaded school-data dicts, shared across all calc_overall_score
# calls in a single process. The `_LOADED` flags distinguish "not tried
# yet" from "tried and failed" so we don't re-attempt the parse on every
# listing.
_CAASPP_CACHE: dict[str, dict] | None = None
_CAASPP_LOADED = False
_ACGR_CACHE: dict | None = None
_ACGR_LOADED = False
_CGR_CACHE: dict | None = None
_CGR_LOADED = False
_TREND_CACHE: dict | None = None
_TREND_LOADED = False


def _get_caaspp() -> dict[str, dict] | None:
    """Load CAASPP once per process; return None if data isn't available."""
    global _CAASPP_CACHE, _CAASPP_LOADED
    if _CAASPP_LOADED:
        return _CAASPP_CACHE
    _CAASPP_LOADED = True
    from src.scoring.caaspp_loader import load_caaspp

    zip_path = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
    cache_path = Path(".school_data_cache/caaspp_parsed.json")
    if not zip_path.exists() and not cache_path.exists():
        logger.warning("CAASPP data missing — school scoring disabled this run.")
        return None
    try:
        _CAASPP_CACHE = load_caaspp(zip_path=zip_path, cache_path=cache_path)
    except Exception as e:
        logger.warning(f"CAASPP load failed ({e}) — school scoring disabled.")
        _CAASPP_CACHE = None
    return _CAASPP_CACHE


def _get_acgr() -> dict | None:
    """Load ACGR (HS graduation + UC/CSU completion) once per process."""
    global _ACGR_CACHE, _ACGR_LOADED
    if _ACGR_LOADED:
        return _ACGR_CACHE
    _ACGR_LOADED = True
    from src.scoring.acgr_loader import load_acgr

    try:
        _ACGR_CACHE = load_acgr()
    except FileNotFoundError:
        logger.warning(
            "ACGR data missing — HS graduation + UC/CSU signals disabled. "
            "Drop the file at .school_data_cache/acgr24.txt to enable."
        )
        _ACGR_CACHE = None
    except Exception as e:
        logger.warning(f"ACGR load failed ({e}) — HS-specific signals disabled.")
        _ACGR_CACHE = None
    return _ACGR_CACHE


def _get_cgr() -> dict | None:
    """Load CGR (HS college-going) once per process."""
    global _CGR_CACHE, _CGR_LOADED
    if _CGR_LOADED:
        return _CGR_CACHE
    _CGR_LOADED = True
    from src.scoring.schools.cgr_loader import load_cgr

    try:
        _CGR_CACHE = load_cgr()
    except FileNotFoundError:
        logger.warning(
            "CGR data missing — HS ceiling (4-year-college rate) disabled. "
            "Drop the file at .school_data_cache/cgr12mo23.txt to enable."
        )
        _CGR_CACHE = None
    except Exception as e:
        logger.warning(f"CGR load failed ({e}) — HS ceiling disabled.")
        _CGR_CACHE = None
    return _CGR_CACHE


def _get_caaspp_trend() -> dict | None:
    """Load multi-year CAASPP for the trend signal."""
    global _TREND_CACHE, _TREND_LOADED
    if _TREND_LOADED:
        return _TREND_CACHE
    _TREND_LOADED = True
    from src.scoring.schools.caaspp_trend import load_caaspp_multi_year

    try:
        _TREND_CACHE = load_caaspp_multi_year()
    except FileNotFoundError:
        logger.warning(
            "Multi-year CAASPP missing — trend signal disabled. Drop "
            "sb_ca2022 and sb_ca2023 zips in .school_data_cache/ to enable."
        )
        _TREND_CACHE = None
    except Exception as e:
        logger.warning(f"CAASPP trend load failed ({e}) — trend disabled.")
        _TREND_CACHE = None
    return _TREND_CACHE


def calc_school_score(listing: Listing) -> int | None:
    """Academic-outcome school score (0-100) for the listing.

    Primary path: boundary-based assignment (NCES SABS) → CAASPP +
    ACGR + CGR per-school quality → years-weighted house composite.
    Returns the envelope composite at ANY confidence level, including
    "low" (Φ14 nearest-school inference for SABS-uncovered districts)
    and "ambiguous" (§J.1 overlay-conflict couldn't pick a winner).

    Per plan §Coverage acceptance criterion: "No silent legacy
    fallbacks (any fallback is marked school_confidence = 'low' and
    surfaced in the SchoolConf column)." The SchoolConf column carries
    the confidence so a low-confidence boundary result is visible to
    the buyer rather than hidden by quietly substituting GreatSchools.
    Suppressing the envelope on low/ambiguous would defeat Φ14's 100%
    SD-county coverage guarantee.

    Fallback path: legacy closest-school scoring on listing.schools_json
    (Zillow's nearby-schools list) is used only when the boundary path
    produced no answer at all — listings outside SD county or with
    missing lat/lon, SABS data missing from disk, an unexpected
    exception, or envelope_composite=None from score_house.
    """
    caaspp = _get_caaspp()
    acgr = _get_acgr()
    cgr = _get_cgr()
    trend = _get_caaspp_trend()

    # Boundary path (preferred) — requires lat/lon + SABS data on disk.
    if listing.latitude is not None and listing.longitude is not None:
        try:
            from src.scoring.schools.house import score_house

            h = score_house(
                listing.latitude,
                listing.longitude,
                caaspp=caaspp,
                acgr=acgr,
                cgr=cgr,
                caaspp_trend=trend,
            )
            if h.envelope_composite is not None:
                return int(round(h.envelope_composite))
        except FileNotFoundError:
            # SABS GeoPackage missing — fall through to legacy path.
            pass
        except Exception as e:
            logger.warning(
                f"Boundary school scoring failed for {listing.listing_id} "
                f"({e}) — falling back to closest-school path."
            )

    # Legacy fallback path
    from src.scoring.school_scorer import score_listing_schools

    return score_listing_schools(listing.schools_json, caaspp, acgr)


def calc_price_score(price: int | None, target_budget: int, max_budget: int) -> int:
    """Calculate price score (0-100) based on distance from target budget.

    Symmetric linear formula:
    - Peak (100) at target_budget
    - Linear decline to 0 at max_budget above
    - Symmetric linear decline to 0 below (floor = target - (max - target))
    - 0 outside the range [floor, max]
    """
    if not price or not target_budget:
        return 50

    distance = max_budget - target_budget
    if distance <= 0:
        return 100 if price == target_budget else 0

    floor = target_budget - distance

    if price <= floor or price >= max_budget:
        return 0
    elif price < target_budget:
        # Linear: floor -> 0, target -> 100
        return int((price - floor) / distance * 100)
    elif price > target_budget:
        # Linear: target -> 100, max -> 0
        return int((max_budget - price) / distance * 100)
    else:
        return 100  # price == target_budget


# Deprecated alias - use calc_price_score for new code
calc_value_score = calc_price_score


def calc_demographics_score(
    listing: Listing,
    demographics_weights: dict[str, float] | None = None,
) -> int | None:
    """Calculate demographics score (0-100) from census percentages.

    Formula: white*w + asian*a + hispanic*h + black*b
    where weights come from user config (or global config as fallback).
    Returns None if no demographics data available.
    """
    demo = listing.demographics
    if demo is None:
        return None

    # Default missing values to 0
    white = demo.white_pct or 0
    asian = demo.asian_pct or 0
    hispanic = demo.hispanic_pct or 0
    black = demo.black_pct or 0

    # Get weights from user config or fall back to global config
    if demographics_weights:
        w = demographics_weights
        raw_score = (
            white * w.get("white", 0)
            + asian * w.get("asian", 0)
            + hispanic * w.get("hispanic", 0)
            + black * w.get("black", 0)
        )
    else:
        cfg = get_config()
        raw_score = (
            white * cfg.demographics_weight_white
            + asian * cfg.demographics_weight_asian
            + hispanic * cfg.demographics_weight_hispanic
            + black * cfg.demographics_weight_black
        )

    # Convert raw score to 0-100 scale (continuous)
    # Typical range: -130 to +70 based on realistic demographic mixes
    # Linear mapping: -130 -> 0, +70 -> 100
    min_raw, max_raw = -130, 70
    clamped = max(min_raw, min(max_raw, raw_score))
    return int((clamped - min_raw) / (max_raw - min_raw) * 100)


def _normalize_score(score: int | float | None) -> int:
    """Normalize score to 0-100 scale.

    Scores are now natively 1-100, so this just clamps and handles None.
    """
    if score is None:
        return 50
    # Clamp to valid range
    return max(0, min(100, int(score)))


def calc_overall_score(
    listing: Listing,
    analysis: ListingAnalysis | None,
    weights: dict[str, float] | None = None,
    commute_weights: dict[str, float] | None = None,  # Deprecated, keep for compat
    commute_destinations: list[dict] | None = None,   # NEW: dynamic destinations
    demographics_weights: dict[str, float] | None = None,
    target_budget: int = 1500,
    max_budget: int = 2000,
    custom_scores: dict | None = None,
) -> dict:
    """
    Calculate overall score and all sub-scores.

    Args:
        listing: Listing object
        analysis: Optional analysis from Claude
        weights: User-specific scoring weights (defaults to Dana's weights)
        commute_weights: User-specific commute destination weights (work, oakdale, alex)
        demographics_weights: User-specific demographics weights (white, asian, hispanic, black)
        target_budget: User's target budget for value calculation
        max_budget: User's max budget for value calculation
        custom_scores: Optional dict from `UserScorer.calculate_custom_scores`.
            When present and carries `school_envelope`, that user-aware
            value (eligibility-filtered + lottery-toggled per the user's
            config) is used for the "schools" sub-score instead of
            calc_school_score's user-blind path. Keeps the visible
            "Schools" custom column in sync with the "Overall"
            calculation — without this, an audition-required magnet
            could be filtered out of the user's display column but
            still contribute to the Overall score, surprising the
            buyer (see plan §G + §J.3 on user-aware scoring).

    Returns dict with keys: overall, dog, commute, quiet, aesthetics, value, price, size, demographics
    All scores are 0-100 scale.
    """
    from src.config.scoring import DEFAULT_CONFIG
    from src.scoring.commute_scorer import calc_commute_score
    from src.scoring.quiet_scorer import calc_quiet_score
    from src.scoring.size_scorer import calc_size_score

    if analysis and analysis.scam.is_scam:
        return {
            "overall": 0,
            "dog": 0,
            "commute": 0,
            "quiet": 0,
            "aesthetics": 0,
            "value": 0,
            "price": 0,
            "size": 0,
            "demographics": 0,
            "schools": 0,
        }

    # Use user-specific weights or defaults
    if weights:
        w = weights
    else:
        cfg = DEFAULT_CONFIG.weights
        w = {
            "dog": cfg.dog,
            "commute": cfg.commute,
            "quiet": cfg.quiet,
            "aesthetics": cfg.aesthetics,
            "value": cfg.value,
            "price": cfg.price,
            "size": cfg.size,
            "demographics": cfg.demographics,
        }

    # Get sub-scores (handle None values with defaults)
    # Dog and aesthetics come from Claude analysis (now natively 1-100)
    if analysis:
        dog = _normalize_score(analysis.dog.score)
        aesthetics = _normalize_score(analysis.aesthetics)
    else:
        dog = _normalize_score(listing.dog_score)
        aesthetics = _normalize_score(listing.aesthetics)

    # These are already 0-100
    price = calc_price_score(calc_effective_rent(listing) or listing.price, target_budget, max_budget)
    # "value" = AI quality-for-price score; defaults to 50 until AI scoring is implemented
    value = 50
    if analysis and getattr(analysis, "value_score", None) is not None:
        value = _normalize_score(analysis.value_score)
    quiet = calc_quiet_score(listing.noise_score)
    size = calc_size_score(listing.sqft)

    # Calculate commute score
    if commute_destinations:
        # New format: use commute_times JSON and user destinations
        commute_times = listing.commute_times
        if isinstance(commute_times, str):
            import json
            commute_times = json.loads(commute_times)

        from src.scoring.commute_scorer import calc_commute_score_dynamic
        commute = calc_commute_score_dynamic(commute_times, commute_destinations)
    elif commute_weights:
        # Legacy format: use individual columns
        commute = calc_commute_score(
            work=listing.drive_time_minutes,
            oakdale=listing.drive_time_oakdale,
            alex=listing.drive_time_pine_hills,
            weights=commute_weights,
        )
    else:
        commute = None

    demographics = calc_demographics_score(listing, demographics_weights)
    # Prefer user-aware school envelope (eligibility-filtered + lottery-
    # toggled per the user's config) when UserScorer already computed it.
    # Falls back to the user-blind calc_school_score otherwise.
    schools: int | float | None
    if custom_scores and custom_scores.get("school_envelope") is not None:
        schools = int(round(float(custom_scores["school_envelope"])))
    else:
        schools = calc_school_score(listing)

    # Calculate weighted overall - skip None scores, use median (50) for overall calc
    overall = 0.0
    weight_sum = 0.0
    score_map = {
        "dog": dog,
        "commute": commute,
        "quiet": quiet,
        "aesthetics": aesthetics,
        "value": value,
        "price": price,
        "size": size,
        "demographics": demographics,
        "schools": schools,
    }
    for key, score in score_map.items():
        weight = w.get(key, 0)
        if score is not None:
            overall += score * weight
        else:
            # Use median (50) for overall calculation when data missing
            overall += 50 * weight
        weight_sum += weight

    # Normalize weights
    if weight_sum > 0:
        overall = overall / weight_sum

    return {
        "overall": int(overall),
        "dog": dog,
        "commute": commute,
        "quiet": quiet,
        "aesthetics": aesthetics,
        "value": value,
        "price": price,
        "size": size,
        "demographics": demographics,
        "schools": schools,
    }
