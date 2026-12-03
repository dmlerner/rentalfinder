"""Tests for UserConfigModel database storage."""

import json

import pytest
from sqlalchemy import create_engine

from src.models.db_models import UserConfigModel, get_session, init_db


@pytest.fixture
def config_db_session():
    engine = create_engine("sqlite:///:memory:")
    init_db(engine)
    session = get_session(engine)
    yield session
    session.close()


def test_user_config_model_roundtrip(config_db_session):
    """UserConfigModel can be saved and loaded."""
    config = UserConfigModel(
        user_id="dana",
        name="Dana",
        email="test@example.com",
        sheet_id="abc123",
        listing_mode="rent",
        budget_target=1500,
        budget_max=2000,
        min_sqft=400,
        max_sqft=800,
        work_location="Springfield, CA",
        family_location="Oakdale, CA",
        search_areas=json.dumps(["Oakdale", "Riverton"]),
        preferences=json.dumps({"needs_dog_space": True, "quiet_preferred": True}),
        scoring_weights=json.dumps({"dog": 0.3, "commute": 0.2}),
        commute_destinations=json.dumps([
            {"name": "work", "address": "Springfield, CA", "weight": 0.6}
        ]),
        demographics_weights=json.dumps({"white": 1.0}),
        sheet_hidden_columns=json.dumps([]),
        sheet_custom_columns=json.dumps([]),
    )
    config_db_session.add(config)
    config_db_session.commit()

    loaded = config_db_session.query(UserConfigModel).filter_by(user_id="dana").first()
    assert loaded is not None
    assert loaded.name == "Dana"
    assert loaded.budget_max == 2000
    assert json.loads(loaded.search_areas) == ["Oakdale", "Riverton"]


def test_user_config_model_unique_user_id(config_db_session):
    """Duplicate user_id raises IntegrityError."""
    from sqlalchemy.exc import IntegrityError

    c1 = UserConfigModel(user_id="dana", name="Dana", email="a@b.com", sheet_id="x",
                         search_areas="[]", preferences="{}", scoring_weights="{}",
                         commute_destinations="[]", demographics_weights="{}",
                         sheet_hidden_columns="[]", sheet_custom_columns="[]")
    c2 = UserConfigModel(user_id="dana", name="Dana2", email="b@b.com", sheet_id="y",
                         search_areas="[]", preferences="{}", scoring_weights="{}",
                         commute_destinations="[]", demographics_weights="{}",
                         sheet_hidden_columns="[]", sheet_custom_columns="[]")
    config_db_session.add(c1)
    config_db_session.commit()
    config_db_session.add(c2)
    with pytest.raises(IntegrityError):
        config_db_session.commit()


from src.user_config import UserConfig, user_config_to_db_model, user_config_from_db_model


def test_user_config_to_db_model():
    """UserConfig dataclass converts to UserConfigModel."""
    config = UserConfig(
        name="Dana",
        email="test@example.com",
        sheet_id="abc123",
        listing_mode="rent",
        budget_target=1500,
        budget_max=2000,
        min_sqft=400,
        max_sqft=800,
        work_location="Springfield, CA",
        family_location="Oakdale, CA",
        search_areas=["Oakdale", "Riverton"],
        needs_dog_space=True,
        quiet_preferred=True,
        scoring_weights={"dog": 0.3, "commute": 0.2},
        commute_destinations=[{"name": "work", "address": "Springfield, CA", "weight": 0.6}],
        demographics_weights={"white": 1.0},
        sheet_hidden_columns=[],
        sheet_custom_columns=[],
    )
    model = user_config_to_db_model("dana", config)
    assert model.user_id == "dana"
    assert model.name == "Dana"
    assert model.budget_max == 2000
    assert json.loads(model.search_areas) == ["Oakdale", "Riverton"]
    assert json.loads(model.preferences)["needs_dog_space"] is True


def test_user_config_from_db_model(config_db_session):
    """UserConfigModel converts back to UserConfig dataclass."""
    model = UserConfigModel(
        user_id="dana",
        name="Dana",
        email="test@example.com",
        sheet_id="abc123",
        listing_mode="rent",
        budget_target=1500,
        budget_max=2000,
        min_sqft=400,
        max_sqft=800,
        work_location="Springfield, CA",
        family_location="Oakdale, CA",
        search_areas=json.dumps(["Oakdale", "Riverton"]),
        preferences=json.dumps({
            "needs_dog_space": True, "quiet_preferred": True,
            "no_pets_preferred": False, "ev_charging_bonus": False,
            "no_smoking_required": False, "ac_required": False,
        }),
        scoring_weights=json.dumps({"dog": 0.3, "commute": 0.2}),
        commute_destinations=json.dumps([
            {"name": "work", "address": "Springfield, CA", "weight": 0.6}
        ]),
        demographics_weights=json.dumps({"white": 1.0}),
        sheet_hidden_columns=json.dumps([]),
        sheet_custom_columns=json.dumps([]),
    )
    config = user_config_from_db_model(model)
    assert config.name == "Dana"
    assert config.budget_max == 2000
    assert config.search_areas == ["Oakdale", "Riverton"]
    assert config.needs_dog_space is True
    assert config.commute_destinations == [{"name": "work", "address": "Springfield, CA", "weight": 0.6}]


def test_roundtrip_preserves_all_fields():
    """Converting to DB model and back preserves all fields."""
    original = UserConfig(
        name="Kim",
        email="test@example.com",
        sheet_id="xyz",
        listing_mode="rent",
        budget_target=2000,
        budget_max=2000,
        min_sqft=400,
        max_sqft=800,
        work_location="San Diego, CA",
        search_areas=["La Mesa", "Vista"],
        needs_dog_space=False,
        quiet_preferred=True,
        no_pets_preferred=True,
        ev_charging_bonus=True,
        no_smoking_required=True,
        ac_required=True,
        scoring_weights={"quiet": 0.3, "commute": 0.2, "price": 0.2},
        commute_destinations=[{"name": "midtown", "address": "Midtown, San Diego, CA", "weight": 0.5}],
        demographics_weights={"white": 1.0, "asian": 0.5},
        sheet_hidden_columns=["Dog"],
        sheet_custom_columns=[{"name": "EV", "source": "custom_scores.ev_charging"}],
    )
    model = user_config_to_db_model("kim", original)
    restored = user_config_from_db_model(model)

    assert restored.name == original.name
    assert restored.email == original.email
    assert restored.listing_mode == original.listing_mode
    assert restored.budget_target == original.budget_target
    assert restored.budget_max == original.budget_max
    assert restored.min_sqft == original.min_sqft
    assert restored.max_sqft == original.max_sqft
    assert restored.work_location == original.work_location
    assert restored.search_areas == original.search_areas
    assert restored.needs_dog_space == original.needs_dog_space
    assert restored.quiet_preferred == original.quiet_preferred
    assert restored.no_pets_preferred == original.no_pets_preferred
    assert restored.ev_charging_bonus == original.ev_charging_bonus
    assert restored.scoring_weights == original.scoring_weights
    assert restored.commute_destinations == original.commute_destinations
    assert restored.demographics_weights == original.demographics_weights
    assert restored.sheet_hidden_columns == original.sheet_hidden_columns
    assert restored.sheet_custom_columns == original.sheet_custom_columns


def test_roundtrip_preserves_school_eligibility():
    """A user who customizes their school_eligibility (e.g. opts in to
    income_restricted_eligible because they qualify for Preuss) must
    NOT see that value silently reverted by the DB round-trip.
    """
    original = UserConfig(
        name="Test",
        email="x@y.z",
        sheet_id="abc",
        school_eligibility={
            "income_restricted_eligible": True,
            "first_gen_college_eligible": True,
            "language_immersion_eligible": False,
            "audition_skill_discount": 0.6,
        },
    )
    model = user_config_to_db_model("test", original)
    restored = user_config_from_db_model(model)
    assert restored.school_eligibility["income_restricted_eligible"] is True
    assert restored.school_eligibility["first_gen_college_eligible"] is True
    assert restored.school_eligibility["language_immersion_eligible"] is False
    assert restored.school_eligibility["audition_skill_discount"] == 0.6


def test_roundtrip_preserves_school_scoring_killswitch():
    """The §G kill switch must survive DB round-trip — operators who
    disable the lottery layer for diagnostic mode mustn't see it
    silently re-enabled on the next pipeline run.
    """
    original = UserConfig(
        name="Test",
        email="x@y.z",
        sheet_id="abc",
        school_scoring={"lottery_layer_enabled": False},
    )
    model = user_config_to_db_model("test", original)
    restored = user_config_from_db_model(model)
    assert restored.school_scoring["lottery_layer_enabled"] is False


def test_legacy_db_row_without_school_fields_gets_safe_defaults():
    """Pre-Φ8 DB rows lack the school_* preferences keys. The restore
    path must fall back to safe defaults rather than crashing or
    returning empty dicts.
    """
    import json
    from src.models.db_models import UserConfigModel
    legacy = UserConfigModel(
        user_id="legacy",
        name="L", email="", sheet_id="x", sheet_name=None,
        listing_mode="buy",
        budget_target=0, budget_max=0, min_sqft=0, max_sqft=0,
        work_location=None, family_location=None,
        search_areas=json.dumps([]),
        preferences=json.dumps({"needs_dog_space": False}),  # no school_*
        scoring_weights=json.dumps({}),
        commute_destinations=json.dumps([]),
        demographics_weights=json.dumps({}),
        sheet_hidden_columns=json.dumps([]),
        sheet_custom_columns=json.dumps([]),
    )
    restored = user_config_from_db_model(legacy)
    # Safe defaults present.
    assert restored.school_eligibility["income_restricted_eligible"] is False
    assert restored.school_eligibility["audition_skill_discount"] == 0.25
    assert restored.school_scoring["lottery_layer_enabled"] is True


def test_db_save_and_load_user_config(temp_db):
    """Database can save and load user config."""
    config = UserConfig(
        name="Dana", email="test@example.com", sheet_id="abc",
        budget_target=1500, budget_max=2000, min_sqft=400, max_sqft=800,
        search_areas=["Oakdale"], scoring_weights={"dog": 0.3},
        commute_destinations=[], demographics_weights={"white": 1.0},
    )
    temp_db.save_user_config("dana", config)
    loaded = temp_db.load_user_config_from_db("dana")
    assert loaded is not None
    assert loaded.name == "Dana"
    assert loaded.budget_max == 2000


def test_db_load_nonexistent_user_config(temp_db):
    """Loading nonexistent user config returns None."""
    assert temp_db.load_user_config_from_db("nonexistent") is None


def test_db_save_user_config_upsert(temp_db):
    """Saving same user_id updates existing row."""
    config1 = UserConfig(
        name="Dana", email="a@b.com", sheet_id="abc",
        budget_target=1500, budget_max=2000, min_sqft=400, max_sqft=800,
        search_areas=["Oakdale"], scoring_weights={},
        commute_destinations=[], demographics_weights={},
    )
    config2 = UserConfig(
        name="Dana", email="a@b.com", sheet_id="abc",
        budget_target=2000, budget_max=3000, min_sqft=400, max_sqft=800,
        search_areas=["Oakdale", "Riverton"], scoring_weights={},
        commute_destinations=[], demographics_weights={},
    )
    temp_db.save_user_config("dana", config1)
    temp_db.save_user_config("dana", config2)
    loaded = temp_db.load_user_config_from_db("dana")
    assert loaded.budget_target == 2000
    assert loaded.search_areas == ["Oakdale", "Riverton"]


def test_db_list_user_configs(temp_db):
    """Database can list all user IDs with configs."""
    c1 = UserConfig(name="Dana", email="a@b.com", sheet_id="abc",
                    search_areas=[], scoring_weights={},
                    commute_destinations=[], demographics_weights={})
    c2 = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                    search_areas=[], scoring_weights={},
                    commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("dana", c1)
    temp_db.save_user_config("kim", c2)
    users = temp_db.list_user_configs()
    assert sorted(users) == ["dana", "kim"]


def test_db_save_and_get_zip_codes(temp_db):
    """Can save and retrieve zip codes for a user."""
    config = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                        search_areas=[], scoring_weights={},
                        commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("kim", config)
    temp_db.save_user_zip_codes("kim", ["92104", "91941", "92083"])
    zips = temp_db.get_user_zip_codes("kim")
    assert zips == ["92104", "91941", "92083"]


def test_db_get_zip_codes_none_when_not_set(temp_db):
    """Returns None when no zip codes are set."""
    config = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                        search_areas=[], scoring_weights={},
                        commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("kim", config)
    assert temp_db.get_user_zip_codes("kim") is None


def test_db_save_and_get_description(temp_db):
    """Can save and retrieve user description."""
    config = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                        search_areas=[], scoring_weights={},
                        commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("kim", config)
    temp_db.save_user_description("kim", "Remote worker, wants quiet near social life")
    desc = temp_db.get_user_description("kim")
    assert desc == "Remote worker, wants quiet near social life"


def test_db_save_config_preserves_description_and_zips(temp_db):
    """Re-saving config via save_user_config does NOT clobber description/zip_codes."""
    config = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                        search_areas=[], scoring_weights={},
                        commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("kim", config)
    temp_db.save_user_description("kim", "Remote worker near social life")
    temp_db.save_user_zip_codes("kim", ["92104", "91941"])

    # Re-save config (simulates load_user_config saving back to DB)
    config2 = UserConfig(name="Kim", email="b@b.com", sheet_id="xyz",
                         budget_max=3000,  # changed field
                         search_areas=["La Mesa"], scoring_weights={},
                         commute_destinations=[], demographics_weights={})
    temp_db.save_user_config("kim", config2)

    # Config fields updated
    loaded = temp_db.load_user_config_from_db("kim")
    assert loaded.budget_max == 3000
    assert loaded.search_areas == ["La Mesa"]

    # DB-only fields preserved
    assert temp_db.get_user_description("kim") == "Remote worker near social life"
    assert temp_db.get_user_zip_codes("kim") == ["92104", "91941"]
