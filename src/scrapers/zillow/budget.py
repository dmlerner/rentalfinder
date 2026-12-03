"""Budget and spend tracking for Apify API calls."""

import threading

from src.scrapers.zillow.search_backends import get_search_backend

# Cost constants -- search cost derived from active backend
COST_PER_SEARCH_RESULT = get_search_backend().cost_per_result
COST_PER_DETAIL = 0.003
COST_PER_LISTING = COST_PER_SEARCH_RESULT + COST_PER_DETAIL  # Total for search + detail

# Session spend tracking — protected by _spend_lock so parallel zip workers
# can't race the read-modify-write in track_spend and overspend.
_session_spend = 0.0
_spend_lock = threading.Lock()


class SpendLimitExceeded(Exception):
    """Raised when spend limit is exceeded."""

    def __init__(self, spent: float, limit: float):
        self.spent = spent
        self.limit = limit
        super().__init__(f"Spend limit exceeded: ${spent:.2f} >= ${limit:.2f}")


def reset_session_spend():
    """Reset session spend counter (call at start of pipeline run)."""
    global _session_spend
    with _spend_lock:
        _session_spend = 0.0


def get_session_spend() -> float:
    """Get current session spend."""
    with _spend_lock:
        return _session_spend


def get_remaining_budget(max_spend: float | None) -> float | None:
    """Get remaining budget, or None if unlimited."""
    if max_spend is None:
        return None
    with _spend_lock:
        return max(0, max_spend - _session_spend)


def get_affordable_listings(max_spend: float | None) -> int | None:
    """Calculate how many listings we can afford to fully process (search + details).

    Returns None if unlimited budget.
    """
    remaining = get_remaining_budget(max_spend)
    if remaining is None:
        return None
    # Each listing costs search + detail
    return int(remaining / COST_PER_LISTING)


def track_spend(amount: float, max_spend: float | None = None) -> None:
    """Track spend and raise if limit exceeded.

    Atomic: the read-modify-write and the limit-check happen under the same
    lock, so two concurrent zip workers can't both observe `_session_spend`
    under the cap, both increment, and end up over it.
    """
    global _session_spend
    with _spend_lock:
        _session_spend += amount
        new_total = _session_spend
        limit = max_spend
    if limit is not None and new_total >= limit:
        raise SpendLimitExceeded(new_total, limit)
