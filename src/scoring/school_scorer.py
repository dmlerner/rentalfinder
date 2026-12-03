"""Legacy closest-school scorer (academic outcomes only).

LEGACY: As of v4.1, `src/scoring/schools/house.py::score_house` is the
preferred boundary-based scorer (uses SABS + Φ14 inference for full
SD-county coverage). This module is the *no-answer fallback path*:
invoked by `src/pipeline/output/scoring.py::calc_school_score` and
`src/scoring/user_scorer.py::_schools_to_score` only when the
boundary path produced no answer at all — specifically:

  (a) lat/lon are missing on the listing
  (b) SABS isn't on disk (FileNotFoundError out of score_house)
  (c) score_house raised an unexpected exception
  (d) score_house returned envelope_composite=None
      (true only for listings outside SD county AND without Φ14
      inference coverage — vanishingly rare)

Notably this is NOT invoked for boundary results with confidence
"low" (Φ14 nearest-school inference) or "ambiguous" (§J.1 overlay
conflict couldn't pick a winner) — those return the boundary
envelope per plan §Coverage acceptance: "No silent legacy fallbacks
(any fallback is marked school_confidence='low' and surfaced in
the SchoolConf column)." The SchoolConf column carries the actual
confidence so buyers can downweight low-confidence rows rather
than have GreatSchools quietly substituted.

It operates on Zillow's nearby-schools JSON (GreatSchools-derived)
rather than on attendance-boundary polygons.

Method (academic outcomes only — no equity/diversity signals):

    score = 100 * (
        0.50 * HS_score + 0.25 * MS_score + 0.15 * ES_score
        + 0.10 * charter_bonus
    )

Per-level "score" is in [0, 1]. For each level we use the closest
assigned school and combine multiple signals with availability-weighted
re-normalization:

    HS signals  weight (when present)
      GreatSchools rating / 10            0.30
      CAASPP avg proficiency / 100        0.25
      ACGR UC/CSU completion (A-G) / 100  0.30   <-- strongest college-ready signal
      ACGR HS graduation rate / 100       0.15   <-- floor measure

    MS / ES signals
      GreatSchools rating / 10            0.50
      CAASPP avg proficiency / 100        0.50

If any signal is missing, the remaining signals' weights are re-
normalized so their per-level score still sums to [0, 1]. If ALL
signals are missing for a level, that level contributes nothing AND
its level weight is redistributed proportionally to the levels that
DO have data — a listing with only ES data is scored on ES alone (at
the full 100), not penalized for missing HS/MS.

Charter bonus:
- Known countywide-lottery schools (Del Lago, SDSCPA, CoSA, Classical
  Academy PLC) → +0.10 if any is in the listing's nearby-schools list.
- Other Public Charter with GreatSchools rating >= 7 → +0.10.
- Other / lower-rated charters → 0.

District-level ACGR fallback: when an HS isn't found in ACGR by name,
we try the district aggregate (looked up via CAASPP record's
school_code → first 7 digits = district CDS code).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from src.scoring.acgr_loader import lookup_district_acgr, lookup_school_acgr
from src.scoring.caaspp_loader import lookup_school, proficiency_score

logger = logging.getLogger(__name__)

# Top-level level weights. HS dominates intentionally — the default profile
# wants HS quality to drive
# both area-selection and within-area ranking.
_LEVEL_WEIGHTS: dict[str, float] = {"high": 0.50, "middle": 0.25, "elementary": 0.15}
_CHARTER_BONUS_WEIGHT = 0.10

# Per-level signal blends. Keys must match the kwargs of _per_school_score.
_HS_SIGNAL_WEIGHTS = {
    "gs": 0.30,
    "caaspp": 0.25,
    "ag_rate": 0.30,   # UC/CSU completion — best free college-ready signal
    "grad_rate": 0.15,  # floor measure
}
_NON_HS_SIGNAL_WEIGHTS = {"gs": 0.50, "caaspp": 0.50}

# Countywide-lottery / choice charters that are reachable from any
# address in their county — listed in project memory. Lower-cased and
# normalized for membership lookup.
_LOTTERY_CHARTERS: frozenset[str] = frozenset(
    {
        "del lago academy",
        "del lago academy campus of applied science",
        "san diego school of creative and performing arts",
        "sdscpa",
        "coronado school of the arts",
        "cosa",
        "classical academy",  # The Classical Academy / Classical Academy PLC
        "classical academy high",
    }
)
_CHARTER_GS_FLOOR = 7

_VALID_LEVELS = frozenset(_LEVEL_WEIGHTS)


# ---------------------------------------------------------------------------
# Helpers


def _parse_schools(raw: Any) -> list[dict]:
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return []
    else:
        data = raw
    return data if isinstance(data, list) else []


def _norm_level(level: Any) -> str | None:
    if not level:
        return None
    s = str(level).strip().lower()
    return s if s in _VALID_LEVELS else None


def _norm_charter_name(name: str) -> str:
    """Lowercase + strip common suffixes for charter-name membership check."""
    s = name.strip().lower()
    for suffix in (
        " senior high school",
        " high school",
        " middle school",
        " elementary school",
        " school",
        " plc",
    ):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    return s.strip()


def _best_for_level(entries: list[dict], level: str) -> dict | None:
    candidates = [s for s in entries if _norm_level(s.get("level")) == level]
    if not candidates:
        return None
    candidates.sort(
        key=lambda s: s.get("distance") if s.get("distance") is not None else 9999.0
    )
    return candidates[0]


def _weighted_blend(values: dict[str, float | None], weights: dict[str, float]) -> float | None:
    """Combine signals in [0,1] using `weights`, re-normalizing for missing
    signals. Returns None if all values are missing.
    """
    total_weight = 0.0
    weighted = 0.0
    for key, weight in weights.items():
        v = values.get(key)
        if v is None:
            continue
        weighted += weight * v
        total_weight += weight
    if total_weight <= 0:
        return None
    return weighted / total_weight


# ---------------------------------------------------------------------------
# Per-level scoring


def _per_school_score(
    entry: dict,
    *,
    caaspp: dict | None,
    acgr: dict | None,
    is_hs: bool,
) -> float | None:
    """Return per-school score in [0, 1], or None if no signal."""
    rating = entry.get("rating")
    name = entry.get("name") or ""

    values: dict[str, float | None] = {
        "gs": rating / 10.0 if rating is not None else None,
        "caaspp": None,
        "ag_rate": None,
        "grad_rate": None,
    }

    if caaspp is not None and name:
        rec = lookup_school(caaspp, name)
        if rec is not None:
            pct = proficiency_score(rec)
            if pct is not None:
                values["caaspp"] = pct / 100.0

    if is_hs and acgr is not None and name:
        rec = lookup_school_acgr(acgr, name)
        if rec is None:
            # District-level fallback: try CAASPP's school_code -> first 7
            # digits (= district CDS code) to look up district ACGR.
            if caaspp is not None:
                caaspp_rec = lookup_school(caaspp, name)
                if caaspp_rec is not None:
                    school_code = caaspp_rec.get("school_code") or ""
                    if len(school_code) >= 7:
                        rec = lookup_district_acgr(acgr, school_code[:7])
        if rec is not None:
            if rec.get("ag_rate") is not None:
                values["ag_rate"] = rec["ag_rate"] / 100.0
            if rec.get("grad_rate") is not None:
                values["grad_rate"] = rec["grad_rate"] / 100.0

    weights = _HS_SIGNAL_WEIGHTS if is_hs else _NON_HS_SIGNAL_WEIGHTS
    return _weighted_blend(values, weights)


def _charter_bonus(entries: list[dict]) -> float:
    """0.10 if the listing has a high-signal nearby charter, else 0."""
    for entry in entries:
        school_type = (entry.get("type") or "").strip().lower()
        if school_type != "charter":
            continue
        name_key = _norm_charter_name(entry.get("name") or "")
        if name_key in _LOTTERY_CHARTERS:
            return _CHARTER_BONUS_WEIGHT
        rating = entry.get("rating")
        if rating is not None and rating >= _CHARTER_GS_FLOOR:
            return _CHARTER_BONUS_WEIGHT
    return 0.0


# ---------------------------------------------------------------------------
# Public entrypoint


def score_listing_schools(
    schools: Any,
    caaspp: dict[str, dict] | None,
    acgr: dict | None = None,
) -> int | None:
    """Compute the 0-100 school score for a listing.

    Args:
        schools: listing.schools_json (JSON string or pre-parsed list).
        caaspp: parsed CAASPP dict from `caaspp_loader.load_caaspp()`;
            pass None to skip the CAASPP signal entirely.
        acgr: parsed ACGR dict from `acgr_loader.load_acgr()`; pass None
            to skip the ACGR (HS-only) signals. Recommended for HS scoring.

    Returns:
        Integer 0-100 score, or None if zero signals could be assembled.
    """
    entries = _parse_schools(schools)
    if not entries:
        return None

    # Compute per-level scores and remember which levels had signal.
    per_level: dict[str, float] = {}
    for level in _LEVEL_WEIGHTS:
        entry = _best_for_level(entries, level)
        if entry is None:
            continue
        score = _per_school_score(
            entry,
            caaspp=caaspp,
            acgr=acgr,
            is_hs=(level == "high"),
        )
        if score is not None:
            per_level[level] = score

    charter_bonus = _charter_bonus(entries)

    if not per_level and charter_bonus == 0:
        return None

    # Sum the level contributions, redistributing missing-level weight
    # proportionally across the levels that DO have data. Charter bonus
    # is additive on top with its own fixed weight.
    present_weight_sum = sum(_LEVEL_WEIGHTS[l] for l in per_level)
    if present_weight_sum > 0:
        # Available "level budget" = 1 - charter_bonus_weight (= 0.9)
        level_budget = 1.0 - _CHARTER_BONUS_WEIGHT
        scale = level_budget / present_weight_sum
        level_part = sum(
            _LEVEL_WEIGHTS[l] * scale * score for l, score in per_level.items()
        )
    else:
        level_part = 0.0

    weighted = level_part + charter_bonus
    return int(round(100.0 * weighted))
