# tests/unit/test_claude_analysis_phase.py
"""Unit tests for Claude analysis phase with PhaseTracker integration."""

from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def mock_tracker():
    """Create a mock PhaseTracker."""
    tracker = MagicMock()
    tracker.is_complete.return_value = False
    return tracker


@pytest.fixture
def mock_db():
    """Create a mock database."""
    db = MagicMock()
    db.get_listing_by_id.return_value = None
    return db


@pytest.fixture
def mock_claude_invoker():
    """Create a mock ClaudeInvoker."""
    invoker = MagicMock()
    invoker.analyze_listing_images.return_value = {
        "dog_score": 4,
        "dog_notes": "Has a fenced backyard",
        "aesthetics": 4,
        "is_scam": False,
        "scam_reason": None,
    }
    invoker.analyze_description_only.return_value = {
        "dog_score": 3,
        "dog_notes": "Yard mentioned",
        "aesthetics": 3,
        "is_scam": False,
        "scam_reason": None,
    }
    return invoker


@pytest.fixture
def sample_listing():
    """Create a sample listing dict for testing."""
    return {
        "listing_id": "test_listing_123",
        "url": "http://example.com/listing1",
        "address": "123 Main St",
        "city": "Oakdale",
        "state": "CA",
        "zip_code": "80001",
        "title": "Test listing",
        "description": "Nice place with fenced yard",
        "price": 1500,
        "source": "test",
    }


@pytest.mark.unit
class TestClaudeAnalysisPhaseTracker:
    """Tests for PhaseTracker integration in Claude analysis phase."""

    def test_claude_analysis_skips_completed(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Should skip listings that are already analyzed for the user."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        # Mark this listing as already complete
        mock_tracker.is_complete.return_value = True

        stats = run_claude_analysis(
            listings=[sample_listing],
            claude_invoker=mock_claude_invoker,
            db=mock_db,
            tracker=mock_tracker,
            user_id="dana",
        )

        # Should have skipped the listing
        assert stats["skipped"] == 1
        assert stats["api_calls"] == 0
        assert stats["analyzed"] == 0

        # Should have checked completion
        mock_tracker.is_complete.assert_called_with(
            sample_listing["listing_id"], "claude_analysis", "dana"
        )

        # Should NOT have called Claude
        mock_claude_invoker.analyze_listing_images.assert_not_called()
        mock_claude_invoker.analyze_description_only.assert_not_called()

    def test_claude_analysis_processes_incomplete(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Should process listings that haven't been analyzed yet."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        # Mark as not complete
        mock_tracker.is_complete.return_value = False

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)

            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
                tracker=mock_tracker,
                user_id="dana",
            )

        # Should have analyzed the listing
        assert stats["analyzed"] == 1
        assert stats["skipped"] == 0
        assert stats["api_calls"] == 1

        # Should have marked as complete
        mock_tracker.mark_complete.assert_called_with(
            sample_listing["listing_id"], "claude_analysis", "dana"
        )

    def test_claude_analysis_marks_complete_after_success(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Should mark listing complete after successful analysis."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_tracker.is_complete.return_value = False

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)

            run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
                tracker=mock_tracker,
                user_id="dana",
            )

        mock_tracker.mark_complete.assert_called_once_with(
            sample_listing["listing_id"], "claude_analysis", "dana"
        )

    def test_claude_analysis_does_not_mark_complete_on_error(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Should NOT mark listing complete if analysis fails."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_tracker.is_complete.return_value = False

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            # Return an error in the result
            mock_analyze.return_value = (
                sample_listing,
                MagicMock(),
                False,
                None,
                "API error",
            )

            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
                tracker=mock_tracker,
                user_id="dana",
            )

        # Should have made the API call
        assert stats["api_calls"] == 1
        # But should NOT have marked as complete
        mock_tracker.mark_complete.assert_not_called()

    def test_claude_analysis_mixed_skip_and_process(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Should skip completed and process incomplete listings."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        listing1 = {**sample_listing, "listing_id": "listing_1"}
        listing2 = {**sample_listing, "listing_id": "listing_2"}
        listing3 = {**sample_listing, "listing_id": "listing_3"}

        # listing_1 and listing_3 are complete, listing_2 is not
        def is_complete_side_effect(listing_id, phase, user_id):
            return listing_id in ["listing_1", "listing_3"]

        mock_tracker.is_complete.side_effect = is_complete_side_effect

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (listing2, MagicMock(), False, None, None)

            stats = run_claude_analysis(
                listings=[listing1, listing2, listing3],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
                tracker=mock_tracker,
                user_id="dana",
            )

        # 2 skipped, 1 analyzed
        assert stats["skipped"] == 2
        assert stats["analyzed"] == 1
        assert stats["api_calls"] == 1

    def test_claude_analysis_works_without_tracker(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """Should work normally when no tracker is provided (backward compatibility)."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)

            # No tracker provided
            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
            )

        # Should still analyze
        assert stats["analyzed"] == 1

    def test_claude_analysis_tracker_stats_in_return(
        self, mock_db, mock_tracker, mock_claude_invoker, sample_listing
    ):
        """Return stats should include skipped and api_calls counts."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_tracker.is_complete.return_value = True

        stats = run_claude_analysis(
            listings=[sample_listing],
            claude_invoker=mock_claude_invoker,
            db=mock_db,
            tracker=mock_tracker,
            user_id="dana",
        )

        # Stats should have these keys
        assert "skipped" in stats
        assert "api_calls" in stats
        assert "analyzed" in stats
        assert "scams_detected" in stats
        assert "errors" in stats


@pytest.mark.unit
class TestFailFastBehavior:
    """Tests for fail-fast behavior when Claude analysis errors accumulate."""

    def test_analyze_single_listing_sets_analyzed_by_claude_text_when_no_images(
        self, sample_listing
    ):
        """No images on disk -> analyzed_by='claude_text' (degraded; re-run later)."""
        from src.pipeline.claude_analysis_phase import analyze_single_listing

        mock_invoker = MagicMock()
        mock_invoker.analyze_description_only.return_value = {
            "dog_score": 3,
            "dog_notes": "OK",
            "aesthetics": 50,
            "is_scam": False,
            "scam_reason": None,
        }
        sample_listing["description"] = "A nice place"

        with patch("src.pipeline.claude_analysis_phase.Path"):
            listing_dict, analysis, is_scam, scam_reason, error = (
                analyze_single_listing(sample_listing, mock_invoker)
            )

        # No image directory exists in this mocked Path() -> text fallback
        assert listing_dict["analyzed_by"] == "claude_text"
        assert error is None

    def test_analyze_single_listing_sets_analyzed_by_heuristic_on_error(
        self, sample_listing
    ):
        """On error/fallback, analyzed_by should be 'heuristic'."""
        from src.pipeline.claude_analysis_phase import analyze_single_listing

        mock_invoker = MagicMock()
        mock_invoker.analyze_description_only.side_effect = RuntimeError("API down")
        sample_listing["description"] = "A nice place"

        listing_dict, analysis, is_scam, scam_reason, error = (
            analyze_single_listing(sample_listing, mock_invoker)
        )

        assert listing_dict["analyzed_by"] == "heuristic"
        assert error is not None

    def test_stream_aborts_on_consecutive_failures(self, mock_db, sample_listing):
        """Stream should raise when consecutive failure threshold exceeded."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis_stream

        mock_invoker = MagicMock()

        # Create 6 listings (threshold is 5 consecutive failures)
        listings = [
            {**sample_listing, "listing_id": f"fail_{i}", "description": "test"}
            for i in range(6)
        ]

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (
                sample_listing,
                MagicMock(),
                False,
                None,
                "API timeout",
            )

            stream = run_claude_analysis_stream(
                listing_stream=iter(listings),
                claude_invoker=mock_invoker,
                db=mock_db,
                max_workers=1,
                max_consecutive_errors=5,
            )

            with pytest.raises(
                RuntimeError, match="consecutive Claude analysis failures"
            ):
                list(stream)

    def test_stream_resets_counter_on_success(self, mock_db, sample_listing):
        """Consecutive error counter should reset when a success occurs."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis_stream

        mock_invoker = MagicMock()

        listings = [
            {**sample_listing, "listing_id": f"listing_{i}", "description": "test"}
            for i in range(7)
        ]

        call_count = [0]

        def mock_analyze_fn(listing_dict, invoker):
            idx = call_count[0]
            call_count[0] += 1
            error = "API timeout" if idx in (0, 1, 2, 4, 5, 6) else None
            return (listing_dict, MagicMock(), False, None, error)

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing",
            side_effect=mock_analyze_fn,
        ):
            stream = run_claude_analysis_stream(
                listing_stream=iter(listings),
                claude_invoker=mock_invoker,
                db=mock_db,
                max_workers=1,
                max_consecutive_errors=5,
            )
            results = list(stream)

        assert len(results) == 7


@pytest.mark.unit
class TestClaudeAnalysisDbSkipLogic:
    """Tests for DB-level skip logic using analyzed_by field."""

    def test_skips_when_analyzed_by_claude_image(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """analyzed_by='claude_image' -> fully complete, skip."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_db.get_listing_by_id.return_value = {"analyzed_by": "claude_image"}

        stats = run_claude_analysis(
            listings=[sample_listing],
            claude_invoker=mock_claude_invoker,
            db=mock_db,
        )

        assert stats["skipped"] == 1
        assert stats["api_calls"] == 0

    def test_retries_when_analyzed_by_claude_text(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """analyzed_by='claude_text' is degraded — re-analyze (don't skip)."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_db.get_listing_by_id.return_value = {"analyzed_by": "claude_text"}

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)
            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
            )

        assert stats["skipped"] == 0
        # The mock returns a result, so it counts as analyzed
        mock_analyze.assert_called_once()

    def test_skips_legacy_analyzed_by_claude(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """Legacy 'claude' tag (pre-migration-015) is treated as complete.

        Other users' historic listings carry analyzed_by='claude' and we
        deliberately don't want their pipelines to re-analyze and burn
        shared Claude quota. Only listings explicitly retagged to
        'claude_text' should be eligible for re-analysis.
        """
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_db.get_listing_by_id.return_value = {"analyzed_by": "claude"}

        stats = run_claude_analysis(
            listings=[sample_listing],
            claude_invoker=mock_claude_invoker,
            db=mock_db,
        )

        assert stats["skipped"] == 1
        assert stats["api_calls"] == 0

    def test_retries_when_analyzed_by_heuristic(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """Listings with analyzed_by='heuristic' should be re-analyzed (was a fallback)."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_db.get_listing_by_id.return_value = {"analyzed_by": "heuristic"}

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)

            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
            )

        assert stats["analyzed"] == 1
        assert stats["skipped"] == 0

    def test_analyzes_when_analyzed_by_null(
        self, mock_db, mock_claude_invoker, sample_listing
    ):
        """Listings with analyzed_by=None should be analyzed (never attempted)."""
        from src.pipeline.claude_analysis_phase import run_claude_analysis

        mock_db.get_listing_by_id.return_value = None

        with patch(
            "src.pipeline.claude_analysis_phase.analyze_single_listing"
        ) as mock_analyze:
            mock_analyze.return_value = (sample_listing, MagicMock(), False, None, None)

            stats = run_claude_analysis(
                listings=[sample_listing],
                claude_invoker=mock_claude_invoker,
                db=mock_db,
            )

        assert stats["analyzed"] == 1
