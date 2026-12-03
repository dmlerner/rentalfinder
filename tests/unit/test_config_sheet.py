# tests/unit/test_config_sheet.py
"""Tests for config sheet reading/writing."""

from src.config_sheet import (
    CONFIG_SCHEMA,
    DEFAULT_CLAUDE_PROMPTS,
    _get_config_value,
    _parse_value,
    get_claude_prompts,
    merge_config_from_sheet,
)
from src.user_config import UserConfig


class TestParseValue:
    """Tests for _parse_value function."""

    def test_parse_int(self):
        assert _parse_value("1500", "int") == 1500
        assert _parse_value("$1,500", "int") == 1500
        assert _parse_value("", "int") is None

    def test_parse_float(self):
        assert _parse_value("0.30", "float") == 0.30
        assert _parse_value("", "float") is None

    def test_parse_bool(self):
        assert _parse_value("true", "bool") is True
        assert _parse_value("True", "bool") is True
        assert _parse_value("yes", "bool") is True
        assert _parse_value("false", "bool") is False
        assert _parse_value("", "bool") is False

    def test_parse_list(self):
        assert _parse_value("Oakdale, Riverton, Fairview", "list") == [
            "Oakdale",
            "Riverton",
            "Fairview",
        ]
        assert _parse_value("", "list") is None  # Empty string returns None

    def test_parse_str(self):
        assert _parse_value("Springfield, CA", "str") == "Springfield, CA"


class TestMergeConfigFromSheet:
    """Tests for merging sheet config into UserConfig."""

    def test_merge_budget_values(self):
        base = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            budget_target=1500,
            budget_max=2000,
        )
        sheet_config = {"budget_target": 1500, "budget_max": 2000}

        merged = merge_config_from_sheet(base, sheet_config)

        assert merged.budget_target == 1500
        assert merged.budget_max == 2000

    def test_merge_preserves_base_when_sheet_empty(self):
        base = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            budget_target=1500,
            budget_max=2000,
        )
        sheet_config = {}

        merged = merge_config_from_sheet(base, sheet_config)

        assert merged.budget_target == 1500
        assert merged.budget_max == 2000

    def test_merge_scoring_weights(self):
        base = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            scoring_weights={"dog": 0.20, "quiet": 0.15},
        )
        sheet_config = {"weight_dog": 0.30, "weight_value": 0.25}

        merged = merge_config_from_sheet(base, sheet_config)

        assert merged.scoring_weights["dog"] == 0.30
        assert merged.scoring_weights["value"] == 0.25
        assert merged.scoring_weights["quiet"] == 0.15  # Preserved from base

    def test_merge_search_areas(self):
        base = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            search_areas=["Oakdale", "Riverton"],
        )
        sheet_config = {"search_areas": ["Vista", "La Mesa", "Midtown"]}

        merged = merge_config_from_sheet(base, sheet_config)

        assert merged.search_areas == ["Vista", "La Mesa", "Midtown"]


class TestGetClaudePrompts:
    """Tests for Claude prompt extraction."""

    def test_returns_defaults_when_empty(self):
        prompts = get_claude_prompts({})

        # Check we got default prompts
        assert (
            "dog" in prompts["dog_prompt"].lower()
            or "fenced" in prompts["dog_prompt"].lower()
        )
        assert (
            "aesthetics" in prompts["aesthetics_prompt"].lower()
            or "natural light" in prompts["aesthetics_prompt"].lower()
        )

    def test_uses_custom_prompts_when_provided(self):
        sheet_config = {
            "claude_dog_prompt": "My custom dog prompt for large active dogs",
        }

        prompts = get_claude_prompts(sheet_config)

        assert prompts["dog_prompt"] == "My custom dog prompt for large active dogs"


class TestConfigSchema:
    """Tests for config schema completeness."""

    def test_schema_has_all_weight_keys(self):
        weight_keys = [k for k in CONFIG_SCHEMA.keys() if k.startswith("weight_")]
        expected = [
            "weight_dog",
            "weight_commute",
            "weight_quiet",
            "weight_value",
            "weight_aesthetics",
            "weight_size",
            "weight_price",
            "weight_demographics",
        ]
        assert set(weight_keys) == set(expected)

    def test_schema_has_budget_keys(self):
        assert "budget_target" in CONFIG_SCHEMA
        assert "budget_max" in CONFIG_SCHEMA

    def test_schema_has_claude_prompts(self):
        prompt_keys = [k for k in CONFIG_SCHEMA.keys() if k.startswith("claude_")]
        assert len(prompt_keys) >= 3  # dog, aesthetics, scam


class TestGetConfigValue:
    """Tests for _get_config_value helper."""

    def test_gets_budget_values(self):
        config = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            budget_target=1500,
            budget_max=2000,
        )

        assert _get_config_value(config, "budget_target") == 1500
        assert _get_config_value(config, "budget_max") == 2000

    def test_gets_scoring_weights(self):
        config = UserConfig(
            name="Test",
            email="test@test.com",
            sheet_id="123",
            scoring_weights={"dog": 0.30, "quiet": 0.15},
        )

        assert _get_config_value(config, "weight_dog") == 0.30
        assert _get_config_value(config, "weight_quiet") == 0.15
        assert _get_config_value(config, "weight_value") == 0.0  # Not set

    def test_gets_claude_prompts_as_defaults(self):
        config = UserConfig(name="Test", email="test@test.com", sheet_id="123")

        prompt = _get_config_value(config, "claude_dog_prompt")
        assert prompt == DEFAULT_CLAUDE_PROMPTS["claude_dog_prompt"]
