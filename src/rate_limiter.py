"""Rate limiter with exponential backoff and jitter for web scraping."""

import logging
import random
import threading
import time
from collections.abc import Callable
from functools import wraps
from typing import TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RateLimiter:
    """Thread-safe rate limiter using token bucket algorithm."""

    def __init__(self, requests_per_second: float = 1.0):
        """
        Initialize rate limiter.

        Args:
            requests_per_second: Maximum requests per second allowed
        """
        self.requests_per_second = requests_per_second
        self.min_interval = 1.0 / requests_per_second if requests_per_second > 0 else 0
        self.last_request_time = 0
        self.lock = threading.Lock()

    def wait_if_needed(self):
        """Block if necessary to respect rate limit."""
        with self.lock:
            if self.min_interval == 0:
                return

            current_time = time.time()
            time_since_last = current_time - self.last_request_time

            if time_since_last < self.min_interval:
                sleep_time = self.min_interval - time_since_last
                time.sleep(sleep_time)

            self.last_request_time = time.time()

    def __call__(self, func: Callable):
        """Decorator to apply rate limiting to a function."""

        @wraps(func)
        def wrapper(*args, **kwargs):
            self.wait_if_needed()
            return func(*args, **kwargs)

        return wrapper


# Global rate limiters for different services
_rate_limiters = {}


def get_rate_limiter(service: str, requests_per_second: float = 1.0) -> RateLimiter:
    """
    Get or create a rate limiter for a service.

    Args:
        service: Service name (e.g., 'howloud', 'geocoding')
        requests_per_second: Rate limit for this service

    Returns:
        RateLimiter instance
    """
    if service not in _rate_limiters:
        _rate_limiters[service] = RateLimiter(requests_per_second)
    return _rate_limiters[service]


class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts delay based on success/failure.

    Uses exponential backoff with jitter when errors occur,
    and gradually reduces delay on consecutive successes.
    """

    def __init__(
        self,
        base_delay: float = 3.0,
        max_delay: float = 300.0,  # 5 minutes max
        min_delay: float = 1.0,
        jitter_factor: float = 0.5,  # +/- 50% randomness
        backoff_factor: float = 2.0,
        recovery_factor: float = 0.9,  # Reduce delay by 10% on success
        consecutive_success_threshold: int = 5,  # Successes before reducing delay
    ):
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.min_delay = min_delay
        self.jitter_factor = jitter_factor
        self.backoff_factor = backoff_factor
        self.recovery_factor = recovery_factor
        self.consecutive_success_threshold = consecutive_success_threshold

        self.current_delay = base_delay
        self.consecutive_successes = 0
        self.consecutive_failures = 0
        self.total_requests = 0
        self.total_failures = 0

    def _add_jitter(self, delay: float) -> float:
        """Add random jitter to delay."""
        jitter_range = delay * self.jitter_factor
        return delay + random.uniform(-jitter_range, jitter_range)

    def wait(self):
        """Wait for the current delay with jitter."""
        actual_delay = max(self.min_delay, self._add_jitter(self.current_delay))
        logger.debug(
            f"Rate limiter waiting {actual_delay:.1f}s (base: {self.current_delay:.1f}s)"
        )
        time.sleep(actual_delay)

    def record_success(self):
        """Record a successful request and potentially reduce delay."""
        self.total_requests += 1
        self.consecutive_successes += 1
        self.consecutive_failures = 0

        # Reduce delay after consecutive successes
        if self.consecutive_successes >= self.consecutive_success_threshold:
            old_delay = self.current_delay
            self.current_delay = max(
                self.min_delay, self.current_delay * self.recovery_factor
            )
            if self.current_delay < old_delay:
                logger.debug(
                    f"Rate limiter: reduced delay {old_delay:.1f}s -> {self.current_delay:.1f}s"
                )
            self.consecutive_successes = 0

    def record_failure(self, is_rate_limit: bool = False):
        """Record a failed request and increase delay."""
        self.total_requests += 1
        self.total_failures += 1
        self.consecutive_failures += 1
        self.consecutive_successes = 0

        # Exponential backoff
        old_delay = self.current_delay
        multiplier = self.backoff_factor

        # More aggressive backoff for rate limit errors
        if is_rate_limit:
            multiplier = self.backoff_factor * 2

        self.current_delay = min(self.max_delay, self.current_delay * multiplier)

        logger.warning(
            f"Rate limiter: increased delay {old_delay:.1f}s -> {self.current_delay:.1f}s "
            f"(failure #{self.consecutive_failures})"
        )

    def get_stats(self) -> dict:
        """Get rate limiter statistics."""
        return {
            "total_requests": self.total_requests,
            "total_failures": self.total_failures,
            "failure_rate": self.total_failures / max(1, self.total_requests),
            "current_delay": self.current_delay,
            "consecutive_successes": self.consecutive_successes,
            "consecutive_failures": self.consecutive_failures,
        }


def with_retry(
    max_retries: int = 3,
    rate_limiter: AdaptiveRateLimiter | None = None,
    retry_on: tuple = (Exception,),
    rate_limit_indicators: tuple = (
        "429",
        "rate limit",
        "too many requests",
        "blocked",
    ),
):
    """
    Decorator for retrying functions with rate limiting.

    Args:
        max_retries: Maximum retry attempts
        rate_limiter: AdaptiveRateLimiter instance (creates one if None)
        retry_on: Exception types to retry on
        rate_limit_indicators: Strings that indicate rate limiting in error messages
    """

    def decorator(func: Callable[..., T]) -> Callable[..., T | None]:
        @wraps(func)
        def wrapper(*args, **kwargs) -> T | None:
            limiter = rate_limiter or AdaptiveRateLimiter()

            for attempt in range(max_retries + 1):
                try:
                    # Wait before request (except first attempt)
                    if attempt > 0:
                        limiter.wait()

                    result = func(*args, **kwargs)
                    limiter.record_success()
                    return result

                except retry_on as e:
                    error_str = str(e).lower()

                    # Check if it's a rate limit error
                    is_rate_limit = any(
                        indicator.lower() in error_str
                        for indicator in rate_limit_indicators
                    )

                    limiter.record_failure(is_rate_limit=is_rate_limit)

                    if attempt < max_retries:
                        logger.warning(
                            f"Attempt {attempt + 1}/{max_retries + 1} failed: {e}. Retrying..."
                        )
                    else:
                        logger.error(f"All {max_retries + 1} attempts failed: {e}")

            # All retries exhausted
            return None

        return wrapper

    return decorator
