"""Database layer using SQLAlchemy ORM."""

import json
from datetime import date, datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.models.db_models import (
    ListingModel,
    RatingModel,
    UserConfigModel,
    get_engine,
    get_session,
    init_db,
)
from src.models.listing import Listing
from src.user_config import UserConfig, user_config_to_db_model, user_config_from_db_model


class ListingDatabase:
    """Database interface for rental listings using SQLAlchemy."""

    def __init__(self, db_path: str = "listings.db"):
        self.engine = get_engine(db_path)
        init_db(self.engine)
        self._session: Session | None = None

    @property
    def session(self) -> Session:
        """Get or create session."""
        if self._session is None:
            self._session = get_session(self.engine)
        return self._session

    def _commit(self):
        """Commit and handle errors."""
        try:
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def _deserialize_commute_times(self, row: dict[str, Any]) -> None:
        """Deserialize commute_times from JSON string to dict (in-place)."""
        if row.get("commute_times") and isinstance(row["commute_times"], str):
            try:
                row["commute_times"] = json.loads(row["commute_times"])
            except json.JSONDecodeError:
                row["commute_times"] = {}

    @staticmethod
    def _coerce_dates(data: dict[str, Any]) -> dict[str, Any]:
        """Convert string dates to proper Python date/datetime objects.

        SQLAlchemy Date/DateTime columns reject plain strings.
        """
        date_fields = ("first_seen_date", "last_seen_date", "on_market_date")
        datetime_fields = ("created_at", "updated_at")
        for key in date_fields:
            val = data.get(key)
            if isinstance(val, str):
                try:
                    data[key] = date.fromisoformat(val[:10])
                except ValueError:
                    pass
        for key in datetime_fields:
            val = data.get(key)
            if isinstance(val, str):
                try:
                    data[key] = datetime.fromisoformat(val)
                except ValueError:
                    pass
        return data

    def insert_listing(self, listing: dict[str, Any]) -> bool:
        """
        Insert or update a listing. Returns True if new, False if updated.

        Uses COALESCE-like behavior: only updates fields that have non-None values.
        """
        # Serialize commute_times to JSON string for storage
        if "commute_times" in listing and isinstance(listing["commute_times"], dict):
            listing = listing.copy()  # Don't mutate original
            listing["commute_times"] = json.dumps(listing["commute_times"])

        # Coerce string dates to proper Python date/datetime objects
        listing = self._coerce_dates(listing)

        listing_id = listing.get("listing_id")
        url = listing.get("url")
        current_date = date.today()

        # Find existing listing
        existing = None
        if listing_id:
            existing = (
                self.session.query(ListingModel)
                .filter_by(listing_id=listing_id)
                .first()
            )
        if not existing and url:
            existing = self.session.query(ListingModel).filter_by(url=url).first()

        if existing:
            # Update: only set fields that have values (COALESCE behavior)
            # Skip 'id' to avoid UNIQUE constraint violations when merging records
            for key, value in listing.items():
                if key == "id":
                    continue
                if value is not None and hasattr(existing, key):
                    setattr(existing, key, value)
            existing.last_seen_date = current_date
            existing.updated_at = datetime.now()
            self._commit()
            return False
        else:
            # Insert new - strip 'id' to avoid UNIQUE constraint violations
            listing_data = {k: v for k, v in listing.items() if k != "id"}
            new_listing = ListingModel.from_dict(listing_data)
            new_listing.first_seen_date = current_date
            new_listing.last_seen_date = current_date
            new_listing.created_at = datetime.now()
            new_listing.updated_at = datetime.now()
            self.session.add(new_listing)
            self._commit()
            return True

    def get_listings(
        self,
        city: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        listing_mode: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get listings with optional filters."""
        query = self.session.query(ListingModel)
        if city:
            query = query.filter(ListingModel.city == city)
        if min_price is not None:
            query = query.filter(ListingModel.price >= min_price)
        if max_price is not None:
            query = query.filter(ListingModel.price <= max_price)
        if listing_mode is not None:
            query = query.filter(ListingModel.listing_mode == listing_mode)
        query = query.order_by(ListingModel.created_at.desc())
        results = [l.to_dict() for l in query.all()]
        for row in results:
            self._deserialize_commute_times(row)
        return results

    def get_listings_by_cities(
        self,
        cities: list[str],
        min_price: float | None = None,
        max_price: float | None = None,
    ) -> list[dict[str, Any]]:
        """Get listings filtered by a list of city names."""
        if not cities:
            return []
        query = self.session.query(ListingModel).filter(ListingModel.city.in_(cities))
        if min_price is not None:
            query = query.filter(ListingModel.price >= min_price)
        if max_price is not None:
            query = query.filter(ListingModel.price <= max_price)
        query = query.order_by(ListingModel.price.asc())
        results = [l.to_dict() for l in query.all()]
        for row in results:
            self._deserialize_commute_times(row)
        return results

    def get_listing_by_url(self, url: str) -> dict[str, Any] | None:
        """Get a single listing by URL."""
        listing = self.session.query(ListingModel).filter_by(url=url).first()
        if listing is None:
            return None
        row = listing.to_dict()
        self._deserialize_commute_times(row)
        return row

    def get_listing_by_id(self, listing_id: Any) -> dict[str, Any] | None:
        """Get a single listing by listing_id (str) or database id (int), with rating if available."""
        query = self.session.query(ListingModel, RatingModel).outerjoin(
            RatingModel, ListingModel.id == RatingModel.listing_id
        )
        if isinstance(listing_id, int):
            query = query.filter(ListingModel.id == listing_id)
        else:
            query = query.filter(ListingModel.listing_id == listing_id)

        result = query.first()
        if result is None:
            return None

        listing, rating = result
        row = listing.to_dict()
        self._deserialize_commute_times(row)
        if rating:
            row["rating"] = rating.rating
            row["notes"] = rating.notes
            row["rated_date"] = rating.rated_date
        else:
            row["rating"] = None
            row["notes"] = None
            row["rated_date"] = None
        return row

    def get_listing_as_model(self, url: str) -> Listing | None:
        """Get a listing by URL as Listing dataclass.

        Preferred over get_listing_by_url() which returns dict.
        """
        data = self.get_listing_by_url(url)
        if data is None:
            return None
        return Listing.from_dict(data)

    def get_listings_as_models(
        self,
        city: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
    ) -> list[Listing]:
        """Get listings as Listing dataclasses.

        Preferred over get_listings() which returns list[dict].
        """
        dicts = self.get_listings(city=city, min_price=min_price, max_price=max_price)
        return [Listing.from_dict(d) for d in dicts]

    def delete_listing(self, url: str) -> bool:
        """Delete a listing by URL. Returns True if deleted."""
        listing = self.session.query(ListingModel).filter_by(url=url).first()
        if listing:
            self.session.delete(listing)
            self._commit()
            return True
        return False

    def get_listings_needing_enrichment(self, field: str) -> list[dict[str, Any]]:
        """Get listings missing a specific field."""
        listings = (
            self.session.query(ListingModel)
            .filter(getattr(ListingModel, field) == None)
            .all()
        )
        results = [l.to_dict() for l in listings]
        for row in results:
            self._deserialize_commute_times(row)
        return results

    def count_listings(self) -> int:
        """Get total listing count."""
        return self.session.query(ListingModel).count()

    def get_stats(self) -> dict[str, Any]:
        """Get basic statistics about stored listings."""
        result = self.session.query(
            func.count(ListingModel.id).label("total"),
            func.avg(ListingModel.price).label("avg_price"),
            func.min(ListingModel.price).label("min_price"),
            func.max(ListingModel.price).label("max_price"),
            func.count(func.distinct(ListingModel.city)).label("num_cities"),
        ).first()
        if result is None:
            return {
                "total": 0,
                "avg_price": None,
                "min_price": None,
                "max_price": None,
                "num_cities": 0,
            }
        return {
            "total": result.total,
            "avg_price": result.avg_price,
            "min_price": result.min_price,
            "max_price": result.max_price,
            "num_cities": result.num_cities,
        }

    # Rating methods
    def save_rating(self, listing_id: int, rating: str, notes: str | None = None):
        """Save or update a user rating for a listing."""
        existing = (
            self.session.query(RatingModel).filter_by(listing_id=listing_id).first()
        )
        if existing:
            existing.rating = rating
            existing.notes = notes
            existing.rated_date = datetime.now()
        else:
            new_rating = RatingModel(
                listing_id=listing_id,
                rating=rating,
                notes=notes,
                rated_date=datetime.now(),
            )
            self.session.add(new_rating)
        self._commit()

    def get_rating(self, listing_id: int) -> dict[str, Any] | None:
        """Get the user rating for a listing."""
        rating = (
            self.session.query(RatingModel).filter_by(listing_id=listing_id).first()
        )
        return rating.to_dict() if rating else None

    def get_all_ratings(self) -> list[dict[str, Any]]:
        """Get all user ratings."""
        ratings = (
            self.session.query(RatingModel)
            .order_by(RatingModel.rated_date.desc())
            .all()
        )
        return [r.to_dict() for r in ratings]

    def get_listings_with_ratings(
        self,
        city: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        min_bedrooms: float | None = None,
        max_bedrooms: float | None = None,
        min_bathrooms: float | None = None,
        max_bathrooms: float | None = None,
        min_sqft: int | None = None,
        max_sqft: int | None = None,
        max_noise_score: int | None = None,
        rating_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve listings with ratings and optional filters."""
        query = self.session.query(ListingModel, RatingModel).outerjoin(
            RatingModel, ListingModel.id == RatingModel.listing_id
        )

        if city:
            query = query.filter(ListingModel.city.ilike(f"%{city}%"))
        if min_price is not None:
            query = query.filter(ListingModel.price >= min_price)
        if max_price is not None:
            query = query.filter(ListingModel.price <= max_price)
        if min_bedrooms is not None:
            query = query.filter(ListingModel.bedrooms >= min_bedrooms)
        if max_bedrooms is not None:
            query = query.filter(ListingModel.bedrooms <= max_bedrooms)
        if min_bathrooms is not None:
            query = query.filter(ListingModel.bathrooms >= min_bathrooms)
        if max_bathrooms is not None:
            query = query.filter(ListingModel.bathrooms <= max_bathrooms)
        if min_sqft is not None:
            query = query.filter(ListingModel.sqft >= min_sqft)
        if max_sqft is not None:
            query = query.filter(ListingModel.sqft <= max_sqft)
        if max_noise_score is not None:
            query = query.filter(ListingModel.noise_score <= max_noise_score)
        if rating_filter:
            if rating_filter == "unrated":
                query = query.filter(RatingModel.rating == None)
            else:
                query = query.filter(RatingModel.rating == rating_filter)

        query = query.order_by(ListingModel.city, ListingModel.price)

        results = []
        for listing, rating in query.all():
            row = listing.to_dict()
            self._deserialize_commute_times(row)
            if rating:
                row["rating"] = rating.rating
                row["notes"] = rating.notes
                row["rated_date"] = rating.rated_date
            else:
                row["rating"] = None
                row["notes"] = None
                row["rated_date"] = None
            results.append(row)
        return results

    def get_area_stats(self) -> list[dict[str, Any]]:
        """Get statistics grouped by area/city."""
        query = (
            self.session.query(
                ListingModel.city,
                func.count(ListingModel.id).label("total_listings"),
                func.avg(ListingModel.price).label("avg_price"),
                func.avg(ListingModel.sqft).label("avg_sqft"),
                func.avg(ListingModel.noise_score).label("avg_noise"),
            )
            .group_by(ListingModel.city)
            .order_by(ListingModel.city)
        )

        results = []
        for row in query.all():
            results.append(
                {
                    "city": row.city,
                    "total_listings": row.total_listings,
                    "avg_price": row.avg_price,
                    "avg_sqft": row.avg_sqft,
                    "avg_noise": row.avg_noise,
                }
            )
        return results

    # User config methods
    def save_user_config(self, user_id: str, config: UserConfig) -> None:
        """Save or update user config in database.

        Preserves DB-only fields (description, zip_codes) that aren't
        part of the UserConfig dataclass.
        """
        # Columns managed outside UserConfig - don't overwrite on update
        _PRESERVE_ON_UPDATE = {"id", "created_at", "description", "zip_codes"}

        existing = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        model = user_config_to_db_model(user_id, config)
        if existing:
            for col in UserConfigModel.__table__.columns:
                if col.name not in _PRESERVE_ON_UPDATE:
                    setattr(existing, col.name, getattr(model, col.name))
            self._commit()
        else:
            self.session.add(model)
            self._commit()

    def load_user_config_from_db(self, user_id: str) -> UserConfig | None:
        """Load user config from database. Returns None if not found."""
        model = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        if model is None:
            return None
        return user_config_from_db_model(model)

    def list_user_configs(self) -> list[str]:
        """List all user IDs that have configs in the database."""
        rows = self.session.query(UserConfigModel.user_id).all()
        return [r[0] for r in rows]

    def save_user_zip_codes(self, user_id: str, zip_codes: list[str]) -> None:
        """Save discovered zip codes for a user."""
        model = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        if model:
            model.zip_codes = json.dumps(zip_codes)
            self._commit()

    def get_user_zip_codes(self, user_id: str) -> list[str] | None:
        """Get stored zip codes for a user. Returns None if not set."""
        model = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        if model and model.zip_codes:
            return json.loads(model.zip_codes)
        return None

    def save_user_description(self, user_id: str, description: str) -> None:
        """Save user search description."""
        model = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        if model:
            model.description = description
            self._commit()

    def get_user_description(self, user_id: str) -> str | None:
        """Get user search description."""
        model = self.session.query(UserConfigModel).filter_by(user_id=user_id).first()
        if model:
            return model.description
        return None

    def close(self):
        """Close the session."""
        if self._session:
            self._session.close()
            self._session = None

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb):
        """Context manager exit."""
        self.close()
        return False
