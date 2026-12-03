# tests/test_pipeline_user_search.py
"""Tests for user-specific search areas."""

from unittest.mock import patch

from src.weekly_pipeline import WeeklyPipeline


def test_dana_searches_oakdale_corridor():
    """Dana's pipeline searches Oakdale, Riverton, Fairview, etc."""
    with patch("src.weekly_pipeline.Database"):
        with patch("src.weekly_pipeline.SheetsClient"):
            with patch("src.weekly_pipeline.DriveClient"):
                with patch("src.weekly_pipeline.EmailSender"):
                    pipeline = WeeklyPipeline(user_id="dana", test_mode=True)

    assert "Oakdale" in pipeline.target_cities
    assert "Springfield" in pipeline.target_cities
    # Kim's areas should NOT be in Dana's search
    assert "Midtown" not in pipeline.target_cities


def test_kim_searches_oakdale_and_vista():
    """Kim's pipeline searches Oakdale and Vista."""
    with patch("src.weekly_pipeline.Database"):
        with patch("src.weekly_pipeline.SheetsClient"):
            with patch("src.weekly_pipeline.DriveClient"):
                with patch("src.weekly_pipeline.EmailSender"):
                    pipeline = WeeklyPipeline(user_id="kim", test_mode=True)

    assert "Oakdale" in pipeline.target_cities
    assert "Vista" in pipeline.target_cities
    # Springfield is Dana-specific
    assert "Springfield" not in pipeline.target_cities
