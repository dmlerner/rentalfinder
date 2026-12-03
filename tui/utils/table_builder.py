"""Build table rows with gradient-colored values for the TUI."""

from typing import Any

from tui.utils.formatting import (
    compute_min_max,
    get_gradient_color,
    strip_city_zip_from_address,
)


class TableDataBuilder:
    """Builds formatted table data from listings with gradient coloring."""

    def __init__(self, listings: list[dict[str, Any]], image_counts: dict[str, int] = None):
        """
        Initialize with listings data.

        Args:
            listings: List of listing dictionaries
            image_counts: Optional dict mapping listing_id to downloaded image count
        """
        self.listings = listings
        self.image_counts = image_counts or {}
        self._compute_ranges()

    def _compute_ranges(self):
        """Compute min/max ranges for all gradient-colored columns."""
        self.ranges = {
            "bedrooms": compute_min_max(self.listings, "bedrooms"),
            "price": compute_min_max(self.listings, "price"),
            "sqft": compute_min_max(self.listings, "sqft"),
            "bathrooms": compute_min_max(self.listings, "bathrooms"),
            "noise_score": compute_min_max(self.listings, "noise_score"),
            "drive_time_minutes": compute_min_max(self.listings, "drive_time_minutes"),
            "weather_high_avg": compute_min_max(self.listings, "weather_high_avg"),
            "weather_low_avg": compute_min_max(self.listings, "weather_low_avg"),
            "weather_precipitation_total": compute_min_max(self.listings, "weather_precipitation_total"),
            "weather_rainy_days": compute_min_max(self.listings, "weather_rainy_days"),
        }

        # Calculate price per sqft range
        price_per_sqft_vals = []
        for l in self.listings:
            price = l.get("price")
            sqft = l.get("sqft")
            if price is not None and sqft is not None and sqft > 0:
                price_per_sqft_vals.append(price / sqft)
        if price_per_sqft_vals:
            self.ranges["price_per_sqft"] = (min(price_per_sqft_vals), max(price_per_sqft_vals))
        else:
            self.ranges["price_per_sqft"] = (None, None)

    def _format_rating(self, rating: str | None) -> str:
        """Format rating as colored stars."""
        if rating in ["1", "2", "3", "4", "5"]:
            stars = int(rating)
            if stars <= 2:
                color = "red"
            elif stars == 3:
                color = "yellow"
            else:
                color = "green"
            return f"[{color}]{'' * stars}[/{color}]"
        return ""

    def _format_with_gradient(
        self,
        value: Any,
        range_key: str,
        invert: bool = False,
        format_func=None
    ) -> str:
        """Format a value with gradient color."""
        if value is None:
            return "?"

        min_val, max_val = self.ranges.get(range_key, (None, None))
        color = get_gradient_color(value, min_val, max_val, invert)

        if format_func:
            formatted = format_func(value)
        else:
            formatted = str(value)

        return f"[{color}]{formatted}[/{color}]"

    def build_row(self, listing: dict[str, Any]) -> tuple[list[str], str]:
        """
        Build a single table row from a listing.

        Args:
            listing: Listing dictionary

        Returns:
            Tuple of (row_values, row_key) where row_key is the listing ID
        """
        # Rating
        rating_badge = self._format_rating(listing.get("rating"))

        # Beds (low=bad, high=good) - special case for studio
        bedrooms_val = listing.get("bedrooms")
        if bedrooms_val is not None:
            if bedrooms_val == 0:
                beds = "[red]0[/red]"
            else:
                beds = self._format_with_gradient(bedrooms_val, "bedrooms", invert=False, format_func=lambda x: str(int(x)))
        else:
            beds = "?"

        # Price (low=good, high=bad)
        price_val = listing.get("price")
        if price_val is not None:
            price = self._format_with_gradient(price_val, "price", invert=True, format_func=lambda x: f"${x:,.0f}")
        else:
            price = "?"

        # Price per sqft (low=good, high=bad)
        sqft_val = listing.get("sqft")
        if price_val is not None and sqft_val is not None and sqft_val > 0:
            ppsf = price_val / sqft_val
            price_per_sqft = self._format_with_gradient(ppsf, "price_per_sqft", invert=True, format_func=lambda x: f"${x:.2f}")
        else:
            price_per_sqft = "?"

        # SqFt (low=bad, high=good)
        if sqft_val is not None:
            sqft = self._format_with_gradient(sqft_val, "sqft", invert=False, format_func=lambda x: f"{x:,}")
        else:
            sqft = "?"

        # Bath (low=bad, high=good)
        bath_val = listing.get("bathrooms")
        if bath_val is not None:
            if bath_val == int(bath_val):
                baths = self._format_with_gradient(bath_val, "bathrooms", invert=False, format_func=lambda x: str(int(x)))
            else:
                baths = self._format_with_gradient(bath_val, "bathrooms", invert=False, format_func=lambda x: f"{x:.1f}")
        else:
            baths = "?"

        # Quiet score (high=good)
        noise_val = listing.get("noise_score")
        if noise_val is not None:
            noise_text = self._format_with_gradient(noise_val, "noise_score", invert=False)
        else:
            noise_text = "?"

        # Drive time (low=good)
        drive_val = listing.get("drive_time_minutes")
        if drive_val is not None:
            drive_text = self._format_with_gradient(drive_val, "drive_time_minutes", invert=True, format_func=lambda x: f"{int(x)}m")
        else:
            drive_text = "?"

        # Weather high (low=cool=good)
        weather_high_val = listing.get("weather_high_avg")
        if weather_high_val is not None:
            weather_high_text = self._format_with_gradient(weather_high_val, "weather_high_avg", invert=True, format_func=lambda x: str(int(x)))
        else:
            weather_high_text = "?"

        # Weather low (high=warm=good)
        weather_low_val = listing.get("weather_low_avg")
        if weather_low_val is not None:
            weather_low_text = self._format_with_gradient(weather_low_val, "weather_low_avg", invert=False, format_func=lambda x: str(int(x)))
        else:
            weather_low_text = "?"

        # Precipitation (low=good)
        weather_precip_val = listing.get("weather_precipitation_total")
        if weather_precip_val is not None:
            weather_precip_text = self._format_with_gradient(weather_precip_val, "weather_precipitation_total", invert=True, format_func=lambda x: str(int(x)))
        else:
            weather_precip_text = "?"

        # Rainy days (low=good)
        weather_rainy_val = listing.get("weather_rainy_days")
        if weather_rainy_val is not None:
            weather_rainy_text = self._format_with_gradient(weather_rainy_val, "weather_rainy_days", invert=True, format_func=lambda x: str(int(x)))
        else:
            weather_rainy_text = "?"

        # Address - strip city and zip
        full_address = listing.get("address", "")
        address = strip_city_zip_from_address(full_address)
        city = listing.get("city", "")
        zip_code = listing.get("zip_code", "")

        row = [
            rating_badge,
            price,
            sqft,
            price_per_sqft,
            beds,
            baths,
            noise_text,
            drive_text,
            weather_high_text,
            weather_low_text,
            weather_precip_text,
            weather_rainy_text,
            city,
            address,
            zip_code,
        ]

        return row, str(listing["id"])

    def build_all_rows(self) -> list[tuple[list[str], str]]:
        """Build all table rows."""
        return [self.build_row(listing) for listing in self.listings]
