"""SQLAlchemy models for the rental finder database.

Uses SQLAlchemy 2.0 style with Mapped[] type annotations for proper type checking.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class RatingModel(Base):
    """SQLAlchemy model for user ratings."""

    __tablename__ = "user_ratings"

    listing_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rating: Mapped[str] = mapped_column(String(50), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    rated_date: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, nullable=True
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert model to dictionary."""
        return {
            "listing_id": self.listing_id,
            "rating": self.rating,
            "notes": self.notes,
            "rated_date": self.rated_date,
        }


class ListingModel(Base):
    """SQLAlchemy model for rental listings."""

    __tablename__ = "listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[str | None] = mapped_column(
        String(100), unique=True, index=True, nullable=True
    )
    source: Mapped[str | None] = mapped_column(String(50), nullable=True)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state: Mapped[str | None] = mapped_column(String(10), nullable=True)
    zip_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    bedrooms: Mapped[float | None] = mapped_column(Float, nullable=True)
    bathrooms: Mapped[float | None] = mapped_column(Float, nullable=True)
    sqft: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, index=True, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    amenities: Mapped[str | None] = mapped_column(Text, nullable=True)
    image_urls: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    available_date: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Noise data
    noise_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    noise_level: Mapped[str | None] = mapped_column(String(50), nullable=True)
    traffic_score: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Commute data
    drive_time_minutes: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )  # Work commute
    drive_time_oakdale: Mapped[float | None] = mapped_column(Float, nullable=True)
    drive_time_pine_hills: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    drive_distance_miles: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Flexible commute storage (JSON dict: {"dest_name": {"minutes": N, "miles": M}})
    commute_times: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Claude analysis
    dog_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dog_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    aesthetics: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Canonical 'has this been analyzed?' marker: 'claude' / 'heuristic' / NULL.
    # The legacy `claude_analyzed` BOOL was dropped by migration 013.
    analyzed_by: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Listing age
    days_on_market: Mapped[int | None] = mapped_column(Integer, nullable=True)
    on_market_date: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Contact info
    contact_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # Additional fields
    building_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    utilities_included: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # Legacy field
    drive_folder_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )  # Google Drive folder link
    listing_type: Mapped[str | None] = mapped_column(
        String(50), nullable=True
    )  # "listing", "unit", or "building"
    is_building_page: Mapped[bool | None] = mapped_column(
        Boolean, default=False, nullable=True
    )
    price_min: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )  # For buildings with price ranges
    price_max: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Listing mode: rent vs buy
    listing_mode: Mapped[str | None] = mapped_column(
        String(20), nullable=True, default="rent"
    )  # "rent" or "buy"

    # Building relationship (for units linked to building pages)
    building_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, index=True
    )  # FK to parent building's id

    # Purchase-specific fields (only used when listing_mode='buy')
    hoa_fees: Mapped[float | None] = mapped_column(Float, nullable=True)
    property_tax: Mapped[float | None] = mapped_column(Float, nullable=True)
    year_built: Mapped[int | None] = mapped_column(Integer, nullable=True)
    lot_size_sqft: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Sold-specific fields (only used when listing_mode='sold')
    sold_date: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    sold_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    days_on_market: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_list_price: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Zoned schools from Zillow's assignedSchools/schools payload, JSON-encoded.
    # Each entry: {name, level (Elementary/Middle/High), rating (1-10), distance, type, link, grades}
    schools_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Full raw Apify payload, JSON-encoded. Policy: never drop fetched data.
    # The strongly-typed columns above are a view on top of this; anything we
    # don't yet need (priceHistory, taxHistory, zestimate, originalPhotos array,
    # ...) is still recoverable from here without re-scraping.
    raw_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Individual utility columns (True=included, False=tenant pays, NULL=unknown)
    util_water: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    util_trash: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    util_gas: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    util_electric: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    util_sewer: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    util_internet: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Weather (for future use)
    weather_high_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    weather_low_avg: Mapped[float | None] = mapped_column(Float, nullable=True)
    weather_precipitation_total: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )
    weather_rainy_days: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Demographics (from Census Bureau ACS)
    census_tract: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # GEOID like "06073010100"
    white_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    black_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    asian_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    hispanic_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Timestamps
    first_seen_date: Mapped[date | None] = mapped_column(
        Date, default=date.today, nullable=True
    )
    last_seen_date: Mapped[date | None] = mapped_column(
        Date, default=date.today, onupdate=date.today, nullable=True
    )
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, nullable=True
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now, nullable=True
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert model to dictionary."""
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ListingModel":
        """Create model from dictionary, ignoring unknown keys."""
        valid_keys = {c.name for c in cls.__table__.columns}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered)


class UserAnalysisModel(Base):
    """User-specific analysis of a listing.

    Stores scores and analysis that vary per user (commute times,
    dog suitability for Dana vs no-pets-bonus for Kim, etc.)
    """

    __tablename__ = "user_analysis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    listing_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    # Commute times (user-specific destinations)
    commute_work_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    commute_family_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Scores (1-100 scale)
    dog_score: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )  # Nullable - only for users who care
    dog_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    aesthetics_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quiet_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # User-specific custom scores (JSON blob)
    _custom_scores: Mapped[str | None] = mapped_column(
        "custom_scores", Text, nullable=True
    )

    # Timestamps
    analyzed_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, nullable=True
    )

    @property
    def custom_scores(self) -> dict[str, Any]:
        """Get custom scores as dict."""
        import json

        if self._custom_scores:
            return json.loads(self._custom_scores)
        return {}

    @custom_scores.setter
    def custom_scores(self, value: dict[str, Any]) -> None:
        """Set custom scores from dict."""
        import json

        self._custom_scores = json.dumps(value) if value else None


class PhaseCompletion(Base):
    """Tracks which phases have been completed for each listing.

    Enables safe replay from any stage by tracking per-listing phase completion.
    This prevents wasting API costs on re-processing listings that have already
    been processed.
    """

    __tablename__ = "phase_completions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    listing_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(
        String(50), index=True, nullable=True
    )  # NULL for user-agnostic phases
    phase: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime, default=datetime.now, nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "listing_id", "user_id", "phase", name="unique_phase_completion"
        ),
    )


class UserConfigModel(Base):
    """User configuration stored in database.

    Replaces YAML files as the programmatic config store.
    JSON columns store complex nested data (lists, dicts).
    """

    __tablename__ = "user_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(200), nullable=False)
    sheet_id: Mapped[str] = mapped_column(String(100), nullable=False)
    sheet_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    listing_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="rent")

    # Budget & size
    budget_target: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    budget_max: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_sqft: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_sqft: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Locations
    work_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    family_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    search_areas: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array of city names

    # Complex fields stored as JSON
    preferences: Mapped[str] = mapped_column(Text, nullable=False)  # JSON dict of booleans
    scoring_weights: Mapped[str] = mapped_column(Text, nullable=False)  # JSON dict
    commute_destinations: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array
    demographics_weights: Mapped[str] = mapped_column(Text, nullable=False)  # JSON dict
    sheet_hidden_columns: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON array
    sheet_custom_columns: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON array

    # New fields for zip code discovery
    description: Mapped[str | None] = mapped_column(Text, nullable=True)  # Free-text user description
    zip_codes: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array from Claude discovery

    # Sold-comparable opt-in (only relevant when include_sold_comps=True)
    include_sold_comps: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sold_lookback: Mapped[str] = mapped_column(String(8), nullable=False, default="3m")

    # Property-type filter — when True, only SINGLE_FAMILY listings pass eligibility.
    sfh_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Timestamps
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=True)


def get_engine(db_path: str = "listings.db") -> Engine:
    """Get SQLAlchemy engine."""
    return create_engine(f"sqlite:///{db_path}", echo=False)


def get_session(engine: Engine) -> Session:
    """Get a new session."""
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def init_db(engine: Engine) -> None:
    """Create all tables."""
    Base.metadata.create_all(engine)
