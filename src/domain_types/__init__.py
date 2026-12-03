"""Domain types for the rental finder.

Uses NewType for type-safe aliases and dataclasses for structured data.
These provide compile-time type safety without runtime overhead.

Export all domain types from the package so they can be imported as:
    from src.types import Dollars, Minutes, Score, Url
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from functools import total_ordering
from typing import NewType, TypedDict

# Re-export Result types from submodule
from .result import Err, Ok, Result

__all__ = [
    # Result types
    "Result",
    "Ok",
    "Err",
    # NewType aliases - Identifiers
    "ListingId",
    "UserId",
    "SpreadsheetId",
    "SheetName",
    # NewType aliases - Paths
    "CredentialsPath",
    "DbPath",
    "CachePath",
    # NewType aliases - URLs
    "Url",
    "DriveUrl",
    "ImageUrl",
    # NewType aliases - Location
    "ZipCode",
    "CensusTrack",
    # NewType aliases - Values
    "Score",
    "Dollars",
    "Minutes",
    # Value types
    "MonthlyRent",
    "SquareFeet",
    "CommuteDuration",
    # Dataclasses
    "Address",
    "Coordinates",
    "PriceRange",
    "CommuteTimes",
    "NoiseData",
    "Demographics",
    "UtilityStatus",
    # Bounded types
    "Score1To5",
    "OptionalScore",
    # Collection types
    "ImageUrls",
    # Enums
    "RatingCategory",
    "ListingSource",
    "ListingType",
    "ListingMode",
    "NoiseLevel",
    "UtilityValue",
    # TypedDicts
    "PhaseStats",
    "AnalysisPhaseStats",
]


@total_ordering
@dataclass(frozen=True, slots=True)
class Score1To5:
    """A score bounded between 1 and 5.

    Replaces raw int for dog_score, aesthetics, value_score, etc.
    Enforces constraints at construction time.
    """

    value: int

    def __post_init__(self):
        if not 1 <= self.value <= 5:
            raise ValueError(f"Score must be between 1 and 5, got {self.value}")

    def __int__(self) -> int:
        return self.value

    def __lt__(self, other: "Score1To5") -> bool:
        if not isinstance(other, Score1To5):
            return NotImplemented
        return self.value < other.value

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Score1To5):
            return NotImplemented
        return self.value == other.value

    def __hash__(self) -> int:
        return hash(self.value)


@dataclass(frozen=True, slots=True)
class OptionalScore:
    """A score that may or may not be present.

    Avoids Score1To5 | None pattern by making absence explicit.
    """

    _value: Score1To5 | None

    @classmethod
    def of(cls, value: int) -> "OptionalScore":
        """Create present score from int."""
        return cls(_value=Score1To5(value))

    @classmethod
    def absent(cls) -> "OptionalScore":
        """Create absent score."""
        return cls(_value=None)

    @classmethod
    def from_int(cls, value: int | None) -> "OptionalScore":
        """Factory for legacy int | None values."""
        if value is None:
            return cls.absent()
        return cls.of(value)

    @property
    def is_present(self) -> bool:
        return self._value is not None

    @property
    def is_absent(self) -> bool:
        return self._value is None

    @property
    def value(self) -> Score1To5:
        """Get the score. Raises if absent."""
        if self._value is None:
            raise ValueError("OptionalScore has no value")
        return self._value

    def get_or(self, default: Score1To5) -> Score1To5:
        """Get value or return default if absent."""
        return self._value if self._value is not None else default


class RatingCategory(Enum):
    """User rating categories for listings.

    Replaces arbitrary string ratings with a fixed set.
    """

    FAVORITE = "favorite"
    INTERESTED = "interested"
    MAYBE = "maybe"
    NOT_INTERESTED = "not_interested"
    CONTACTED = "contacted"
    APPLIED = "applied"
    TOURING = "touring"
    REJECTED = "rejected"  # Landlord rejected us

    @classmethod
    def from_string(cls, value: str) -> "RatingCategory":
        """Parse rating from string, case-insensitive."""
        normalized = value.lower().replace(" ", "_").replace("-", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown rating: {value}")

    @property
    def display_name(self) -> str:
        """Human-readable display name."""
        return self.value.replace("_", " ").title()


class ListingSource(Enum):
    """Source website for a listing.

    Replaces arbitrary source strings with known sources.
    """

    ZILLOW = "zillow"
    CRAIGSLIST = "craigslist"
    APARTMENTS_COM = "apartments.com"
    TRULIA = "trulia"
    HOTPADS = "hotpads"

    @classmethod
    def from_url(cls, url: str) -> "ListingSource":
        """Detect source from listing URL."""
        url_lower = url.lower()
        if "zillow.com" in url_lower:
            return cls.ZILLOW
        if "craigslist.org" in url_lower:
            return cls.CRAIGSLIST
        if "apartments.com" in url_lower:
            return cls.APARTMENTS_COM
        if "trulia.com" in url_lower:
            return cls.TRULIA
        if "hotpads.com" in url_lower:
            return cls.HOTPADS
        raise ValueError(f"Unknown source for URL: {url}")


class ListingType(Enum):
    """Type of listing entry.

    Distinguishes individual units from building pages.
    """

    LISTING = "listing"  # Individual rental listing
    UNIT = "unit"  # Specific unit in a building
    BUILDING = "building"  # Building page with multiple units

    @property
    def is_single_unit(self) -> bool:
        """Check if this is a single rentable unit."""
        return self in (ListingType.LISTING, ListingType.UNIT)


class ListingMode(Enum):
    """Whether a listing is for rent or for sale."""

    RENT = "rent"
    BUY = "buy"

    @classmethod
    def from_string(cls, value: str) -> "ListingMode":
        """Parse listing mode from string."""
        normalized = value.lower().replace(" ", "_").replace("-", "_")
        if normalized in ("rent", "rental", "for_rent"):
            return cls.RENT
        if normalized in ("buy", "sale", "for_sale", "purchase"):
            return cls.BUY
        raise ValueError(f"Unknown listing mode: {value}")

    @property
    def is_rental(self) -> bool:
        return self == ListingMode.RENT

    @property
    def is_purchase(self) -> bool:
        return self == ListingMode.BUY


class NoiseLevel(Enum):
    """Noise level from HowLoud.

    Replaces raw string noise levels.
    """

    VERY_QUIET = "very_quiet"
    QUIET = "quiet"
    MODERATE = "moderate"
    NOISY = "noisy"
    VERY_NOISY = "very_noisy"

    @classmethod
    def from_string(cls, value: str) -> "NoiseLevel":
        """Parse from HowLoud level string."""
        normalized = value.lower().replace(" ", "_").replace("-", "_")
        for member in cls:
            if member.value == normalized:
                return member
        raise ValueError(f"Unknown noise level: {value}")

    def is_acceptable(self, prefer_quiet: bool = True) -> bool:
        """Check if noise level is acceptable given preference."""
        if prefer_quiet:
            return self in (NoiseLevel.VERY_QUIET, NoiseLevel.QUIET)
        return self in (NoiseLevel.VERY_QUIET, NoiseLevel.QUIET, NoiseLevel.MODERATE)


class UtilityValue(Enum):
    """Whether a utility is included in rent.

    Replaces the bool | None antipattern with explicit states.
    """

    INCLUDED = "included"  # Landlord pays
    TENANT_PAYS = "tenant"  # Tenant pays
    UNKNOWN = "unknown"  # Not specified

    @classmethod
    def from_bool(cls, value: bool | None) -> "UtilityValue":
        """Convert legacy bool | None to enum."""
        if value is True:
            return cls.INCLUDED
        elif value is False:
            return cls.TENANT_PAYS
        return cls.UNKNOWN

    def to_bool(self) -> bool | None:
        """Convert to legacy bool for backwards compatibility."""
        if self == UtilityValue.INCLUDED:
            return True
        elif self == UtilityValue.TENANT_PAYS:
            return False
        return None


# Identifiers - distinct types to prevent mixing up IDs
ListingId = NewType("ListingId", str)
UserId = NewType("UserId", str)
SpreadsheetId = NewType("SpreadsheetId", str)
SheetName = NewType("SheetName", str)

# Paths
CredentialsPath = NewType("CredentialsPath", str)
DbPath = NewType("DbPath", str)
CachePath = NewType("CachePath", str)

# URLs
Url = NewType("Url", str)
DriveUrl = NewType("DriveUrl", str)
ImageUrl = NewType("ImageUrl", str)

# Location
ZipCode = NewType("ZipCode", str)
CensusTrack = NewType("CensusTrack", str)

# Scores (1-5 scale)
Score = NewType("Score", int)

# Money
Dollars = NewType("Dollars", int)

# Time
Minutes = NewType("Minutes", int)


@total_ordering
@dataclass(frozen=True, slots=True)
class MonthlyRent:
    """Monthly rent amount in dollars.

    Provides validation and formatting for rental prices.
    """

    amount: int

    def __post_init__(self):
        if self.amount < 0:
            raise ValueError(f"Rent cannot be negative: {self.amount}")

    def __str__(self) -> str:
        return f"${self.amount:,}"

    @property
    def display(self) -> str:
        """Format for UI display."""
        return f"${self.amount:,}/mo"

    def within_budget(self, target: int, max_budget: int) -> bool:
        """Check if rent is within budget."""
        return self.amount <= max_budget

    def __lt__(self, other: "MonthlyRent") -> bool:
        if not isinstance(other, MonthlyRent):
            return NotImplemented
        return self.amount < other.amount

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, MonthlyRent):
            return NotImplemented
        return self.amount == other.amount

    def __hash__(self) -> int:
        return hash(self.amount)


@total_ordering
@dataclass(frozen=True, slots=True)
class SquareFeet:
    """Square footage of a rental unit.

    Provides validation and range checking.
    """

    value: int

    def __post_init__(self):
        if self.value < 0:
            raise ValueError(f"Square footage cannot be negative: {self.value}")

    def __str__(self) -> str:
        return f"{self.value:,} sqft"

    def in_range(self, min_sqft: int, max_sqft: int) -> bool:
        """Check if sqft is in desired range.

        max_sqft of 0 means no upper limit.
        """
        if self.value < min_sqft:
            return False
        if max_sqft > 0 and self.value > max_sqft:
            return False
        return True

    def __lt__(self, other: "SquareFeet") -> bool:
        if not isinstance(other, SquareFeet):
            return NotImplemented
        return self.value < other.value

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SquareFeet):
            return NotImplemented
        return self.value == other.value

    def __hash__(self) -> int:
        return hash(self.value)


@total_ordering
@dataclass(frozen=True, slots=True)
class CommuteDuration:
    """Commute time in minutes.

    Provides validation and formatting.
    """

    minutes: float

    def __post_init__(self):
        if self.minutes < 0:
            raise ValueError(f"Commute duration cannot be negative: {self.minutes}")

    @property
    def display(self) -> str:
        """Format for UI display."""
        if self.minutes < 60:
            return f"{int(self.minutes)} min"
        hours = int(self.minutes // 60)
        mins = int(self.minutes % 60)
        return f"{hours}h {mins}m"

    def is_acceptable(self, max_minutes: float) -> bool:
        """Check if commute is within acceptable threshold."""
        return self.minutes <= max_minutes

    def __lt__(self, other: "CommuteDuration") -> bool:
        if not isinstance(other, CommuteDuration):
            return NotImplemented
        return self.minutes < other.minutes

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, CommuteDuration):
            return NotImplemented
        return self.minutes == other.minutes

    def __hash__(self) -> int:
        return hash(self.minutes)


@dataclass(frozen=True, slots=True)
class Address:
    """Street address with city, state, zip."""

    street: str
    city: str
    state: str = "CA"
    zip_code: str | None = None

    def __str__(self) -> str:
        parts = [self.street, self.city, self.state]
        if self.zip_code:
            parts.append(self.zip_code)
        return ", ".join(parts)

    @property
    def full(self) -> str:
        """Full address string."""
        return str(self)


@dataclass(frozen=True, slots=True)
class Coordinates:
    """GPS coordinates."""

    lat: float
    lon: float

    def as_tuple(self) -> tuple[float, float]:
        return (self.lat, self.lon)


@dataclass(frozen=True, slots=True)
class PriceRange:
    """Price range for listings with min/max."""

    min_price: Dollars
    max_price: Dollars

    @property
    def midpoint(self) -> Dollars:
        return Dollars((self.min_price + self.max_price) // 2)


@dataclass(frozen=True, slots=True)
class CommuteTimes:
    """Commute times to various destinations."""

    work_minutes: Minutes | None = None
    oakdale_minutes: Minutes | None = None
    pine_hills_minutes: Minutes | None = None


@dataclass(frozen=True, slots=True)
class NoiseData:
    """Noise score data from HowLoud.

    Uses typed enums instead of raw primitives.
    """

    score: OptionalScore = field(default_factory=OptionalScore.absent)
    level: NoiseLevel | None = None
    traffic_score: OptionalScore = field(default_factory=OptionalScore.absent)

    @classmethod
    def from_raw(
        cls,
        score: int | None = None,
        level: str | None = None,
        traffic_score: int | None = None,
    ) -> "NoiseData":
        """Factory from raw HowLoud API values.

        HowLoud returns 0-100 scores. We convert to 1-5 scale.
        """
        def scale_score(raw: int | None) -> OptionalScore:
            if raw is None:
                return OptionalScore.absent()
            # Convert 0-100 to 1-5 (higher is quieter in HowLoud)
            scaled = max(1, min(5, (raw // 20) + 1))
            return OptionalScore.of(scaled)

        parsed_level = None
        if level:
            try:
                parsed_level = NoiseLevel.from_string(level)
            except ValueError:
                pass

        return cls(
            score=scale_score(score),
            level=parsed_level,
            traffic_score=scale_score(traffic_score),
        )


@dataclass(frozen=True, slots=True)
class Demographics:
    """Census demographics data."""

    tract: CensusTrack | None = None
    white_pct: float | None = None
    black_pct: float | None = None
    asian_pct: float | None = None
    hispanic_pct: float | None = None


@dataclass(frozen=True, slots=True)
class UtilityStatus:
    """Which utilities are included in rent.

    Uses UtilityValue enum instead of bool | None.
    """

    water: UtilityValue = UtilityValue.UNKNOWN
    trash: UtilityValue = UtilityValue.UNKNOWN
    gas: UtilityValue = UtilityValue.UNKNOWN
    electric: UtilityValue = UtilityValue.UNKNOWN
    sewer: UtilityValue = UtilityValue.UNKNOWN
    internet: UtilityValue = UtilityValue.UNKNOWN

    @property
    def all_included(self) -> bool:
        """Check if all utilities are included."""
        return all(
            u == UtilityValue.INCLUDED
            for u in [self.water, self.trash, self.gas, self.electric, self.sewer]
        )

    @property
    def count_included(self) -> int:
        """Count how many utilities are included."""
        return sum(
            1 for u in [
                self.water, self.trash, self.gas,
                self.electric, self.sewer, self.internet
            ]
            if u == UtilityValue.INCLUDED
        )

    @classmethod
    def from_bools(
        cls,
        water: bool | None = None,
        trash: bool | None = None,
        gas: bool | None = None,
        electric: bool | None = None,
        sewer: bool | None = None,
        internet: bool | None = None,
    ) -> "UtilityStatus":
        """Factory for legacy bool | None values."""
        return cls(
            water=UtilityValue.from_bool(water),
            trash=UtilityValue.from_bool(trash),
            gas=UtilityValue.from_bool(gas),
            electric=UtilityValue.from_bool(electric),
            sewer=UtilityValue.from_bool(sewer),
            internet=UtilityValue.from_bool(internet),
        )


class PhaseStats(TypedDict, total=False):
    """Statistics returned by a pipeline phase.

    Replaces dict[str, Any] for phase return values.
    """

    processed: int
    skipped: int
    errors: list[str]
    api_calls: int
    cached: int
    new: int
    updated: int


class AnalysisPhaseStats(TypedDict):
    """Statistics from Claude analysis phase.

    More specific than PhaseStats for analysis results.
    """

    analyzed: int
    scams_detected: int
    errors: list[str]
    skipped: int
    api_calls: int


@dataclass(frozen=True, slots=True)
class ImageUrls:
    """Collection of listing image URLs.

    Handles serialization to/from comma-separated strings for DB storage.
    """

    _urls: tuple[str, ...]

    @classmethod
    def from_list(cls, urls: list[str] | None) -> "ImageUrls":
        """Create from list of URLs."""
        if not urls:
            return cls(_urls=())
        return cls(_urls=tuple(u.strip() for u in urls if u.strip()))

    @classmethod
    def from_string(cls, value: str | None) -> "ImageUrls":
        """Create from comma-separated string."""
        if not value or not value.strip():
            return cls(_urls=())
        return cls(_urls=tuple(u.strip() for u in value.split(",") if u.strip()))

    def to_string(self) -> str:
        """Serialize to comma-separated string for DB."""
        return ",".join(self._urls)

    @property
    def is_empty(self) -> bool:
        return len(self._urls) == 0

    @property
    def first(self) -> str:
        """Get first image URL."""
        if self.is_empty:
            raise ValueError("ImageUrls has no images")
        return self._urls[0]

    def __len__(self) -> int:
        return len(self._urls)

    def __getitem__(self, index: int) -> str:
        return self._urls[index]

    def __iter__(self) -> Iterator[str]:
        return iter(self._urls)


# =============================================================================
# MIGRATION GUIDE
# =============================================================================
#
# Old Type                 -> New Type
# -----------------------------------------------------------------
# bool | None (utilities)  -> UtilityValue enum
# int (score 1-5)          -> Score1To5
# int | None (score)       -> OptionalScore
# str (rating)             -> RatingCategory enum
# str (source)             -> ListingSource enum
# str (noise level)        -> NoiseLevel enum
# str (listing type)       -> ListingType enum
# int (price)              -> MonthlyRent
# int (sqft)               -> SquareFeet
# float (minutes)          -> CommuteDuration
# tuple[str,...] | None    -> ImageUrls
# dict[str, Any] (stats)   -> PhaseStats / AnalysisPhaseStats
#
# USAGE PATTERNS:
#
# # Convert legacy bool | None:
# status = UtilityStatus.from_bools(water=True, gas=None)
#
# # Create bounded score:
# score = Score1To5(4)  # Raises if not 1-5
#
# # Handle optional scores:
# opt = OptionalScore.from_int(db_row.get("dog_score"))
# if opt.is_present:
#     use_score(opt.value)
#
# # Parse noise data:
# noise = NoiseData.from_raw(score=72, level="quiet")
#
# # Format for display:
# rent = MonthlyRent(1500)
# print(rent.display)  # "$1,500/mo"
