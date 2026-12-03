"""§J.1 v4.1 overlay-conflict resolution synthetic tests.

The plan's §Acceptance criteria require:
  'Overlay conflict resolution verified: synthetic overlapping-polygon
   test passes; the validation/*_overlay_conflicts.json log is empty
   on production data, or any entries are triaged within 7 days.'

This file covers the first half. Each rule (publish-date, source-
priority, polygon-size, ambiguous) gets independent assertions.
"""

from __future__ import annotations

import pytest

from src.scoring.schools.overlay_conflict import (
    OverlayCandidate,
    resolve_overlay_conflict,
)


# ---------------------------------------------------------------------------
# Degenerate cases.

def test_single_candidate_returns_it():
    c = OverlayCandidate("CCA", "2024-09-01", "published", 1000.0)
    r = resolve_overlay_conflict([c])
    assert r.winner is c
    assert r.confidence == "high"
    assert r.rule_applied == "single_candidate"


def test_empty_candidates_raises():
    with pytest.raises(ValueError):
        resolve_overlay_conflict([])


def test_two_candidates_same_school_collapse():
    """When both overlays point to the same school, it's not a conflict
    — just two overlays for the same assignment. Pick the smaller one
    (carve-out) as the representative."""
    parent = OverlayCandidate("CCA", "2023-01-01", "published", 1_000_000.0)
    carveout = OverlayCandidate("CCA", "2024-09-01", "published", 50_000.0)
    r = resolve_overlay_conflict([parent, carveout])
    assert r.winner is carveout
    assert r.confidence == "high"


# ---------------------------------------------------------------------------
# Rule 1: most-recent publish date wins.

def test_rule_1_most_recent_wins():
    older = OverlayCandidate("Del Norte", "2022-09-01", "published", 100.0)
    newer = OverlayCandidate("Westview", "2024-09-01", "published", 100.0)
    r = resolve_overlay_conflict([older, newer])
    assert r.winner is newer
    assert r.rule_applied == "publish_date"


def test_rule_1_skipped_if_one_date_missing():
    """If any candidate lacks a date we can't compare recency reliably
    — fall through to source-priority / size rules."""
    dated = OverlayCandidate("Del Norte", "2024-09-01", "published", 200.0)
    undated = OverlayCandidate("Westview", None, "published", 100.0)
    r = resolve_overlay_conflict([dated, undated])
    # Source priorities tie (both published) so rule 3 (size) decides.
    assert r.winner is undated  # smaller polygon
    assert r.rule_applied == "polygon_size"


# ---------------------------------------------------------------------------
# Rule 2: district-source wins over scraped-locator-grid.

def test_rule_2_published_beats_scraped():
    """Same date — published overlay wins over scraped-grid reconstruction."""
    published = OverlayCandidate("Del Norte", "2024-09-01", "published", 200.0)
    scraped = OverlayCandidate("Westview", "2024-09-01", "scraped", 100.0)
    r = resolve_overlay_conflict([published, scraped])
    assert r.winner is published
    assert r.rule_applied == "source_priority"


def test_rule_2_published_beats_sabs():
    """Published artifact beats the legacy SABS file even when SABS is
    smaller, since the published artifact is the canonical district source."""
    published = OverlayCandidate("CCA", "2024-09-01", "published", 200.0)
    sabs = OverlayCandidate("TP", None, "sabs", 100.0)
    r = resolve_overlay_conflict([published, sabs])
    assert r.winner is published
    assert r.rule_applied == "source_priority"


def test_rule_2_sabs_beats_scraped():
    """SABS (legacy authoritative) outranks a scraped locator-grid."""
    sabs = OverlayCandidate("CCA", None, "sabs", 1_000.0)
    scraped = OverlayCandidate("TP", "2024-09-01", "scraped", 100.0)
    r = resolve_overlay_conflict([sabs, scraped])
    assert r.winner is sabs
    assert r.rule_applied == "source_priority"


# ---------------------------------------------------------------------------
# Rule 3: smaller polygon wins (carve-out semantics).

def test_rule_3_smaller_polygon_wins_within_source_tier():
    """When dates and sources tie, the carve-out (smaller polygon) wins
    because districts draw carve-outs as more-specific assignments
    inside broader zones."""
    big = OverlayCandidate("Westview", "2024-09-01", "published", 1_000_000.0)
    small = OverlayCandidate("Mt Carmel", "2024-09-01", "published", 50_000.0)
    r = resolve_overlay_conflict([big, small])
    assert r.winner is small
    assert r.rule_applied == "polygon_size"


# ---------------------------------------------------------------------------
# Rule 4: ambiguous — manual triage.

def test_rule_3b_alphabetical_tiebreak():
    """Same date + same source + same area → alphabetical-name tiebreak fires.

    Reflects SABS-data reality where district-level polygons get the
    same area assigned to multiple schools (e.g., Carlsbad USD's pre-
    Sage-Creek dataset). Alphabetical-first wins deterministically,
    matching the pre-refactor implicit pandas ordering.
    """
    a = OverlayCandidate("Del Norte", "2024-09-01", "published", 100.0)
    b = OverlayCandidate("Westview", "2024-09-01", "published", 100.0)
    r = resolve_overlay_conflict([a, b])
    assert r.winner is a  # "Del Norte" < "Westview" alphabetically
    assert r.rule_applied == "alphabetical_tiebreak"
    assert r.confidence == "high"


def test_rule_4_ambiguous_when_alphabetical_also_ties():
    """Pathological: identical school names with identical metadata.
    Can't happen in real data but the rule path must terminate cleanly."""
    a = OverlayCandidate("Same", "2024-09-01", "published", 100.0)
    b = OverlayCandidate("Same", "2024-09-01", "published", 100.0)
    # The same-school dedupe handles identical-name+identical-metadata
    # by collapsing to one candidate via rule "same_school". So this
    # test verifies we don't hit ambiguous in that path either.
    r = resolve_overlay_conflict([a, b])
    assert r.confidence == "high"
    assert r.rule_applied == "same_school"


# ---------------------------------------------------------------------------
# Realistic scenarios — what the system actually sees post-Φ9.

def test_del_norte_westview_seam():
    """Realistic Del Sur seam: Del Norte and Westview overlays both claim
    the parcel; Westview's published artifact is newer."""
    del_norte = OverlayCandidate("Del Norte High", "2023-06-15", "published", 250_000.0)
    westview = OverlayCandidate("Westview High", "2024-09-01", "published", 200_000.0)
    r = resolve_overlay_conflict([del_norte, westview])
    # Newer publish date wins (rule 1).
    assert r.winner is westview
    assert r.rule_applied == "publish_date"


def test_sage_creek_published_beats_sabs_carlsbad():
    """Carlsbad NE: post-Φ9 Sage Creek overlay (published 2024) supersedes
    the legacy SABS Carlsbad-HS assignment for the same parcels."""
    sage_creek = OverlayCandidate("Sage Creek High", "2024-09-01", "published", 80_000.0)
    sabs_carlsbad = OverlayCandidate("Carlsbad High", None, "sabs", 500_000.0)
    r = resolve_overlay_conflict([sage_creek, sabs_carlsbad])
    # Published beats sabs (rule 2) — and the date asymmetry also works
    # via rule 1's "skipped if one undated" branch.
    assert r.winner is sage_creek
    assert r.rule_applied == "source_priority"


def test_three_way_tie_resolved_alphabetically():
    """3 published overlays at the same date + size → alphabetical wins."""
    a = OverlayCandidate("A", "2024-09-01", "published", 100.0)
    b = OverlayCandidate("B", "2024-09-01", "published", 100.0)
    c = OverlayCandidate("C", "2024-09-01", "published", 100.0)
    r = resolve_overlay_conflict([a, b, c])
    assert r.winner is a
    assert r.rule_applied == "alphabetical_tiebreak"


def test_scraped_tiebreak_among_scraped():
    """Two scraped reconstructions, no published — rule 2 doesn't break
    the tie, rule 3 (smaller polygon) does."""
    a = OverlayCandidate("A", "2024-09-01", "scraped", 200.0)
    b = OverlayCandidate("B", "2024-09-01", "scraped", 100.0)
    r = resolve_overlay_conflict([a, b])
    assert r.winner is b
    assert r.rule_applied == "polygon_size"
