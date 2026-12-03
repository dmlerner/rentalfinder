"""Scoring configuration for property search.

All weights and thresholds in one place for easy tuning.
Per-user overrides are in config/users/<user>.yaml.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SizeConfig:
    """Size scoring thresholds."""

    min_sqft: int = 400  # Below this = score 1
    ideal_min: int = 450  # Start of ideal range
    ideal_max: int = 650  # End of ideal range
    diminish_max: int = 800  # Above this = flat score 3


@dataclass(frozen=True)
class CommuteConfig:
    """Commute scoring weights and thresholds."""

    # Relative importance of each destination (must sum to 1.0)
    weight_work: float = 0.6  # Springfield - most important
    weight_oakdale: float = 0.3  # Family
    weight_alex: float = 0.1  # Pine hills - least important

    # Drive time thresholds (minutes)
    excellent_mins: int = 15  # Score 5
    good_mins: int = 30  # Score 4
    fair_mins: int = 45  # Score 3
    poor_mins: int = 60  # Score 2
    # Above poor_mins = Score 1


@dataclass(frozen=True)
class OverallWeights:
    """Weights for overall score calculation.

    Weights are normalized at runtime, so they don't need to sum to 1.0.
    """

    dog: float = 0.30  # Large active dog needs space
    commute: float = 0.20  # Location matters
    quiet: float = 0.15  # Peaceful preferred
    value: float = 0.15  # AI quality-for-price (placeholder until scored)
    price: float = 0.0   # Algorithmic price-to-budget score (0 default, set per-user)
    aesthetics: float = 0.10  # Nice but not critical (tied smallest)
    size: float = 0.10  # Right-sized unit (tied smallest)
    demographics: float = 0.10  # Neighborhood composition (tied smallest)


@dataclass(frozen=True)
class ScoringConfig:
    """Top-level scoring configuration."""

    size: SizeConfig = SizeConfig()
    commute: CommuteConfig = CommuteConfig()
    weights: OverallWeights = OverallWeights()


# Default config instance
DEFAULT_CONFIG = ScoringConfig()
