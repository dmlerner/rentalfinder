"""§J.1 v4.1 overlay-conflict resolution.

When two top-HS attendance-boundary overlays cover the same address
(e.g., Del Norte HS and Westview HS overlays both claim a seam parcel
in Del Sur), the plan's v4.1 resolution rule fires:

    1. Most-recent publish date wins.
    2. District-source wins over scraped-locator-grid reconstruction.
    3. Smaller polygon wins (carve-outs are the more-specific assignment).
    3b. Alphabetical tiebreak (deterministic) for identical metadata
        across rules 1-3 — fires on SABS-only rows where every row
        has source='sabs' / published_date=None / equal areas.
    4. Else mark `confidence='ambiguous'` and surface to manual triage.

This module implements that rule as a pure function operating on
candidate metadata. boundary.py wires it via `_resolve_multi_hit` —
SABS rows default to `source='sabs'` / `published_date=None`, so the
resolver degenerates to rule 3 + 3b on today's pre-Φ9 data. When Φ9
lands published top-HS overlays carrying real `source='published'` +
`published_date` fields, rules 1 and 2 fire automatically with no
further plumbing change.

The test suite verifies each rule independently against synthetic
candidates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import logging
from typing import Literal

logger = logging.getLogger(__name__)

OverlaySource = Literal["published", "scraped", "sabs"]


@dataclass(frozen=True)
class OverlayCandidate:
    """One polygon claiming this address.

    Fields:
        school_name: the school this overlay assigns to.
        published_date: ISO-format date string of the boundary
            publication, or None when unknown (legacy SABS data).
        source: "published" (district downloadable artifact),
            "scraped" (locator-grid reconstruction), or "sabs"
            (NCES 2015-16 SABS file).
        area_sqm: polygon area in square meters (for the carve-out
            tie-breaker). Larger polygons are less-specific.
    """

    school_name: str
    published_date: str | None
    source: OverlaySource
    area_sqm: float


@dataclass(frozen=True)
class Resolution:
    """Outcome of the conflict-resolution rule."""

    winner: OverlayCandidate | None    # None when ambiguous
    rule_applied: str                  # "publish_date" | "source_priority" | "polygon_size" | "ambiguous"
    confidence: str                    # "high" | "ambiguous"


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s.strip())
    except (ValueError, AttributeError):
        return None


_SOURCE_PRIORITY = {
    "published": 3,
    "sabs":      2,
    "scraped":   1,
}


def resolve_overlay_conflict(
    candidates: list[OverlayCandidate],
) -> Resolution:
    """Apply the §J.1 v4.1 4-step resolution rule.

    Inputs are the candidates that overlap at one address (≥1 entries).
    A single-candidate call returns that candidate trivially. With ≥2
    candidates, the 4-step rule fires in order — first rule that
    produces a unique winner wins.

    Args:
        candidates: non-empty list of OverlayCandidate.

    Returns:
        Resolution. `winner` is None and confidence is "ambiguous"
        when no rule produces a unique winner.
    """
    if not candidates:
        raise ValueError("resolve_overlay_conflict needs ≥1 candidate")
    if len(candidates) == 1:
        return Resolution(
            winner=candidates[0],
            rule_applied="single_candidate",
            confidence="high",
        )

    # Dedupe candidates that point to the same school — they aren't a
    # conflict at the user-facing level. (Two overlays for Del Norte
    # both claim the address; the user is zoned to Del Norte either
    # way.) Pick the most-specific (smaller-area) representative.
    by_school: dict[str, OverlayCandidate] = {}
    for c in candidates:
        existing = by_school.get(c.school_name)
        if existing is None or c.area_sqm < existing.area_sqm:
            by_school[c.school_name] = c
    unique = list(by_school.values())
    if len(unique) == 1:
        return Resolution(
            winner=unique[0],
            rule_applied="same_school",
            confidence="high",
        )

    # Rule 1: most-recent publish date wins.
    dated = [(c, _parse_date(c.published_date)) for c in unique]
    dated_with = [(c, d) for c, d in dated if d is not None]
    if dated_with:
        max_date = max(d for _, d in dated_with)
        recent = [c for c, d in dated_with if d == max_date]
        # If we have a single most-recent AND no other candidate
        # missing a date (which would have unknown recency), apply rule 1.
        n_missing_date = sum(1 for c, d in dated if d is None)
        if len(recent) == 1 and n_missing_date == 0:
            return Resolution(
                winner=recent[0],
                rule_applied="publish_date",
                confidence="high",
            )

    # Rule 2: district-source wins over scraped-locator-grid.
    by_priority = sorted(
        unique,
        key=lambda c: -_SOURCE_PRIORITY.get(c.source, 0),
    )
    top_priority = _SOURCE_PRIORITY.get(by_priority[0].source, 0)
    top_pri_cands = [
        c for c in unique
        if _SOURCE_PRIORITY.get(c.source, 0) == top_priority
    ]
    if len(top_pri_cands) == 1:
        return Resolution(
            winner=top_pri_cands[0],
            rule_applied="source_priority",
            confidence="high",
        )

    # Rule 3: smaller polygon wins (carve-out is the more specific
    # assignment). Apply within the top-priority group so we don't
    # let a published-boundary parent get beaten by a scraped child.
    smallest = min(top_pri_cands, key=lambda c: c.area_sqm)
    others_same_size = [
        c for c in top_pri_cands
        if c is not smallest and c.area_sqm == smallest.area_sqm
    ]
    if not others_same_size:
        return Resolution(
            winner=smallest,
            rule_applied="polygon_size",
            confidence="high",
        )

    # Rule 3b (deterministic-tiebreak): identical metadata across rules
    # 1-3 happens in SABS data where district-level polygons get the
    # same area for multiple schools (e.g., Carlsbad USD's pre-Sage-
    # Creek dataset). Rather than fall straight to ambiguous, pick
    # alphabetically-first by school_name so behavior stays stable
    # and matches the pre-refactor implicit pandas ordering.
    #
    # By the time we reach rule 3b, `unique` has distinct school
    # names (the same-school dedupe at the top of the function
    # collapsed any duplicates). So alphabetical-min is guaranteed
    # unique here — rule 4 below is reserved for the pathological
    # "all candidates point at the same school" case the dedupe
    # didn't catch (e.g., synthetic test inputs).
    same_size_cands = [smallest, *others_same_size]
    deterministic = min(same_size_cands, key=lambda c: c.school_name)
    tied_names = [c for c in same_size_cands if c.school_name == deterministic.school_name]
    if len(tied_names) == 1:
        return Resolution(
            winner=deterministic,
            rule_applied="alphabetical_tiebreak",
            confidence="high",
        )

    # Rule 4: nothing resolves cleanly — manual triage.
    logger.info(
        "Overlay conflict unresolved among %d candidates: %s",
        len(unique),
        [(c.school_name, c.source, c.published_date, c.area_sqm) for c in unique],
    )
    return Resolution(
        winner=None,
        rule_applied="ambiguous",
        confidence="ambiguous",
    )
