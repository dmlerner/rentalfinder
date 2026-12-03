"""Size scoring for Dana's apartment search."""

from src.config.scoring import DEFAULT_CONFIG, SizeConfig


def calc_size_score(sqft: int | None, config: SizeConfig | None = None) -> int | None:
    """
    Calculate size score (0-100) from square footage.

    Uses piecewise linear function:
    - <min_sqft: 0 (too small)
    - min_sqft to ideal_min: linear 25->100
    - ideal_min to ideal_max: 100 (sweet spot)
    - ideal_max to diminish_max: linear 100->50
    - >diminish_max: 50 (no bonus for extra space)

    Returns None if sqft is not available.
    """
    if config is None:
        config = DEFAULT_CONFIG.size

    if sqft is None:
        return None

    if sqft < config.min_sqft:
        return 0
    elif sqft < config.ideal_min:
        # Linear: min_sqft->25, ideal_min->100
        range_size = config.ideal_min - config.min_sqft
        progress = (sqft - config.min_sqft) / range_size
        return int(25 + progress * 75)
    elif sqft <= config.ideal_max:
        return 100
    elif sqft <= config.diminish_max:
        # Linear: ideal_max->100, diminish_max->50
        range_size = config.diminish_max - config.ideal_max
        progress = (sqft - config.ideal_max) / range_size
        return int(100 - progress * 50)
    else:
        return 50
