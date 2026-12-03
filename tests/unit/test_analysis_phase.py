# tests/unit/test_analysis_phase.py
"""Unit tests for the analysis phase module."""

from unittest.mock import MagicMock

import pytest

from src.models.listing import Listing


class TestAnalyzeListingWithHeuristics:
    """Tests for analyze_listing_with_heuristics function."""

    def test_heuristic_analysis_fenced_yard(self):
        """Heuristic should detect fenced yard and give high dog score."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Oakdale",
            title="House with yard",
            description="Beautiful fenced backyard perfect for dogs",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.dog.score >= 4
        assert result.dog.yard_fenced is True
        assert result.analyzed_by == "heuristic"

    def test_heuristic_analysis_no_pets(self):
        """Heuristic should detect no pets policy and give low dog score."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Studio apartment",
            description="Newly renovated. No pets allowed.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.dog.score < 10  # No pets = very low score (1-100 scale)
        assert result.dog.has_yard is False
        assert result.analyzed_by == "heuristic"

    def test_heuristic_analysis_rural_city_bonus(self):
        """Heuristic should give rural city bonus even without other indicators."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="456 Ranch Rd",
            city="Oakdale",  # Rural city
            title="Cozy home",
            description="Small home in quiet neighborhood.",
        )
        result = analyze_listing_with_heuristics(listing)

        # Rural city should give at least 40 (1-100 scale)
        assert result.dog.score >= 40
        assert result.analyzed_by == "heuristic"

    def test_heuristic_analysis_pet_friendly(self):
        """Heuristic should detect pet friendly indicator."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="789 Oak Ave",
            city="Fairview",
            title="Pet friendly apartment",
            description="Welcome pets! Great community.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.dog.score >= 40  # Pet friendly indicator (1-100 scale)
        assert result.analyzed_by == "heuristic"


class TestEstimateAesthetics:
    """Tests for _estimate_aesthetics function."""

    def test_aesthetics_positive_keywords(self):
        """Aesthetics should score higher with positive keywords."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Stunning renovated home",
            description="Beautiful hardwood floors, modern kitchen with granite counters.",
        )
        result = analyze_listing_with_heuristics(listing)

        # Should be higher than default (50) on 1-100 scale
        assert result.aesthetics >= 60

    def test_aesthetics_negative_keywords(self):
        """Aesthetics should score lower with negative keywords."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Dated unit",
            description="Old carpet, needs work. As-is condition.",
        )
        result = analyze_listing_with_heuristics(listing)

        # Should be lower than default (50) on 1-100 scale
        assert result.aesthetics <= 40

    def test_aesthetics_with_images(self):
        """Aesthetics should get bonus for having images."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Nice apartment",
            description="Standard apartment.",
            image_urls=("img1.jpg", "img2.jpg"),  # Has images
        )
        result = analyze_listing_with_heuristics(listing)

        # Should get +1 for having images (baseline 3 + 1 = 4)
        assert result.aesthetics >= 4


class TestDetectScamHeuristics:
    """Tests for _detect_scam_heuristics function."""

    def test_scam_detection_wire_transfer(self):
        """Should detect wire transfer as scam indicator."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Great deal!",
            description="Please send money via wire transfer to reserve.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.scam.is_scam is True
        assert result.scam.reason is not None
        assert "wire transfer" in result.scam.reason.lower()

    def test_scam_detection_suspiciously_low_price(self):
        """Should detect suspiciously low price as scam indicator."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="San Diego",  # Not a rural area where low prices are normal
            price=500,  # Very low for San Diego
            title="Amazing deal",
            description="Nice apartment downtown.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.scam.is_scam is True
        assert result.scam.reason is not None
        assert "low" in result.scam.reason.lower()

    def test_scam_detection_out_of_country(self):
        """Should detect 'out of country' as scam indicator."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Available now",
            description="I'm out of country but can mail you the keys.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.scam.is_scam is True
        assert result.scam.reason is not None
        assert "out of country" in result.scam.reason.lower()

    def test_scam_detection_normal_listing(self):
        """Should not flag normal listing as scam."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            price=1800,
            title="Nice 2BR apartment",
            description="Spacious 2 bedroom apartment. Call to schedule a showing.",
        )
        result = analyze_listing_with_heuristics(listing)

        assert result.scam.is_scam is False

    def test_scam_detection_low_price_ok_in_rural(self):
        """Should allow lower prices in rural areas like Oakdale."""
        from src.pipeline.analysis_phase import analyze_listing_with_heuristics

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Oakdale",  # Rural area - lower prices expected
            price=700,  # Lower price acceptable here
            title="Cozy cottage",
            description="Small cottage on ranch property.",
        )
        result = analyze_listing_with_heuristics(listing)

        # Low price should NOT trigger scam for Oakdale
        assert result.scam.is_scam is False


class TestAnalyzeListingWithClaude:
    """Tests for analyze_listing_with_claude function."""

    def test_claude_analysis_with_images(self):
        """Should call Claude's image analysis when images provided."""
        from src.pipeline.analysis_phase import analyze_listing_with_claude

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Nice place",
            description="A nice apartment.",
        )

        mock_invoker = MagicMock()
        mock_invoker.analyze_listing_images.return_value = {
            "dog_score": 4,
            "dog_notes": "Has a fenced backyard",
            "aesthetics": 4,
            "is_scam": False,
            "scam_reason": None,
        }

        result, utilities = analyze_listing_with_claude(
            listing, image_paths=["/path/to/image.jpg"], invoker=mock_invoker
        )

        assert result.dog.score == 4
        assert result.dog.yard_fenced is True  # 'fenced' in notes
        assert result.aesthetics == 4
        assert result.analyzed_by == "claude"
        mock_invoker.analyze_listing_images.assert_called_once()

    def test_claude_analysis_without_images(self):
        """Should call Claude's description-only analysis when no images."""
        from src.pipeline.analysis_phase import analyze_listing_with_claude

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Nice place",
            description="A nice apartment with yard.",
        )

        mock_invoker = MagicMock()
        mock_invoker.analyze_description_only.return_value = {
            "dog_score": 3,
            "dog_notes": "Has yard mentioned",
            "aesthetics": 3,
            "is_scam": False,
            "scam_reason": None,
        }

        result, utilities = analyze_listing_with_claude(
            listing,
            image_paths=[],  # No images
            invoker=mock_invoker,
        )

        assert result.dog.score == 3
        assert result.dog.has_yard is True  # 'yard' in notes
        assert result.analyzed_by == "claude"
        mock_invoker.analyze_description_only.assert_called_once()

    def test_claude_analysis_fallback_to_heuristics(self):
        """Should fall back to heuristics if Claude returns None."""
        from src.pipeline.analysis_phase import analyze_listing_with_claude

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Nice place",
            description="A nice apartment with fenced yard.",
        )

        mock_invoker = MagicMock()
        mock_invoker.analyze_listing_images.return_value = None  # Claude fails

        # Should raise so caller can handle fallback and track via analyzed_by
        with pytest.raises(RuntimeError, match="Claude returned no result"):
            analyze_listing_with_claude(
                listing, image_paths=["/path/to/image.jpg"], invoker=mock_invoker
            )

    def test_claude_analysis_detects_scam(self):
        """Should properly handle scam detection from Claude."""
        from src.pipeline.analysis_phase import analyze_listing_with_claude

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            title="Too good to be true",
            description="Amazing deal!",
        )

        mock_invoker = MagicMock()
        mock_invoker.analyze_listing_images.return_value = {
            "dog_score": 2,
            "dog_notes": "No yard info",
            "aesthetics": 2,
            "is_scam": True,
            "scam_reason": "Price too low for area, suspicious language",
        }

        result, utilities = analyze_listing_with_claude(
            listing, image_paths=["/path/to/image.jpg"], invoker=mock_invoker
        )

        assert result.scam.is_scam is True
        assert result.scam.reason == "Price too low for area, suspicious language"
        assert result.scam.confidence == 0.8  # Default confidence for scam

    def test_claude_analysis_includes_value_score(self):
        """Claude analysis should include value_score in result."""
        from src.pipeline.analysis_phase import analyze_listing_with_claude

        listing = Listing(
            url="http://example.com",
            address="123 Main St",
            city="Springfield",
            price=1500,
            sqft=600,
            title="Nice place",
            description="A nice apartment.",
        )

        mock_invoker = MagicMock()
        mock_invoker.analyze_listing_images.return_value = {
            "dog_score": 4,
            "dog_notes": "Has a fenced backyard",
            "aesthetics": 4,
            "value_score": 5,
            "value_notes": "Great deal for the area",
            "is_scam": False,
            "scam_reason": None,
        }

        result, _ = analyze_listing_with_claude(
            listing, image_paths=["/path/to/image.jpg"], invoker=mock_invoker
        )

        assert result.value_score == 5


class TestFindListingImages:
    """Tests for _find_listing_images function."""

    def test_find_listing_images_no_limit(self):
        """Should find all images, not limited to 5."""
        import tempfile
        from pathlib import Path

        from src.pipeline.analysis_phase import _find_listing_images

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create 20 fake images
            # Note: _find_listing_images uses address as-is (only replaces / and \)
            listing_dir = Path(tmpdir) / "123 Main St"
            listing_dir.mkdir()
            for i in range(20):
                (listing_dir / f"{i}.jpg").touch()

            listing = Listing(
                url="http://example.com", address="123 Main St", city="Test"
            )
            images = _find_listing_images(listing, Path(tmpdir))

            assert len(images) == 20  # All 20, not capped at 5

    def test_find_listing_images_sorted(self):
        """Should return images in sorted order."""
        import tempfile
        from pathlib import Path

        from src.pipeline.analysis_phase import _find_listing_images

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create images with names that would sort differently if not sorted
            # Note: _find_listing_images uses address as-is (only replaces / and \)
            listing_dir = Path(tmpdir) / "456 Oak Ave"
            listing_dir.mkdir()
            for name in ["9.jpg", "10.jpg", "1.jpg", "2.jpg"]:
                (listing_dir / name).touch()

            listing = Listing(
                url="http://example.com", address="456 Oak Ave", city="Test"
            )
            images = _find_listing_images(listing, Path(tmpdir))

            # Extract just filenames for comparison
            filenames = [Path(p).name for p in images]
            assert filenames == sorted(filenames)
