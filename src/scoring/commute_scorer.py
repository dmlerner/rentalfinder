"""Commute scoring for Dana's apartment search."""

from src.config.scoring import DEFAULT_CONFIG, CommuteConfig


def calc_drive_time_score(
    minutes: int | None, config: CommuteConfig | None = None
) -> int | None:
    """
    Convert drive time to score (0-100).

    Linear scale: 0 mins -> 100, poor_mins -> 0
    Returns None if minutes is not available.
    """
    if config is None:
        config = DEFAULT_CONFIG.commute

    if minutes is None:
        return None

    if minutes <= 0:
        return 100
    elif minutes >= config.poor_mins:
        return 0
    else:
        # Linear: 0 mins -> 100, poor_mins -> 0
        return int(100 * (1 - minutes / config.poor_mins))


def calc_commute_score(
    work: int | None,
    oakdale: int | None,
    alex: int | None,
    config: CommuteConfig | None = None,
    weights: dict[str, float] | None = None,
) -> int | None:
    """
    Calculate weighted commute score from drive times to each destination.

    Args:
        work: Minutes to Springfield (most important)
        oakdale: Minutes to Oakdale (family)
        alex: Minutes to Pine hills (least important)
        config: Commute config with thresholds (for time->score conversion)
        weights: User-specific destination weights (work, oakdale, alex). Falls back to config.

    Returns:
        Weighted score 0-100, or None if no drive times available
    """
    if config is None:
        config = DEFAULT_CONFIG.commute

    # Use user weights if provided, otherwise fall back to config
    weight_work = weights.get("work", config.weight_work) if weights else config.weight_work
    weight_oakdale = weights.get("oakdale", config.weight_oakdale) if weights else config.weight_oakdale
    weight_alex = weights.get("alex", config.weight_alex) if weights else config.weight_alex

    work_score = calc_drive_time_score(work, config)
    oakdale_score = calc_drive_time_score(oakdale, config)
    alex_score = calc_drive_time_score(alex, config)

    # If all drive times are None, return None
    if all(s is None for s in [work_score, oakdale_score, alex_score]):
        return None

    # Use 50 (median) for missing individual scores
    weighted = 0.0
    if work_score is not None:
        weighted += work_score * weight_work
    else:
        weighted += 50 * weight_work
    if oakdale_score is not None:
        weighted += oakdale_score * weight_oakdale
    else:
        weighted += 50 * weight_oakdale
    if alex_score is not None:
        weighted += alex_score * weight_alex
    else:
        weighted += 50 * weight_alex

    return int(weighted)


def calc_commute_score_dynamic(
    commute_times: dict[str, dict] | None,
    destinations: list[dict],
    config: CommuteConfig | None = None,
) -> int | None:
    """
    Calculate weighted commute score from dynamic destinations.

    Args:
        commute_times: Dict of {"dest_name": {"minutes": N, "miles": M}}
        destinations: List of {"name": str, "weight": float}
        config: Commute config with time->score thresholds

    Returns:
        Weighted score 0-100, or None if no commute data
    """
    if config is None:
        config = DEFAULT_CONFIG.commute

    if not commute_times or not destinations:
        return None

    # Normalize weights
    total_weight = sum(d.get("weight", 0) for d in destinations)
    if total_weight == 0:
        return None

    weighted_sum = 0.0
    valid_weight = 0.0

    for dest in destinations:
        name = dest["name"]
        weight = dest.get("weight", 0) / total_weight  # Normalize

        minutes = commute_times.get(name, {}).get("minutes")
        if minutes is not None:
            score = calc_drive_time_score(minutes, config)
            if score is not None:
                weighted_sum += score * weight
                valid_weight += weight
        else:
            # Use median for missing
            weighted_sum += 50 * weight
            valid_weight += weight

    if valid_weight == 0:
        return None

    return int(weighted_sum)
