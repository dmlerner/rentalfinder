# tests/unit/test_claude_prompts.py


def test_render_listing_analysis_prompt():
    """Should render listing analysis prompt with all placeholders filled."""
    from src.claude_prompts import render_listing_analysis_prompt

    listing = {
        "address": "123 Test St",
        "city": "Springfield",
        "price": 1800,
        "beds": 2,
        "baths": 1,
        "sqft": 900,
        "noise_score": 75,
        "commute_work": 15,
        "commute_oakdale": 30,
        "commute_pine_hills": 45,
        "description": "Nice place with yard",
    }

    result = render_listing_analysis_prompt(listing, 5)

    assert "123 Test St" in result
    assert "Springfield" in result
    assert "1800" in result
    assert "5 photos" in result or "5" in result
    assert "large active dog" in result.lower()


def test_render_email_prompt():
    """Should render email prompt with top picks."""
    from src.claude_prompts import render_email_prompt

    picks = [
        {
            "Address": "123 Test St",
            "Price": "1800",
            "Beds": "2",
            "Baths": "1",
            "Dog Score": "4",
            "Dog Notes": "Has fenced yard",
            "Aesthetics": "3",
            "Commute Work": "15",
            "URL": "http://example.com",
        }
    ]

    result = render_email_prompt(picks, 50, "http://sheets.google.com/xxx")

    assert "123 Test St" in result
    assert "large active dog" in result.lower()
    assert "http://sheets.google.com/xxx" in result


def test_render_email_prompt_no_picks():
    """Should handle case with no top picks."""
    from src.claude_prompts import render_email_prompt

    result = render_email_prompt([], 50, "http://sheets.google.com/xxx")

    assert "No standout listings" in result
