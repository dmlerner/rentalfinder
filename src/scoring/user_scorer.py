# src/scoring/user_scorer.py
"""User-specific scoring based on preferences."""

import logging
from typing import Any

from src.scoring.school_scorer import score_listing_schools
from src.user_config import UserConfig

logger = logging.getLogger(__name__)

# Static §I.4 advisory string — surfaced as the SchoolHorizonCaveat column
# so every listing carries the point-in-time disclaimer alongside its
# top-HS access flags. v4.1 north-star paragraph: scores are a snapshot,
# not a 10-year forecast.
_SCHOOL_HORIZON_CAVEAT = (
    "Point-in-time snapshot from current CAASPP/ACGR/CGR cohorts plus "
    "current lottery odds. Not a 10-year forecast — boundary redraws, "
    "quality drift, and cohort regression-to-mean are out of scope. "
    "Buyer applies own forward discount."
)
# Note: AP enrollment is intentionally absent from the listed sources
# because Φ12 / F.1 is blocked on CDE-AP availability (the AP report
# was discontinued in 2022; see acgr_loader.py:10). Add "AP" back
# when Φ12 ships a successor-dataset loader.

# Process-cached K.1 audit result. None when nothing has been audited
# yet; populated on first call to _calibration_max_age().
_calibration_audit_cache: int | None = None
_calibration_audit_done: bool = False


def _calibration_max_age() -> int | None:
    """Process-cached K.1 staleness audit, returning the global max age in days.

    Runs the audit once per process — every listing in a pipeline run
    shares the same global staleness value, so per-listing recomputation
    would be wasted work. Returns None when no parseable calibration
    entries exist (the lottery-layer JSONs aren't populated yet —
    skeletons emitted but operator hasn't filled them in).
    """
    global _calibration_audit_cache, _calibration_audit_done
    if _calibration_audit_done:
        return _calibration_audit_cache
    _calibration_audit_done = True
    try:
        from src.scoring.schools.calibration_age import audit_calibration_files
        report = audit_calibration_files()
        _calibration_audit_cache = report.max_age_days()
    except Exception as e:
        logger.debug("Calibration staleness audit failed: %s", e)
        _calibration_audit_cache = None
    return _calibration_audit_cache


class UserScorer:
    """Calculates scores based on user-specific preferences."""

    def __init__(self, config: UserConfig):
        self.config = config
        self.weights = config.scoring_weights or self._default_weights()
        # Build the eligibility dataclass once per scorer so every
        # listing in a pipeline run reuses the same instance instead of
        # re-parsing the YAML dict per call. None when the config has no
        # eligibility section (legacy / unmigrated users), in which case
        # access-set filters stay off.
        self._eligibility_cache = None

    def _user_eligibility(self):
        """Lazy-build the UserSchoolEligibility dataclass from self.config.

        Returns None when the config has an empty eligibility dict (which
        the dataclass default factory now precludes for fresh configs,
        but legacy DB rows pre-Φ8 may still produce). None preserves the
        pre-Φ8 unfiltered access-set path.
        """
        if self._eligibility_cache is not None:
            return self._eligibility_cache
        if not getattr(self.config, "school_eligibility", None):
            return None
        from src.user_config import user_school_eligibility
        self._eligibility_cache = user_school_eligibility(self.config)
        return self._eligibility_cache

    def _lottery_layer_enabled(self) -> bool:
        """Read the §G kill-switch flag, defaulting to True if absent."""
        s = getattr(self.config, "school_scoring", None) or {}
        return bool(s.get("lottery_layer_enabled", True))

    def _default_weights(self) -> dict[str, float]:
        """Default scoring weights if not specified."""
        if self.config.needs_dog_space:
            return {
                "dog": 0.30,
                "commute": 0.20,
                "quiet": 0.15,
                "value": 0.15,
                "aesthetics": 0.10,
                "size": 0.10,
                "demographics": 0.10,  # Tied for smallest
            }
        else:
            return {
                "quiet": 0.25,
                "commute": 0.20,
                "value": 0.25,
                "aesthetics": 0.15,
                "size": 0.15,
                "demographics": 0.10,  # Smallest weight
            }

    def calculate_overall_score(self, listing: dict[str, Any]) -> int:
        """Calculate weighted overall score for a listing.

        Args:
            listing: Dict with scores (dog_score, quiet_score, etc.)

        Returns:
            Overall score from 0 to 100
        """
        total = 0.0
        weight_sum = 0.0

        # Map config weight keys to listing keys
        score_mapping = {
            "dog": "dog_score",
            "quiet": "quiet_score",
            "value": "value_score",
            "aesthetics": "aesthetics_score",
            "size": "size_score",
        }

        for weight_key, weight in self.weights.items():
            if weight_key == "commute":
                # Commute is special - convert minutes to 0-100 score
                minutes = listing.get("commute_work_minutes")
                if minutes is not None:
                    score = self._commute_to_score(minutes)
                    total += score * weight
                    weight_sum += weight
            elif weight_key == "demographics":
                # Demographics - calculate from percentages
                score = self._demographics_to_score(listing)
                if score is not None:
                    total += score * weight
                    weight_sum += weight
            elif weight_key == "schools":
                # Academic-outcome score from CAASPP proficiency on the
                # listing's assigned/nearby schools. Returns None when no
                # schools could be matched — that listing's "schools"
                # weight is then dropped from the average (not penalized).
                score = self._schools_to_score(listing)
                if score is not None:
                    total += score * weight
                    weight_sum += weight
            elif weight_key in score_mapping:
                listing_key = score_mapping[weight_key]
                score = listing.get(listing_key)
                if score is not None:
                    total += score * weight
                    weight_sum += weight

        if weight_sum == 0:
            return 50  # Neutral default

        return int(total / weight_sum)

    def _commute_to_score(self, minutes: float) -> int:
        """Convert commute minutes to 0-100 score (lower minutes is better)."""
        # Linear: 0 mins -> 100, 60 mins -> 0
        if minutes <= 0:
            return 100
        elif minutes >= 60:
            return 0
        else:
            return int(100 * (1 - minutes / 60))

    def _demographics_to_score(self, listing: dict[str, Any]) -> int | None:
        """Calculate demographics score (0-100) from census percentages.

        Formula: white*w + asian*a + hispanic*h + black*b
        Weights come from user config (with defaults from global config).
        """
        white = listing.get("white_pct")
        asian = listing.get("asian_pct")
        hispanic = listing.get("hispanic_pct")
        black = listing.get("black_pct")

        # Need at least some demographics data
        if all(v is None for v in [white, asian, hispanic, black]):
            return None

        # Default missing values to 0
        white = white or 0
        asian = asian or 0
        hispanic = hispanic or 0
        black = black or 0

        # Get weights from user config (defaults are in UserConfig.demographics_weights)
        demo_weights = self.config.demographics_weights
        raw_score = (
            white * demo_weights.get("white", 0)
            + asian * demo_weights.get("asian", 0)
            + hispanic * demo_weights.get("hispanic", 0)
            + black * demo_weights.get("black", 0)
        )

        # Convert raw score to 0-100 scale (continuous)
        # Typical range: -130 to +70 based on realistic demographic mixes
        # Linear mapping: -130 -> 0, +70 -> 100
        min_raw, max_raw = -130, 70
        clamped = max(min_raw, min(max_raw, raw_score))
        return int((clamped - min_raw) / (max_raw - min_raw) * 100)

    def _score_house_for_listing(self, listing: dict[str, Any]):
        """Run the boundary-based score_house for one listing, or return None.

        Centralizes the per-listing score_house invocation so that both
        `_schools_to_score` (headline int) and `_schools_to_details`
        (flat-dict for sheet columns) share the same HouseSchoolScore
        result. Without this, calculate_custom_scores paid for the
        score_house computation twice per listing — ~50-200ms each on
        a typical SD-county address, doubling the school-scoring time
        for the entire pipeline run.

        Returns None when:
          - lat/lon are missing on the listing
          - SABS isn't on disk (FileNotFoundError out of score_house)
          - score_house raises an unexpected exception
        """
        lat = listing.get("latitude")
        lon = listing.get("longitude")
        if lat is None or lon is None:
            return None
        try:
            from src.scoring.schools.house import score_house
            from src.pipeline.output.scoring import (
                _get_acgr, _get_caaspp, _get_caaspp_trend, _get_cgr,
            )
            return score_house(
                lat, lon,
                caaspp=_get_caaspp(),
                acgr=_get_acgr(),
                cgr=_get_cgr(),
                caaspp_trend=_get_caaspp_trend(),
                user_eligibility=self._user_eligibility(),
                lottery_layer_enabled=self._lottery_layer_enabled(),
            )
        except FileNotFoundError:
            return None
        except Exception as e:
            logger.debug("Boundary school scoring failed (%s); falling back", e)
            return None

    def _schools_to_score(
        self,
        listing: dict[str, Any],
        *,
        house_score=None,
    ) -> int | None:
        """0-100 academic-outcome school score for this listing.

        Primary path: boundary-based assignment (NCES SABS) → per-school
        quality (CAASPP + ACGR + CGR) → years-weighted composite.

        Returns the boundary envelope at any confidence level —
        including "low" (Φ14 nearest-school inference for SABS-uncovered
        districts) and "ambiguous" (§J.1 overlay-conflict couldn't pick
        a unique winner). The acceptance criterion from
        docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md
        §Coverage explicitly forbids silent legacy fallbacks: "any
        fallback is marked school_confidence = 'low' and surfaced in
        the SchoolConf column". The `SchoolConf` column on the sheet
        carries the actual confidence so the buyer can downweight
        low-confidence rows; suppressing the envelope here would defeat
        Φ14's 100%-coverage guarantee.

        Falls back to the legacy GreatSchools-derived closest-school
        path only when lat/lon are missing or SABS itself isn't on
        disk (FileNotFoundError) — i.e., the boundary path didn't
        produce any answer.

        `house_score` is an optional pre-computed HouseSchoolScore
        (used by `calculate_custom_scores` to avoid running score_house
        twice per listing — once here and once via `_schools_to_details`).
        """
        from src.pipeline.output.scoring import _get_caaspp
        caaspp = _get_caaspp()
        h = house_score if house_score is not None else self._score_house_for_listing(listing)
        if h is not None and h.envelope_composite is not None:
            return int(round(h.envelope_composite))

        if caaspp is None:
            return None
        return score_listing_schools(listing.get("schools_json"), caaspp)

    def _schools_to_details(
        self,
        listing: dict[str, Any],
        *,
        house_score=None,
    ) -> dict | None:
        """Per-house school assignment + components dict for sheet display.

        Returns None when lat/lon are missing or SABS is unavailable.

        `house_score` is an optional pre-computed HouseSchoolScore — see
        `_schools_to_score` for the rationale.
        """
        h = house_score if house_score is not None else self._score_house_for_listing(listing)
        if h is None:
            return None
        out = h.to_flat_dict()
        if h.quality_H is not None:
            out["school_hs_4yr_pct"] = h.quality_H.four_year_college_rate
            out["school_hs_ag_pct"] = h.quality_H.ag_rate
            out["school_hs_grad_pct"] = h.quality_H.grad_rate
            # Total college-going rate (CGR) — the SchoolQuality field
            # name is `college_going_rate` but alex.yaml's custom_columns
            # expects `school_hs_cgr_pct`. Exposed under that key here so
            # the existing column wiring renders without a YAML rename.
            out["school_hs_cgr_pct"] = h.quality_H.college_going_rate
        # Φ17 / F.3 — ES top-quartile (Standard Exceeded %) surfaced as a
        # diagnostic so the sheet can render "how high can strong students
        # go at the zoned elementary?". Distinct from school_score_E which
        # already blends floor + ceiling — this column isolates the ceiling
        # signal for audit + comparison across listings.
        if h.quality_E is not None:
            out["school_es_top_quartile_pct"] = h.quality_E.caaspp_top_quartile_pct
        # K.1 / §I.4 — calibration staleness surfaced per-listing. v1
        # reports the global max-age across all calibration files; once
        # Φ4 lands per-school p_admits the value can be narrowed to
        # "max age of any entry used by THIS listing".
        out["school_calibration_max_age_days"] = _calibration_max_age()
        # §I.4 — static point-in-time advisory so the sheet column
        # always carries a non-empty value when configured. Rendered
        # as a column or tooltip, user's choice.
        out["school_horizon_caveat"] = _SCHOOL_HORIZON_CAVEAT
        return out

    def calculate_custom_scores(self, listing: dict[str, Any]) -> dict[str, int]:
        """Calculate user-specific custom scores.

        Args:
            listing: Dict with listing data including description

        Returns:
            Dict of custom score names to values (0-100)
        """
        custom = {}
        description = (listing.get("description") or "").lower()
        amenities = (listing.get("amenities") or "").lower()
        combined = f"{description} {amenities}"

        # School score (display + powers sheet custom column when configured
        # via `custom_columns.SchoolScore.source = custom_scores.school_score`).
        # Pre-computed here even when the user has no `schools` weight so
        # the column is consistently populated across users.
        #
        # We run score_house ONCE per listing and share the result between
        # the headline score and the detail dict. Without this dedup, every
        # listing pays for two boundary-lookup + access-set passes — 50-200ms
        # × 2 × 300 listings ≈ 30-120s of wasted work per pipeline run.
        house_score = self._score_house_for_listing(listing)
        school_score = self._schools_to_score(listing, house_score=house_score)
        if school_score is not None:
            custom["school_score"] = school_score

        # Boundary-based per-house school detail. Powers the "AssignedHS",
        # "HS 4yr%", "SchoolFloor" / "SchoolEnvelope" custom columns.
        # Quiet (no key) when lat/lon or SABS aren't available.
        details = self._schools_to_details(listing, house_score=house_score)
        if details:
            for k, v in details.items():
                if v is None:
                    continue
                # Coerce floats to ints where appropriate; keep strings as-is.
                if isinstance(v, float):
                    custom[k] = int(round(v))
                else:
                    custom[k] = v

        # Kim-specific: no pets bonus
        if self.config.no_pets_preferred:
            if any(
                phrase in combined
                for phrase in ["no pets", "no pets allowed", "pet-free"]
            ):
                custom["no_pets_bonus"] = 100
            elif "pets" not in combined:
                custom["no_pets_bonus"] = 50  # Unknown, neutral

        # EV charging bonus
        if self.config.ev_charging_bonus:
            if any(
                phrase in combined
                for phrase in ["ev charging", "electric vehicle", "ev station", "tesla"]
            ):
                custom["ev_charging"] = 100
            elif "charging" in combined:
                custom["ev_charging"] = 50

        # No smoking
        if self.config.no_smoking_required:
            if (
                "no smoking" in combined
                or "smoke-free" in combined
                or "non-smoking" in combined
            ):
                custom["no_smoking"] = 100
            elif "smoking" not in combined:
                custom["no_smoking"] = 50

        return custom

    def should_skip_listing(self, listing: dict[str, Any]) -> tuple[bool, str]:
        """Check if listing should be skipped based on user preferences.

        Returns:
            (should_skip, reason) tuple
        """
        price = listing.get("price", 0)
        if price and price > self.config.budget_max:
            return True, f"Over budget (${price} > ${self.config.budget_max})"

        sqft = listing.get("sqft", 0)
        if sqft:
            if sqft < self.config.min_sqft:
                return True, f"Too small ({sqft} < {self.config.min_sqft} sqft)"
            if sqft > self.config.max_sqft:
                return True, f"Too large ({sqft} > {self.config.max_sqft} sqft)"

        city = listing.get("city", "")
        if city and city not in self.config.search_areas:
            return True, f"Outside search area ({city})"

        return False, ""
