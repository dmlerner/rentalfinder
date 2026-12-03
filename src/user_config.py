"""User configuration loader for multi-user rental finder."""

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# In-memory cache: {user_id: (timestamp, UserConfig)}
_config_cache: dict[str, tuple[float, "UserConfig"]] = {}
_CACHE_TTL_SECONDS = 300  # 5 minutes - sheet read at most once per TTL

# Default demographics weights - used across config loading and scoring
DEFAULT_DEMOGRAPHICS_WEIGHTS: dict[str, float] = {
    "white": 1.0,
    "asian": 0.5,
    "hispanic": -0.2,
    "black": -2.0,
}

# Φ8 / §G — single source of truth for school-scoring defaults. Referenced
# by the dataclass default_factory, the YAML parser, and the DB-fallback
# restore path so all three stay consistent if a default changes.
DEFAULT_SCHOOL_ELIGIBILITY: dict[str, object] = {
    # "no information" buyer: not income-restricted-eligible (excludes
    # Preuss-class schools), language-immersion-eligible by default,
    # audition_skill_discount = 0.25 (population base rate per v4.1).
    "income_restricted_eligible": False,
    "first_gen_college_eligible": False,
    "language_immersion_eligible": True,
    "audition_skill_discount": 0.25,
}

DEFAULT_SCHOOL_SCORING: dict[str, object] = {
    # "Normal operation" — lottery layer on. False is the §G emergency-
    # disable for diagnostic mode.
    "lottery_layer_enabled": True,
}


@dataclass
class UserConfig:
    """User-specific configuration for rental search."""

    # Identity
    name: str
    email: str
    sheet_id: str
    sheet_name: str | None = None  # Tab name (None = first tab)
    listing_mode: str = "rent"  # "rent" or "buy"

    # Budget
    budget_target: int = 0
    budget_max: int = 0

    # Size
    min_sqft: int = 0
    max_sqft: int = 0

    # Locations
    work_location: str | None = None
    family_location: str | None = None
    search_areas: list[str] = field(default_factory=list)

    # Preferences (booleans)
    needs_dog_space: bool = False
    quiet_preferred: bool = True
    no_pets_preferred: bool = False
    ev_charging_bonus: bool = False
    no_smoking_required: bool = False
    ac_required: bool = False

    # Scoring weights
    scoring_weights: dict[str, float] = field(default_factory=dict)
    commute_weights: dict[str, float] = field(default_factory=dict)  # work, oakdale, alex
    commute_destinations: list[dict[str, Any]] = field(default_factory=list)  # NEW
    demographics_weights: dict[str, float] = field(
        default_factory=lambda: DEFAULT_DEMOGRAPHICS_WEIGHTS.copy()
    )

    # Sheet customization
    sheet_hidden_columns: list[str] = field(default_factory=list)
    sheet_custom_columns: list[dict] = field(default_factory=list)

    # Sold-comparable opt-in
    include_sold_comps: bool = False
    sold_lookback: str = "3m"  # one of: 1d, 1w, 2w, 1m, 3m, 6m, 1y, 2y, 3y, ""

    # Φ8 / J.3 — school eligibility profile. Defaults from
    # DEFAULT_SCHOOL_ELIGIBILITY: no-information buyer, language-
    # immersion-eligible, audition_discount=0.25 population base rate.
    school_eligibility: dict[str, Any] = field(
        default_factory=lambda: DEFAULT_SCHOOL_ELIGIBILITY.copy()
    )

    # §G kill switch + behavior flags. Defaults from
    # DEFAULT_SCHOOL_SCORING: lottery layer on. Flipping
    # `lottery_layer_enabled` to False collapses envelope to floor
    # for diagnostic mode.
    school_scoring: dict[str, Any] = field(
        default_factory=lambda: DEFAULT_SCHOOL_SCORING.copy()
    )

    # Property-type filter. When True, only SINGLE_FAMILY listings pass
    # eligibility — drops CONDO/TOWNHOUSE/LOT/MANUFACTURED/APARTMENT/MULTI_FAMILY.
    sfh_only: bool = False


def factory_default_config() -> UserConfig:
    """Return a UserConfig populated only with the dataclass-level factory defaults.

    Used by the Config tab to (a) display "Default" alongside each "Value",
    (b) restore deleted/blank values to their factory defaults on the next
    pipeline run, and (c) drive the green/red conditional-formatting diff.

    Identity-only fields (name/email/sheet_id) get neutral placeholders since
    a "default name" doesn't make sense — those rows just won't render meaningful
    diffs.
    """
    return UserConfig(name="", email="", sheet_id="")


def _load_user_config_from_yaml(user_id: str) -> UserConfig:
    """Load user configuration from YAML file (legacy fallback).

    Used during transition period while migrating from YAML to sheet+DB.
    Will be removed once all users are fully migrated.

    Args:
        user_id: User identifier (e.g., "dana", "kim")

    Returns:
        UserConfig dataclass with user preferences

    Raises:
        FileNotFoundError: If user config file doesn't exist
    """
    config_path = Path(__file__).parent.parent / "config" / "users" / f"{user_id}.yaml"

    if not config_path.exists():
        raise FileNotFoundError(
            f"No config found for user '{user_id}' at {config_path}"
        )

    with open(config_path) as f:
        data = yaml.safe_load(f)

    # Get sheet_id from mappings (single source of truth)
    from src.sheet_mappings import get_sheet_id_for_user
    try:
        sheet_id = get_sheet_id_for_user(user_id)
    except (KeyError, FileNotFoundError) as e:
        raise FileNotFoundError(
            f"User '{user_id}' not found in sheet_mappings.json: {e}"
        )

    # Parse new commute_destinations format
    commute_destinations: list[dict[str, Any]] = []
    if "commute_destinations" in data:
        commute_destinations = data["commute_destinations"]
    elif "commute_weights" in data:
        # Backwards compatibility: convert old commute_weights format to new.
        # Uses locations from the YAML; other destinations use name as fallback.
        locations = data.get("locations", {})
        for key, weight in data.get("commute_weights", {}).items():
            if weight > 0:
                address = locations.get(key, f"{key}, CA")
                commute_destinations.append({
                    "name": key,
                    "address": address,
                    "weight": weight,
                })

    return UserConfig(
        name=data["name"],
        email=data["email"],
        sheet_id=sheet_id,  # From mappings, not YAML
        sheet_name=data.get("sheet_name"),  # Optional tab name
        listing_mode=data.get("listing_mode", "rent"),
        budget_target=data["budget"]["target"],
        budget_max=data["budget"]["max"],
        min_sqft=data["size"]["min_sqft"],
        max_sqft=data["size"]["max_sqft"],
        work_location=data["locations"].get("work"),
        family_location=data["locations"].get("family"),
        search_areas=data["locations"]["search_areas"],
        needs_dog_space=data["preferences"].get("needs_dog_space", False),
        quiet_preferred=data["preferences"].get("quiet_preferred", True),
        no_pets_preferred=data["preferences"].get("no_pets_preferred", False),
        ev_charging_bonus=data["preferences"].get("ev_charging_bonus", False),
        no_smoking_required=data["preferences"].get("no_smoking_required", False),
        ac_required=data["preferences"].get("ac_required", False),
        scoring_weights=data.get("scoring_weights", {}),
        commute_weights=data.get("commute_weights", {}),
        commute_destinations=commute_destinations,
        demographics_weights=data.get(
            "demographics_weights", DEFAULT_DEMOGRAPHICS_WEIGHTS.copy()
        ),
        sheet_hidden_columns=data.get("sheet", {}).get("hidden_columns", []),
        sheet_custom_columns=data.get("sheet", {}).get("custom_columns", []),
        include_sold_comps=bool(data.get("include_sold_comps", False)),
        sold_lookback=str(data.get("sold_lookback", "3m")),
        sfh_only=bool(data.get("sfh_only", False)),
        school_eligibility=_parse_school_eligibility(data.get("school_scoring", {})),
        school_scoring=_parse_school_scoring(data.get("school_scoring", {})),
    )


def _parse_school_scoring(school_scoring: dict | None) -> dict[str, Any]:
    """Pull non-eligibility flags from the `school_scoring` YAML block.

    Eligibility-related keys live under the `eligibility:` sub-block and
    are parsed separately by `_parse_school_eligibility`. This helper
    handles the top-level kill-switch + behavior fields per §G.
    """
    s = school_scoring or {}
    return {
        "lottery_layer_enabled": bool(s.get(
            "lottery_layer_enabled",
            DEFAULT_SCHOOL_SCORING["lottery_layer_enabled"],
        )),
    }


def _parse_school_eligibility(school_scoring: dict | None) -> dict[str, Any]:
    """Pull the `school_scoring.eligibility` YAML block, falling back to defaults.

    Per §G of the school-scoring plan, eligibility lives under the
    larger `school_scoring` config umbrella so other sub-blocks (level
    weights, inner blend, kill switches) can be added beside it in
    later phases without churn.
    """
    elig = (school_scoring or {}).get("eligibility") or {}
    return {
        "income_restricted_eligible": bool(elig.get(
            "income_restricted_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["income_restricted_eligible"],
        )),
        "first_gen_college_eligible": bool(elig.get(
            "first_gen_college_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["first_gen_college_eligible"],
        )),
        "language_immersion_eligible": bool(elig.get(
            "language_immersion_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["language_immersion_eligible"],
        )),
        "audition_skill_discount": _clamp_audition_discount(
            elig.get(
                "audition_skill_discount",
                DEFAULT_SCHOOL_ELIGIBILITY["audition_skill_discount"],
            )
        ),
    }


def _clamp_audition_discount(value) -> float:
    """Clamp audition_skill_discount to the valid [0.0, 1.0] range.

    Per the plan §J.3, the discount is a probability-like factor: 1.0
    = "audition near-certain", 0.0 = "audition track ruled out", 0.25
    = no-information base rate. Values outside [0, 1] don't make
    semantic sense — multiplying p_admit by 1.5 would inflate the
    odds beyond their calibrated value, and negative values would
    flip the contribution. Clamp + log when the input is out of
    range so silent bad data can't poison the envelope.
    """
    try:
        v = float(value)
    except (TypeError, ValueError):
        logger.warning(
            "audition_skill_discount=%r is non-numeric; falling back to 0.25",
            value,
        )
        return 0.25
    if v < 0.0:
        logger.warning(
            "audition_skill_discount=%.3f below valid range [0, 1]; clamped to 0.0",
            v,
        )
        return 0.0
    if v > 1.0:
        logger.warning(
            "audition_skill_discount=%.3f above valid range [0, 1]; clamped to 1.0",
            v,
        )
        return 1.0
    return v


def user_school_eligibility(config: "UserConfig") -> "UserSchoolEligibility":
    """Build the UserSchoolEligibility dataclass from a UserConfig.

    Separate helper so callers that want the eligibility profile don't
    have to import its dataclass directly, and so the YAML→dataclass
    translation lives in one place.

    Per-field defaults flow from `DEFAULT_SCHOOL_ELIGIBILITY` (single
    source of truth) so a future change to the no-information-buyer
    profile only needs to update the constant.
    """
    from src.scoring.schools.eligibility import UserSchoolEligibility

    e = config.school_eligibility or {}
    return UserSchoolEligibility(
        income_restricted_eligible=bool(e.get(
            "income_restricted_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["income_restricted_eligible"],
        )),
        first_gen_college_eligible=bool(e.get(
            "first_gen_college_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["first_gen_college_eligible"],
        )),
        language_immersion_eligible=bool(e.get(
            "language_immersion_eligible",
            DEFAULT_SCHOOL_ELIGIBILITY["language_immersion_eligible"],
        )),
        audition_skill_discount=_clamp_audition_discount(e.get(
            "audition_skill_discount",
            DEFAULT_SCHOOL_ELIGIBILITY["audition_skill_discount"],
        )),
    )


def _get_db():
    """Get database instance. Separate function for testability."""
    from src.database import ListingDatabase
    return ListingDatabase()


def load_user_config(user_id: str, force_refresh: bool = False) -> UserConfig:
    """Load user configuration with caching.

    Fast path: return from in-memory cache (< 5 min old) or DB.
    Slow path (at most once per 5 min): read Google Sheet, merge, save to DB.

    Args:
        user_id: User identifier (e.g., "dana", "kim")
        force_refresh: If True, skip cache and re-read from sheet

    Returns:
        UserConfig dataclass with user preferences

    Raises:
        FileNotFoundError: If user not found anywhere
    """
    now = time.monotonic()

    # Fast path: in-memory cache hit
    if not force_refresh and user_id in _config_cache:
        cached_time, cached_config = _config_cache[user_id]
        if now - cached_time < _CACHE_TTL_SECONDS:
            return cached_config

    # Fast path: DB has config and sheet read not due yet
    db_config = None
    try:
        db = _get_db()
        db_config = db.load_user_config_from_db(user_id)
    except Exception as e:
        logger.debug(f"Could not load DB config for {user_id}: {e}")

    if not force_refresh and db_config:
        # DB hit - cache it and return without touching the sheet
        _config_cache[user_id] = (now, db_config)
        return db_config

    # Slow path: read from sheet (at most once per TTL)
    from src.sheet_mappings import get_sheet_id_for_user

    try:
        sheet_id = get_sheet_id_for_user(user_id)
    except (KeyError, FileNotFoundError):
        if db_config:
            _config_cache[user_id] = (now, db_config)
            return db_config
        config = _load_user_config_from_yaml(user_id)
        _config_cache[user_id] = (now, config)
        return config

    sheet_config = {}
    try:
        from config import get_config
        from src.config.sheet_reader import read_config_from_sheet

        app_config = get_config()
        sheet_config = read_config_from_sheet(
            sheet_id, app_config.google_credentials_path, sheet_name="Config"
        )
    except Exception as e:
        logger.debug(f"Could not read config sheet for {user_id}: {e}")

    if sheet_config:
        if db_config:
            from src.config.sheet_reader import merge_config_from_sheet
            config = merge_config_from_sheet(db_config, sheet_config)
            config.sheet_id = sheet_id
        else:
            try:
                yaml_config = _load_user_config_from_yaml(user_id)
                from src.config.sheet_reader import merge_config_from_sheet
                config = merge_config_from_sheet(yaml_config, sheet_config)
            except FileNotFoundError:
                from src.config.sheet_reader import merge_config_from_sheet
                base = UserConfig(name=user_id.title(), email="", sheet_id=sheet_id)
                config = merge_config_from_sheet(base, sheet_config)
    elif db_config:
        config = db_config
    else:
        config = _load_user_config_from_yaml(user_id)

    # Save to DB
    try:
        db = _get_db()
        db.save_user_config(user_id, config)
    except Exception as e:
        logger.debug(f"Could not save config to DB for {user_id}: {e}")

    _config_cache[user_id] = (now, config)
    return config


def list_users() -> list[str]:
    """List all available user IDs from sheet_mappings."""
    try:
        from src.sheet_mappings import list_mapped_users
        return list_mapped_users()
    except (FileNotFoundError, Exception):
        # Fallback to YAML directory scan
        config_dir = Path(__file__).parent.parent / "config" / "users"
        if not config_dir.exists():
            return []
        return [p.stem for p in config_dir.glob("*.yaml")]


def get_all_target_cities() -> list[str]:
    """Get union of all users' target cities.

    Used by enrichment phase to ensure all listings that ANY user
    might see get enriched with geocoding and commute data.

    Returns:
        Sorted list of unique city names across all users
    """
    all_cities = set()
    for user_id in list_users():
        try:
            config = load_user_config(user_id)
            all_cities.update(config.search_areas)
        except Exception:
            pass
    return sorted(all_cities)


def user_config_to_db_model(user_id: str, config: "UserConfig") -> "UserConfigModel":
    """Convert UserConfig dataclass to UserConfigModel for DB storage."""
    from src.models.db_models import UserConfigModel

    return UserConfigModel(
        user_id=user_id,
        name=config.name,
        email=config.email,
        sheet_id=config.sheet_id,
        sheet_name=config.sheet_name,
        listing_mode=config.listing_mode,
        budget_target=config.budget_target,
        budget_max=config.budget_max,
        min_sqft=config.min_sqft,
        max_sqft=config.max_sqft,
        work_location=config.work_location,
        family_location=config.family_location,
        search_areas=json.dumps(config.search_areas),
        preferences=json.dumps({
            "needs_dog_space": config.needs_dog_space,
            "quiet_preferred": config.quiet_preferred,
            "no_pets_preferred": config.no_pets_preferred,
            "ev_charging_bonus": config.ev_charging_bonus,
            "no_smoking_required": config.no_smoking_required,
            "ac_required": config.ac_required,
            # Φ8/§G — pack school_eligibility + school_scoring into the
            # preferences JSON so DB round-trips preserve custom values.
            # Without this, a user who flips `lottery_layer_enabled=
            # false` or `income_restricted_eligible=true` in their
            # sheet would see the value silently reverted on the next
            # pipeline run.
            "school_eligibility": config.school_eligibility,
            "school_scoring": config.school_scoring,
        }),
        scoring_weights=json.dumps(config.scoring_weights),
        commute_destinations=json.dumps(config.commute_destinations),
        demographics_weights=json.dumps(config.demographics_weights),
        sheet_hidden_columns=json.dumps(config.sheet_hidden_columns),
        sheet_custom_columns=json.dumps(config.sheet_custom_columns),
        include_sold_comps=config.include_sold_comps,
        sold_lookback=config.sold_lookback,
        sfh_only=config.sfh_only,
    )


def user_config_from_db_model(model: "UserConfigModel") -> UserConfig:
    """Convert UserConfigModel from DB to UserConfig dataclass."""
    prefs = json.loads(model.preferences)
    return UserConfig(
        name=model.name,
        email=model.email,
        sheet_id=model.sheet_id,
        sheet_name=model.sheet_name,
        listing_mode=model.listing_mode,
        budget_target=model.budget_target,
        budget_max=model.budget_max,
        min_sqft=model.min_sqft,
        max_sqft=model.max_sqft,
        work_location=model.work_location,
        family_location=model.family_location,
        search_areas=json.loads(model.search_areas),
        needs_dog_space=prefs.get("needs_dog_space", False),
        quiet_preferred=prefs.get("quiet_preferred", True),
        no_pets_preferred=prefs.get("no_pets_preferred", False),
        ev_charging_bonus=prefs.get("ev_charging_bonus", False),
        no_smoking_required=prefs.get("no_smoking_required", False),
        ac_required=prefs.get("ac_required", False),
        scoring_weights=json.loads(model.scoring_weights),
        commute_destinations=json.loads(model.commute_destinations),
        demographics_weights=json.loads(model.demographics_weights),
        sheet_hidden_columns=json.loads(model.sheet_hidden_columns),
        sheet_custom_columns=json.loads(model.sheet_custom_columns),
        include_sold_comps=bool(getattr(model, "include_sold_comps", False)),
        sold_lookback=str(getattr(model, "sold_lookback", "3m") or "3m"),
        sfh_only=bool(getattr(model, "sfh_only", False)),
        # Φ8/§G — restore school_eligibility + school_scoring from
        # preferences JSON. Legacy rows lacking the keys fall back to
        # the shared DEFAULT_SCHOOL_* constants so the dataclass
        # default-factory and DB-fallback paths stay in lockstep.
        school_eligibility=prefs.get("school_eligibility") or DEFAULT_SCHOOL_ELIGIBILITY.copy(),
        school_scoring=prefs.get("school_scoring") or DEFAULT_SCHOOL_SCORING.copy(),
    )
