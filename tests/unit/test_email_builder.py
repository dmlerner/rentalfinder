"""Tests for email builder."""

from src.email_builder import EmailBuilder


def test_build_html_with_picks():
    picks = [
        {
            "Address": "123 Main St",
            "City": "Springfield",
            "Price": "1800",
            "Beds": "2",
            "Baths": "1",
            "Sqft": "900",
            "Dog Score": "4",
            "Dog Notes": "Has yard",
            "Quiet Score": "75",
            "Overall Score": "4.2",
            "URL": "http://example.com/1",
            "Images Link": "http://img.com/1.jpg",
        }
    ]
    html = EmailBuilder.build_html(picks, total_count=10, sheet_url="http://sheet")

    assert "123 Main St" in html
    assert "$1800/mo" in html
    assert "Dog Score: 4" in html


def test_build_html_no_picks():
    html = EmailBuilder.build_html([], total_count=0, sheet_url="http://sheet")
    assert "Slim pickings" in html


def test_build_subject():
    subject = EmailBuilder.build_subject(
        top_count=5, new_count=3, active_count=20, test_mode=True
    )
    assert subject == "[RENTAL-TEST] Dana's Rentals: 5 top, 3 new, 20 active"


def test_build_subject_production():
    subject = EmailBuilder.build_subject(
        top_count=5, new_count=3, active_count=20, test_mode=False
    )
    assert not subject.startswith("[RENTAL-TEST]")


class TestEmailBuilderTwoSections:
    def test_build_html_has_two_sections(self):
        """Email HTML should have 'Best Active' and 'New This Week' sections."""
        best_active = [
            {
                "URL": "https://example.com/1",
                "Address": "123 Main St",
                "City": "Springfield",
                "Price": "1500",
                "Beds": "2",
                "Dog Score": "5",
                "Overall Score": "4",
            },
        ]
        new_unseen = [
            {
                "URL": "https://example.com/2",
                "Address": "456 Oak Ave",
                "City": "Oakdale",
                "Price": "1200",
                "Beds": "1",
                "Dog Score": "3",
                "Overall Score": "3",
            },
        ]

        html = EmailBuilder.build_html_two_sections(
            best_active=best_active,
            new_unseen=new_unseen,
            total_listings=10,
            sheet_url="https://docs.google.com/spreadsheets/d/test",
        )

        assert "Best Active Recommendations" in html
        assert "New This Week" in html
        assert "123 Main St" in html
        assert "456 Oak Ave" in html

    def test_build_subject_two_sections(self):
        """Subject line should mention both best and new counts."""
        subject = EmailBuilder.build_subject_two_sections(
            best_count=3,
            new_count=5,
            active_count=20,
            test_mode=False,
        )

        assert "3 best" in subject.lower() or "3 top" in subject.lower()
        assert "5 new" in subject.lower()
