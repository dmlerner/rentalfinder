"""Tests for the early `update_sheet_preview` phase.

The preview write decouples raw-data presentation from the slow Claude
analysis phase. After scrape/enrich/demographics/download_images complete,
the user should be able to browse the dataset (price, sqft, schools,
demographics) on the Google Sheet while Claude is still grinding through
image-mode aesthetics + dog scoring for the rest of the listings.

These tests pin the contract:
  - The phase exists in the PHASES list, in the right position (after
    download_images, before claude_analysis).
  - The phase is in the dispatch map.
  - The `--phases data-only` preset includes it (so a "give me the dataset,
    skip Claude" run produces a usable sheet).
  - The row builder emits an `AI` column that distinguishes Claude-analyzed
    listings from preview-only ones (Look/Dog default to 50 when no Claude
    analysis exists; AI flag is what tells them apart in the sheet).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from src.pipeline.checkpoint import PHASES, PHASE_PRESETS
from src.pipeline.output.row_builder import build_sheet_row_for_user


def test_preview_phase_in_phases_list_between_download_and_claude():
    assert "update_sheet_preview" in PHASES
    assert PHASES.index("download_images") < PHASES.index("update_sheet_preview")
    assert PHASES.index("update_sheet_preview") < PHASES.index("claude_analysis")
    # And it must come BEFORE the final update_sheet — otherwise the final
    # write happens first and the preview overwrites Claude data.
    assert PHASES.index("update_sheet_preview") < PHASES.index("update_sheet")


def test_data_only_preset_includes_preview_write():
    """`--phases data-only` should produce a usable sheet, not just stash data
    in the DB. That's the whole point of the preset."""
    assert "update_sheet_preview" in PHASE_PRESETS["data-only"]
    # And no Claude-burning phases sneak in.
    assert "claude_analysis" not in PHASE_PRESETS["data-only"]
    assert "extract_utilities" not in PHASE_PRESETS["data-only"]


def test_preview_phase_wired_into_dispatch_map():
    from src.weekly_pipeline import WeeklyPipeline

    instance = WeeklyPipeline.__new__(WeeklyPipeline)
    methods = instance._get_phase_methods()
    assert "update_sheet_preview" in methods
    assert callable(methods["update_sheet_preview"])


def test_preview_phase_delegates_to_update_sheet():
    """The preview phase reuses the full update_sheet code path — same
    builder, same formatting, same column preservation. Only the timing
    differs. The contract is "call _phase_update_sheet exactly once."
    """
    from src.weekly_pipeline import WeeklyPipeline

    instance = WeeklyPipeline.__new__(WeeklyPipeline)
    instance._phase_update_sheet = MagicMock()
    instance._phase_update_sheet_preview()
    instance._phase_update_sheet.assert_called_once_with()


def _base_listing(**overrides):
    base = {
        "id": 1,
        "url": "https://example.com/x",
        "address": "1 Foo St",
        "city": "Carmel Valley",
        "zip_code": "92130",
        "price": 2000000,
        "bedrooms": 4,
        "bathrooms": 3,
        "sqft": 2400,
        "listing_mode": "buy",
        "noise_score": 60,
    }
    base.update(overrides)
    return base


def test_ai_flag_empty_when_no_claude_analysis():
    """A listing that hasn't been Claude-analyzed yet shows up in the preview
    with an empty AI column. The Look/Dog columns default to 50 (from the
    None handling in _normalize_score) — without the AI flag, the user
    couldn't tell preview defaults from real Claude scores.
    """
    listing = _base_listing(analyzed_by=None)
    row = build_sheet_row_for_user(listing, user_analysis=None, user_id="alex")
    assert row["AI"] == ""
    # And the score columns still get populated (so the row is sortable).
    assert row["Look"] != ""
    assert row["Dog"] != ""


def test_ai_flag_set_when_claude_image_analysis_present():
    """A listing tagged claude_image — the fully analyzed state — gets the
    AI checkmark."""
    listing = _base_listing(analyzed_by="claude_image", aesthetics=80, dog_score=70)
    row = build_sheet_row_for_user(listing, user_analysis=None, user_id="alex")
    assert row["AI"] == "✓"


def test_ai_flag_set_for_legacy_claude_tag():
    """Pre-split data tagged "claude" (the legacy single-tag value before
    migration 015) is also treated as fully analyzed — same vision-based
    aesthetics/dog signal, just from an older run."""
    listing = _base_listing(analyzed_by="claude", aesthetics=80, dog_score=70)
    row = build_sheet_row_for_user(listing, user_analysis=None, user_id="alex")
    assert row["AI"] == "✓"


def test_ai_flag_empty_for_text_mode_or_heuristic_fallbacks():
    """`claude_text` is a degraded description-only fallback (no images
    available); `heuristic` is a hard fallback when Claude erred. Neither
    represents the full-quality vision-based signal the Look/Dog columns
    are supposed to carry — so the AI flag stays empty to surface the
    degradation."""
    for tag in ("claude_text", "heuristic"):
        listing = _base_listing(analyzed_by=tag)
        row = build_sheet_row_for_user(listing, user_analysis=None, user_id="alex")
        assert row["AI"] == "", f"unexpected AI flag for analyzed_by={tag!r}"
