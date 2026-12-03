"""Quiet scoring - convert HowLoud noise_score to 0-100 scale."""


def calc_quiet_score(noise_score: int | None) -> int | None:
    """
    Convert noise_score (0-100) to quiet_score (0-100).

    HowLoud already uses 0-100 where higher is quieter, so pass through.
    Returns None if no noise data available.
    """
    if noise_score is None:
        return None
    return noise_score
