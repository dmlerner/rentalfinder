"""Unit tests for retry utilities."""

import pytest

from src.utils.retry import retry_with_backoff


class TestRetryWithBackoff:
    """Test retry decorator."""

    def test_success_on_first_try(self):
        """Test that function succeeds on first try without retries."""
        call_count = 0

        @retry_with_backoff(max_retries=3)
        def succeeds_immediately():
            nonlocal call_count
            call_count += 1
            return "success"

        result = succeeds_immediately()

        assert result == "success"
        assert call_count == 1

    def test_success_after_retries(self):
        """Test that function eventually succeeds after retries."""
        call_count = 0

        @retry_with_backoff(max_retries=3, initial_delay=0.01)
        def succeeds_on_third_try():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("Not yet")
            return "success"

        result = succeeds_on_third_try()

        assert result == "success"
        assert call_count == 3

    def test_exhausts_retries(self):
        """Test that exception is raised after exhausting retries."""
        call_count = 0

        @retry_with_backoff(max_retries=2, initial_delay=0.01)
        def always_fails():
            nonlocal call_count
            call_count += 1
            raise ValueError("Always fails")

        with pytest.raises(ValueError, match="Always fails"):
            always_fails()

        assert call_count == 3  # Initial try + 2 retries

    def test_only_retries_specified_exceptions(self):
        """Test that only specified exceptions trigger retries."""
        call_count = 0

        @retry_with_backoff(max_retries=3, initial_delay=0.01, exceptions=(ValueError,))
        def raises_wrong_exception():
            nonlocal call_count
            call_count += 1
            raise TypeError("Not a ValueError")

        with pytest.raises(TypeError):
            raises_wrong_exception()

        assert call_count == 1  # Should not retry

    def test_multiple_exception_types(self):
        """Test retrying on multiple exception types."""
        call_count = 0

        @retry_with_backoff(
            max_retries=3, initial_delay=0.01, exceptions=(ValueError, TypeError)
        )
        def raises_different_exceptions():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ValueError("First error")
            elif call_count == 2:
                raise TypeError("Second error")
            return "success"

        result = raises_different_exceptions()

        assert result == "success"
        assert call_count == 3

    def test_backoff_delay_increases(self):
        """Test that delay increases with backoff factor."""
        import time

        call_times = []

        @retry_with_backoff(max_retries=3, initial_delay=0.1, backoff_factor=2.0)
        def fails_with_timing():
            call_times.append(time.time())
            if len(call_times) < 3:
                raise ValueError("Retry")
            return "success"

        result = fails_with_timing()

        assert result == "success"
        assert len(call_times) == 3

        # Check delays increase (with tolerance for timing variance)
        delay1 = call_times[1] - call_times[0]
        delay2 = call_times[2] - call_times[1]

        assert delay1 >= 0.08  # ~0.1s
        assert delay2 >= 0.15  # ~0.2s (doubled)
        assert delay2 > delay1  # Second delay should be longer

    def test_zero_retries(self):
        """Test that max_retries=0 means no retries."""
        call_count = 0

        @retry_with_backoff(max_retries=0, initial_delay=0.01)
        def fails_immediately():
            nonlocal call_count
            call_count += 1
            raise ValueError("Fails")

        with pytest.raises(ValueError):
            fails_immediately()

        assert call_count == 1  # Only initial try, no retries

    def test_preserves_function_metadata(self):
        """Test that decorator preserves function name and docstring."""

        @retry_with_backoff(max_retries=3)
        def my_function():
            """My docstring."""
            return "result"

        assert my_function.__name__ == "my_function"
        assert my_function.__doc__ == "My docstring."
