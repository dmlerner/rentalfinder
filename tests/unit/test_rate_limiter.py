"""Unit tests for rate limiter."""

import time

from src.rate_limiter import RateLimiter, get_rate_limiter


class TestRateLimiter:
    """Test rate limiter functionality."""

    def test_initialization(self):
        """Test rate limiter initialization."""
        limiter = RateLimiter(requests_per_second=2.0)
        assert limiter.requests_per_second == 2.0
        assert limiter.min_interval == 0.5

    def test_zero_rate_limit(self):
        """Test that zero rate limit means no limiting."""
        limiter = RateLimiter(requests_per_second=0.0)
        assert limiter.min_interval == 0

        # Should not block at all
        start = time.time()
        limiter.wait_if_needed()
        limiter.wait_if_needed()
        limiter.wait_if_needed()
        elapsed = time.time() - start

        assert elapsed < 0.1  # Should be instant

    def test_rate_limiting(self):
        """Test that rate limiting actually delays requests."""
        limiter = RateLimiter(requests_per_second=5.0)  # 0.2s between requests

        start = time.time()
        limiter.wait_if_needed()  # First call, no wait
        limiter.wait_if_needed()  # Should wait ~0.2s
        elapsed = time.time() - start

        assert elapsed >= 0.18  # Allow some tolerance
        assert elapsed < 0.3

    def test_multiple_requests(self):
        """Test multiple sequential requests."""
        limiter = RateLimiter(requests_per_second=10.0)  # 0.1s between requests

        start = time.time()
        for _ in range(3):
            limiter.wait_if_needed()
        elapsed = time.time() - start

        # Should wait ~0.2s total (3 requests = 2 intervals)
        assert elapsed >= 0.18
        assert elapsed < 0.3

    def test_decorator(self):
        """Test rate limiter as decorator."""
        limiter = RateLimiter(requests_per_second=5.0)

        call_count = 0

        @limiter
        def test_function():
            nonlocal call_count
            call_count += 1
            return call_count

        start = time.time()
        result1 = test_function()
        result2 = test_function()
        elapsed = time.time() - start

        assert result1 == 1
        assert result2 == 2
        assert elapsed >= 0.18  # Should have rate limited

    def test_get_rate_limiter_singleton(self):
        """Test that get_rate_limiter returns same instance for same service."""
        limiter1 = get_rate_limiter("test_service", 2.0)
        limiter2 = get_rate_limiter("test_service", 2.0)

        assert limiter1 is limiter2

    def test_get_rate_limiter_different_services(self):
        """Test that different services get different limiters."""
        limiter1 = get_rate_limiter("service1", 2.0)
        limiter2 = get_rate_limiter("service2", 3.0)

        assert limiter1 is not limiter2

    def test_thread_safety_basic(self):
        """Basic test that limiter doesn't crash with concurrent access."""
        import threading

        limiter = RateLimiter(requests_per_second=10.0)
        results = []

        def make_requests():
            for _ in range(5):
                limiter.wait_if_needed()
                results.append(time.time())

        threads = [threading.Thread(target=make_requests) for _ in range(2)]

        start = time.time()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.time() - start

        # Should have rate limited (10 requests at 10 req/s = ~0.9s)
        assert len(results) == 10
        assert elapsed >= 0.8
