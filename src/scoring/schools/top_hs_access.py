"""J.4 derived fields — top-HS reachability per-listing.

Computes the per-listing `school_top_hs_*` custom_scores keys that
the Φ1 sheet wiring renders as `TopHSAccessT1` / `T2` / `T3` / `T4`
(reachable booleans) + `TopHSBestPAdmit` (best non-T4 odds, the
discriminating signal — see `to_custom_scores`) + `TopHSConfList`
(human-readable access summary).

For an address at (lat, lon), we ask four questions about top-HS
access:

  T1: Is the address ZONED to a top-HS via attendance boundary?
       Source: `house.assigned_H.school_name in focus list`.
  T2: Can a non-zoned resident lottery into a top-HS *in the same
       district* with calibrated p_admit ≥ threshold?
       Source: scan the T2_district AccessOption entries for top-HS.
  T3: Can a resident IDT into a top-HS in an adjacent district at
       p_admit ≥ threshold?
       Source: T3 modeling not yet shipped (Φ15); always False today.
  T4: Can the address access a top-HS via countywide charter lottery
       at p_admit ≥ threshold (after commute filter + eligibility)?
       Source: scan the T4_charter AccessOption entries for top-HS.

The threshold (default 0.05) comes from the §J.4 specification: only
flag a tier as "reachable" when the calibrated odds are at least 1
in 20. Lower than that is signal noise.

`school_top_hs_best_padmit_non_t4` exists per §I.4 because T4
reachability is nearly tautological in the urbanized core (most
addresses are within commute of Preuss/HTH/Classical) — splitting
the best-p_admit by tier preserves decision signal for buyers
choosing between zones.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable

from src.scoring.schools.access_set import AccessOption
from src.scoring.schools.boundary import AssignedSchool
from src.scoring.schools.focus_list import is_focus_list_hs

logger = logging.getLogger(__name__)

DEFAULT_PADMIT_THRESHOLD = 0.05


@dataclass(frozen=True)
class TopHSAccessSummary:
    """Computed J.4 fields for one address.

    The boolean reachability flags are surfaced as separate columns
    per §I.4 v4.1 (the v4 single flag was dominated by T4 in the
    urbanized core and carried no decision signal there). Per-tier
    splits let a buyer see at a glance whether they have *zoning*
    access (T1) or *lottery-only* access (T2/T4).
    """

    top_hs_reachable_T1: bool
    top_hs_reachable_T2: bool
    top_hs_reachable_T3: bool
    top_hs_reachable_T4: bool
    top_hs_best_padmit: float | None
    top_hs_best_padmit_non_t4: float | None
    top_hs_access_summary: str = ""

    def to_custom_scores(self) -> dict:
        """Project into the custom_scores dict shape the sheet renderer reads."""
        return {
            "school_top_hs_reachable_T1": self.top_hs_reachable_T1,
            "school_top_hs_reachable_T2": self.top_hs_reachable_T2,
            "school_top_hs_reachable_T3": self.top_hs_reachable_T3,
            "school_top_hs_reachable_T4": self.top_hs_reachable_T4,
            "school_top_hs_best_padmit": self.top_hs_best_padmit,
            "school_top_hs_best_padmit_non_t4": self.top_hs_best_padmit_non_t4,
            "school_top_hs_access_summary": self.top_hs_access_summary,
        }


def _format_summary_entry(opt: AccessOption) -> str:
    """Render one access option as 'CCA (T2, 0.22)'-style summary text."""
    tier_short = {
        "T1_assigned": "T1",
        "T2_district": "T2",
        "T3_idt":      "T3",  # placeholder until Φ15 ships IDT modeling
        "T4_charter":  "T4",
    }.get(opt.tier, opt.tier)
    return f"{opt.school_name} ({tier_short}, {opt.p_admit:.2f})"


def compute_top_hs_access(
    assigned_H: AssignedSchool | None,
    hs_options: Iterable[AccessOption],
    *,
    p_admit_threshold: float = DEFAULT_PADMIT_THRESHOLD,
) -> TopHSAccessSummary:
    """Compute the per-listing J.4 reachability summary.

    Args:
        assigned_H: the T1 high-school AssignedSchool from `score_house`.
            None when SABS leaves the level uncovered AND inference
            failed (no T1 floor available).
        hs_options: the T2/T4 access-set AccessOption iterable for the
            HS level, as produced by `enumerate_access_set(..., level=
            "high")`. T3 entries (when Φ15 ships) will join this stream
            with `tier="T3_idt"`.
        p_admit_threshold: minimum calibrated odds to flag a tier as
            "reachable". Defaults to 0.05 per §J.4.

    Returns:
        TopHSAccessSummary; convert to custom_scores keys with
        `.to_custom_scores()`.
    """
    # T1 = "zoned" per §J.4: only true when the assignment came from
    # a real attendance boundary (SABS or published overlay), not from
    # the Φ14 nearest-school inference path (confidence='low') or from
    # an §J.1 unresolved overlay (confidence='ambiguous'). Inferred and
    # ambiguous addresses may still see top-HS via T2/T4 — those flags
    # carry their own signal — but T1 strictly requires zoning.
    t1 = (
        assigned_H is not None
        and assigned_H.school_name is not None
        and assigned_H.confidence == "high"
        and is_focus_list_hs(assigned_H.school_name)
    )

    # Bucket access options by tier and find best-p_admit among the
    # top-HS entries in each bucket.
    t2_top_hs: list[AccessOption] = []
    t3_top_hs: list[AccessOption] = []
    t4_top_hs: list[AccessOption] = []
    for opt in hs_options:
        if not is_focus_list_hs(opt.school_name):
            continue
        if opt.p_admit < p_admit_threshold:
            continue
        if opt.tier == "T2_district":
            t2_top_hs.append(opt)
        elif opt.tier == "T4_charter":
            t4_top_hs.append(opt)
        elif opt.tier == "T3_idt":  # placeholder for Φ15
            t3_top_hs.append(opt)

    t2 = bool(t2_top_hs)
    t3 = bool(t3_top_hs)
    t4 = bool(t4_top_hs)

    # Best-p_admit across all reachable top-HS (any tier, including T1).
    candidates: list[float] = []
    if t1:
        candidates.append(1.0)
    candidates.extend(o.p_admit for o in t2_top_hs)
    candidates.extend(o.p_admit for o in t3_top_hs)
    candidates.extend(o.p_admit for o in t4_top_hs)
    best_any = max(candidates) if candidates else None

    # Best-p_admit excluding T4 (the discriminating signal between zones).
    non_t4_candidates: list[float] = []
    if t1:
        non_t4_candidates.append(1.0)
    non_t4_candidates.extend(o.p_admit for o in t2_top_hs)
    non_t4_candidates.extend(o.p_admit for o in t3_top_hs)
    best_non_t4 = max(non_t4_candidates) if non_t4_candidates else None

    # Build the human-readable summary. T1 (zoned) first, then T2/T3/T4
    # sorted by descending p_admit. Empty when nothing reachable.
    summary_parts: list[str] = []
    if t1 and assigned_H and assigned_H.school_name:
        summary_parts.append(f"{assigned_H.school_name} (T1, 1.00)")
    for opt in sorted(
        t2_top_hs + t3_top_hs + t4_top_hs,
        key=lambda o: -o.p_admit,
    ):
        summary_parts.append(_format_summary_entry(opt))
    summary = "; ".join(summary_parts)

    return TopHSAccessSummary(
        top_hs_reachable_T1=t1,
        top_hs_reachable_T2=t2,
        top_hs_reachable_T3=t3,
        top_hs_reachable_T4=t4,
        top_hs_best_padmit=best_any,
        top_hs_best_padmit_non_t4=best_non_t4,
        top_hs_access_summary=summary,
    )
