"""Immutable Listing dataclass."""

from dataclasses import asdict, dataclass, replace
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.domain_types import Demographics


class ListingStatus(Enum):
    """Status of a listing."""

    NEW = "NEW"
    AVAILABLE = "AVAILABLE"
    FEATURED = "FEATURED"
    POSSIBLY_STALE = "POSSIBLY STALE"
    UNAVAILABLE = "UNAVAILABLE"


# Keywords that indicate 55+ community
_55_PLUS_KEYWORDS = frozenset(
    [
        "55+",
        "55 +",
        "senior living",
        "seniors only",
        "age restricted",
        "age-restricted",
        "55 and older",
        "active adult",
    ]
)


@dataclass(frozen=True)
class Listing:
    """Immutable listing data."""

    url: str
    address: str
    city: str
    price: int | None = None
    bedrooms: int | None = None
    bathrooms: float | None = None
    sqft: int | None = None
    latitude: float | None = None
    longitude: float | None = None
    title: str | None = None
    description: str | None = None
    amenities: str | None = None
    image_urls: tuple[str, ...] | None = None
    noise_score: int | None = None
    drive_time_minutes: int | None = None
    drive_time_oakdale: int | None = None
    drive_time_pine_hills: int | None = None
    dog_score: int | None = None
    dog_notes: str | None = None
    aesthetics: int | None = None
    overall_score: float | None = None
    status: ListingStatus = ListingStatus.NEW
    first_seen: str | None = None
    last_seen: str | None = None
    days_on_market: int | None = None
    on_market_date: str | None = None
    contact_phone: str | None = None
    contact_name: str | None = None
    contact_email: str | None = None
    zip_code: str | None = None
    building_name: str | None = None
    utilities_included: str | None = None  # Legacy field
    # Individual utilities (True=included, False=tenant pays, None=unknown)
    util_water: bool | None = None
    util_trash: bool | None = None
    util_gas: bool | None = None
    util_electric: bool | None = None
    util_sewer: bool | None = None
    util_internet: bool | None = None
    listing_type: str | None = None  # "listing", "unit", or "building"
    listing_mode: str = "rent"  # "rent" or "buy"
    building_id: int | None = None  # FK to parent building
    # Purchase-specific fields
    hoa_fees: float | None = None
    property_tax: float | None = None
    year_built: int | None = None
    lot_size_sqft: int | None = None
    drive_folder_url: str | None = None  # Google Drive folder link for images
    demographics: "Demographics | None" = None  # Census data
    commute_times: dict[str, Any] | None = None  # Commute times to various destinations
    # GreatSchools assignedSchools payload (JSON-encoded list of dicts with
    # name/level/distance/rating). Used by the schools scorer to look up
    # CAASPP proficiency. None when Zillow didn't return school data.
    schools_json: str | None = None

    def with_price(self, price: int) -> "Listing":
        """Create a new Listing with updated price."""
        return replace(self, price=price)

    def with_details(self, **kwargs) -> "Listing":
        """Create a new Listing with updated fields."""
        return replace(self, **kwargs)

    def is_eligible(self, max_budget: int, target_cities: list[str]) -> bool:
        """Check if listing meets basic eligibility criteria."""
        # City check (if we know the city)
        if self.city and self.city not in target_cities:
            return False
        # Budget check (if we know the price)
        if self.price and self.price > max_budget:
            return False
        # 55+ check
        if self.is_55_plus_community():
            return False
        return True

    def is_55_plus_community(self) -> bool:
        """Check if listing is a 55+ senior community."""
        combined = " ".join(
            filter(
                None, [self.title or "", self.description or "", self.amenities or ""]
            )
        ).lower()
        return any(kw in combined for kw in _55_PLUS_KEYWORDS)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Listing":
        """Create Listing from dictionary (e.g., database row)."""
        # Map status string to enum
        status_str = data.get("status", "NEW")
        try:
            status = ListingStatus(status_str)
        except ValueError:
            status = ListingStatus.NEW

        # Handle image_urls as string or list, convert to tuple
        image_urls = data.get("image_urls")
        if isinstance(image_urls, str):
            # Split comma-separated string into tuple of URLs
            image_urls = (
                tuple(u.strip() for u in image_urls.split(",") if u.strip())
                if image_urls
                else None
            )
        elif isinstance(image_urls, list):
            image_urls = tuple(image_urls) if image_urls else None

        return cls(
            url=data.get("url", ""),
            address=data.get("address", ""),
            city=data.get("city", ""),
            price=data.get("price"),
            bedrooms=data.get("bedrooms"),
            bathrooms=data.get("bathrooms"),
            sqft=data.get("sqft"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            title=data.get("title"),
            description=data.get("description"),
            amenities=data.get("amenities"),
            image_urls=image_urls,
            noise_score=data.get("noise_score"),
            drive_time_minutes=data.get("drive_time_minutes"),
            drive_time_oakdale=data.get("drive_time_oakdale"),
            drive_time_pine_hills=data.get("drive_time_pine_hills"),
            dog_score=data.get("dog_score"),
            dog_notes=data.get("dog_notes"),
            aesthetics=data.get("aesthetics"),
            overall_score=data.get("overall_score"),
            status=status,
            first_seen=data.get("first_seen"),
            last_seen=data.get("last_seen"),
            days_on_market=data.get("days_on_market"),
            on_market_date=data.get("on_market_date"),
            contact_phone=data.get("contact_phone"),
            contact_name=data.get("contact_name"),
            contact_email=data.get("contact_email"),
            zip_code=data.get("zip_code"),
            building_name=data.get("building_name"),
            utilities_included=data.get("utilities_included"),
            util_water=data.get("util_water"),
            util_trash=data.get("util_trash"),
            util_gas=data.get("util_gas"),
            util_electric=data.get("util_electric"),
            util_sewer=data.get("util_sewer"),
            util_internet=data.get("util_internet"),
            listing_type=data.get("listing_type"),
            listing_mode=data.get("listing_mode", "rent"),
            building_id=data.get("building_id"),
            hoa_fees=data.get("hoa_fees"),
            property_tax=data.get("property_tax"),
            year_built=data.get("year_built"),
            lot_size_sqft=data.get("lot_size_sqft"),
            drive_folder_url=data.get("drive_folder_url"),
            demographics=cls._parse_demographics(data),
            commute_times=cls._parse_commute_times(data),
            schools_json=data.get("schools_json"),
        )

    @classmethod
    def _parse_demographics(cls, data: dict[str, Any]) -> "Demographics | None":
        """Parse demographics from dict fields."""
        from src.domain_types import Demographics

        white = data.get("white_pct")
        black = data.get("black_pct")
        asian = data.get("asian_pct")
        hispanic = data.get("hispanic_pct")

        if all(v is None for v in [white, black, asian, hispanic]):
            return None

        return Demographics(
            white_pct=white,
            black_pct=black,
            asian_pct=asian,
            hispanic_pct=hispanic,
        )

    @classmethod
    def _parse_commute_times(cls, data: dict[str, Any]) -> dict[str, Any] | None:
        """Parse commute_times from dict, handling JSON string or dict."""
        import json

        commute_times = data.get("commute_times")
        if commute_times is None:
            return None
        if isinstance(commute_times, dict):
            return commute_times
        if isinstance(commute_times, str):
            try:
                return json.loads(commute_times)
            except json.JSONDecodeError:
                return None
        return None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for serialization."""
        d = asdict(self)
        d["status"] = self.status.value
        return d
