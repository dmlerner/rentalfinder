"""SheetRow model for Google Sheets output.

This dataclass represents a single row in the rental listings sheet.
It maps internal field names to sheet column names.
"""

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from src.models.listing import Listing


@dataclass(frozen=True, slots=True)
class SheetRow:
    """A row in the rental listings sheet.

    Field names are internal; use to_sheet_dict() for sheet column names.
    """

    address: str
    city: str
    url: str
    price: int | None = None
    effective_price: int | None = None
    bedrooms: int | None = None
    bathrooms: float | None = None
    sqft: int | None = None
    zip_code: str | None = None
    dog_score: int | None = None
    aesthetics: int | None = None
    value_score: int | None = None
    overall_score: float | None = None
    noise_score: int | None = None
    commute_work: int | None = None
    commute_oakdale: int | None = None
    status: str = "NEW"
    days_on_market: int | None = None
    notes: str | None = None
    rating: str | None = None
    state: str | None = None
    images_url: str | None = None

    @classmethod
    def from_listing(cls, listing: "Listing") -> "SheetRow":
        """Create SheetRow from Listing dataclass."""
        return cls(
            address=listing.address,
            city=listing.city,
            url=listing.url,
            price=listing.price,
            bedrooms=listing.bedrooms,
            bathrooms=listing.bathrooms,
            sqft=listing.sqft,
            zip_code=listing.zip_code,
            dog_score=listing.dog_score,
            aesthetics=listing.aesthetics,
            overall_score=listing.overall_score,
            noise_score=listing.noise_score,
            commute_work=listing.drive_time_minutes,
            commute_oakdale=listing.drive_time_oakdale,
            status=listing.status.value,
            days_on_market=listing.days_on_market,
            images_url=listing.drive_folder_url,
        )

    def to_sheet_dict(self) -> dict[str, Any]:
        """Convert to dict with sheet column names."""
        def val(v: Any) -> Any:
            return v if v is not None else ""

        return {
            "Address": self.address,
            "City": self.city,
            "Zip": val(self.zip_code),
            "$": val(self.price),
            "Eff$": val(self.effective_price),
            "Bed": val(self.bedrooms),
            "Bath": val(self.bathrooms),
            "Sqft": val(self.sqft),
            "Dog": val(self.dog_score),
            "Look": val(self.aesthetics),
            "Value": val(self.value_score),
            "Score": val(self.overall_score),
            "Quiet": val(self.noise_score),
            "Work": val(self.commute_work),
            "Oakdale": val(self.commute_oakdale),
            "Status": self.status,
            "Days": val(self.days_on_market),
            "URL": self.url,
            "Rating": val(self.rating),
            "State": val(self.state),
            "Images": val(self.images_url),
            "Notes": val(self.notes),
        }
