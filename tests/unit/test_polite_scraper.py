"""Tests for scripts.lib.polite_scraper (workstream K.2 / Φ0.5).

Covers the §K.2 policy contract: robots.txt enforcement, per-host rate
limit, daily quota, bulk-mode cap + cooldown, backoff schedule, cache
behavior, sources.md audit, block logging.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from scripts.lib.polite_scraper import (
    BackoffExhausted,
    BulkJobConflict,
    BulkJobMissingId,
    HostBlocked,
    PoliteScraper,
    PoliteScraperError,
    QuotaExceeded,
    RobotsBlocked,
    ScrapeResult,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def tick(self, seconds: float) -> None:
        self.t += seconds


class FakeSleeper:
    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        self.clock.tick(seconds)


class FakeTransport:
    """Configurable HTTP transport. Each call advances pointers.

    `script` is a list of (status, headers, body) for each *url* in
    matching order, or a dict {url_prefix: queue} for fine-grained
    control. Use `default` for unspecified URLs.
    """

    def __init__(
        self,
        *,
        default: tuple[int, dict, bytes] = (200, {}, b"OK"),
        responses: dict[str, list] | None = None,
        robots_body: bytes | None = None,
        robots_status: int = 404,
    ) -> None:
        self.default = default
        self.responses = responses or {}
        self.robots_body = robots_body
        self.robots_status = robots_status
        self.calls: list[tuple[str, str, dict]] = []

    def __call__(self, method: str, url: str, headers: dict, timeout: float):
        self.calls.append((method, url, dict(headers)))
        if url.endswith("/robots.txt"):
            if self.robots_body is not None:
                return (self.robots_status if self.robots_status else 200, {}, self.robots_body)
            return (self.robots_status, {}, b"")
        for prefix, queue in self.responses.items():
            if url.startswith(prefix) and queue:
                return queue.pop(0)
        return self.default


def _make_scraper(
    tmp_path: Path,
    *,
    transport: FakeTransport,
    clock: FakeClock | None = None,
    sleeper: FakeSleeper | None = None,
    today: date | None = None,
    bulk_job_id: str | None = None,
    bulk_cap_per_day: int | None = None,
    routine_cap_per_day: int = 300,
    min_interval_s: float = 1.0,
) -> tuple[PoliteScraper, FakeClock, FakeSleeper]:
    # Default bulk_cap to routine_cap so the constructor doesn't require
    # a bulk_job_id unless the caller explicitly bumps the cap.
    if bulk_cap_per_day is None:
        bulk_cap_per_day = routine_cap_per_day
    clock = clock or FakeClock()
    sleeper = sleeper or FakeSleeper(clock)
    today = today or date(2026, 5, 17)
    now_utc = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    scraper = PoliteScraper(
        cache_root=tmp_path / "locator_raw",
        sources_md=tmp_path / "locator_sources.md",
        validation_dir=tmp_path / "validation",
        bulk_job_id=bulk_job_id,
        bulk_cap_per_day=bulk_cap_per_day,
        routine_cap_per_day=routine_cap_per_day,
        min_interval_s=min_interval_s,
        clock=clock,
        sleep=sleeper,
        date_today=lambda: today,
        now_utc=lambda: now_utc,
        transport=transport,
    )
    return scraper, clock, sleeper


# ---------------------------------------------------------------------------
# robots.txt
# ---------------------------------------------------------------------------


def test_robots_disallow_blocks_fetch(tmp_path):
    """robots.txt with Disallow: / for our UA → RobotsBlocked, no real fetch."""
    robots = b"User-agent: *\nDisallow: /\n"
    transport = FakeTransport(robots_body=robots, robots_status=200)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    with pytest.raises(RobotsBlocked):
        scraper.fetch("https://example.org/locator")

    assert any(c[1].endswith("/robots.txt") for c in transport.calls)
    assert not any(c[1].endswith("/locator") for c in transport.calls), \
        "real URL must not be fetched when robots disallows"


def test_robots_allow_permits_fetch(tmp_path):
    """robots.txt that allows the path → fetch proceeds."""
    robots = b"User-agent: *\nAllow: /\n"
    transport = FakeTransport(robots_body=robots, robots_status=200)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    r = scraper.fetch("https://example.org/locator")
    assert r.status_code == 200
    assert r.from_cache is False


def test_missing_robots_assumes_allowed(tmp_path):
    """A 404 on /robots.txt is treated as 'no robots present, allowed'."""
    transport = FakeTransport(robots_status=404)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    r = scraper.fetch("https://example.org/locator")
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------


def test_rate_limit_enforces_one_second_gap(tmp_path):
    """Back-to-back requests sleep until ≥1s has elapsed since the prior."""
    transport = FakeTransport()
    scraper, clock, sleeper = _make_scraper(tmp_path, transport=transport)

    scraper.fetch("https://example.org/a")
    # The second request to the same host should trigger a wait_for_slot.
    sleep_calls_before = len(sleeper.calls)
    scraper.fetch("https://example.org/b")
    # Find a sleep call ≈ min_interval_s in the rate-limit window.
    rate_sleeps = [s for s in sleeper.calls[sleep_calls_before:] if s > 0.5]
    assert rate_sleeps, f"expected rate-limit sleep ≥0.5s; got {sleeper.calls}"


def test_rate_limit_skipped_after_interval(tmp_path):
    """If ≥1s already elapsed (e.g. clock-tick from caller), no extra sleep."""
    transport = FakeTransport()
    scraper, clock, sleeper = _make_scraper(tmp_path, transport=transport)

    scraper.fetch("https://example.org/a")
    clock.tick(2.0)  # caller-side delay
    sleeps_before = list(sleeper.calls)
    scraper.fetch("https://example.org/b")
    new_sleeps = sleeper.calls[len(sleeps_before):]
    # New sleeps may include the no-op (delay=0) from _fetch_with_backoff,
    # but no rate-limit sleep should be > 0.5s.
    assert not any(s > 0.5 for s in new_sleeps), \
        f"unexpected rate-limit sleep after 2s elapsed: {new_sleeps}"


# ---------------------------------------------------------------------------
# Daily quota
# ---------------------------------------------------------------------------


def test_quota_exceeded_raises_after_routine_cap(tmp_path):
    """Hitting routine_cap_per_day for the host raises QuotaExceeded."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(
        tmp_path, transport=transport,
        routine_cap_per_day=3,  # tiny cap for the test
    )

    for i in range(3):
        scraper.fetch(f"https://example.org/p{i}")
    with pytest.raises(QuotaExceeded) as excinfo:
        scraper.fetch("https://example.org/over")
    assert excinfo.value.cap == 3
    assert excinfo.value.count >= 3


def test_quota_independent_per_host(tmp_path):
    """Hitting host A's cap does not exhaust host B."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(
        tmp_path, transport=transport, routine_cap_per_day=2,
    )

    scraper.fetch("https://a.example/x")
    scraper.fetch("https://a.example/y")
    with pytest.raises(QuotaExceeded):
        scraper.fetch("https://a.example/z")
    # host B still has full quota
    scraper.fetch("https://b.example/x")


def test_quota_resets_on_new_day(tmp_path):
    """Counter is keyed by date — a new day's first fetch should succeed."""
    transport = FakeTransport()
    today = [date(2026, 5, 17)]
    clock = FakeClock()
    sleeper = FakeSleeper(clock)
    scraper = PoliteScraper(
        cache_root=tmp_path / "locator_raw",
        sources_md=tmp_path / "locator_sources.md",
        validation_dir=tmp_path / "validation",
        routine_cap_per_day=2,
        min_interval_s=1.0,
        clock=clock,
        sleep=sleeper,
        date_today=lambda: today[0],
        now_utc=lambda: datetime.combine(today[0], datetime.min.time(), tzinfo=timezone.utc),
        transport=transport,
    )
    scraper.fetch("https://example.org/a")
    scraper.fetch("https://example.org/b")
    with pytest.raises(QuotaExceeded):
        scraper.fetch("https://example.org/c")
    # Advance the day
    today[0] = date(2026, 5, 18)
    # Fresh PoliteScraper required to pick up new day — but quota file
    # is keyed by date, so even the existing instance should now succeed
    # (no other instance state is involved in the date check).
    r = scraper.fetch("https://example.org/d")
    assert r.status_code == 200


# ---------------------------------------------------------------------------
# Bulk mode
# ---------------------------------------------------------------------------


def test_bulk_mode_raises_cap(tmp_path):
    """With bulk_job_id, the daily cap is the bulk cap (e.g. 1000)."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(
        tmp_path, transport=transport,
        routine_cap_per_day=3,
        bulk_cap_per_day=10,
        bulk_job_id="J1",
    )

    # 5 fetches well under the 10-cap, but over the 3-routine-cap.
    for i in range(5):
        scraper.fetch(f"https://example.org/p{i}")


def test_bulk_mode_requires_job_id(tmp_path):
    """bulk_cap_per_day > routine_cap requires bulk_job_id."""
    transport = FakeTransport()
    with pytest.raises(BulkJobMissingId):
        PoliteScraper(
            cache_root=tmp_path / "locator_raw",
            sources_md=tmp_path / "x.md",
            validation_dir=tmp_path / "validation",
            routine_cap_per_day=300,
            bulk_cap_per_day=1000,
            bulk_job_id=None,
            transport=transport,
        )


def test_bulk_cooldown_blocks_new_job_within_7d(tmp_path):
    """Two different bulk jobs against the same host within 7 days: blocked."""
    transport = FakeTransport()
    today_a = date(2026, 5, 17)
    sc_a, *_ = _make_scraper(
        tmp_path, transport=transport,
        bulk_job_id="A", bulk_cap_per_day=10, routine_cap_per_day=3, today=today_a,
    )
    sc_a.fetch("https://example.org/p1")

    # Same host, different job_id, 3 days later → conflict
    today_b = date(2026, 5, 20)
    transport2 = FakeTransport()
    sc_b, *_ = _make_scraper(
        tmp_path, transport=transport2,
        bulk_job_id="B", bulk_cap_per_day=10, routine_cap_per_day=3, today=today_b,
    )
    with pytest.raises(BulkJobConflict):
        sc_b.fetch("https://example.org/p2")


def test_bulk_cooldown_passes_after_7d(tmp_path):
    """After ≥7 days, a different bulk job is allowed."""
    transport = FakeTransport()
    today_a = date(2026, 5, 17)
    sc_a, *_ = _make_scraper(
        tmp_path, transport=transport,
        bulk_job_id="A", bulk_cap_per_day=10, routine_cap_per_day=3, today=today_a,
    )
    sc_a.fetch("https://example.org/p1")

    today_b = date(2026, 5, 25)  # 8 days later
    transport2 = FakeTransport()
    sc_b, *_ = _make_scraper(
        tmp_path, transport=transport2,
        bulk_job_id="B", bulk_cap_per_day=10, routine_cap_per_day=3, today=today_b,
    )
    sc_b.fetch("https://example.org/p2")  # should not raise


def test_bulk_same_job_can_resume(tmp_path):
    """Re-running the *same* job_id doesn't trigger cooldown."""
    transport = FakeTransport()
    sc_a, *_ = _make_scraper(
        tmp_path, transport=transport,
        bulk_job_id="A", bulk_cap_per_day=10, routine_cap_per_day=3,
    )
    sc_a.fetch("https://example.org/p1")

    transport2 = FakeTransport()
    sc_b, *_ = _make_scraper(
        tmp_path, transport=transport2,
        bulk_job_id="A", bulk_cap_per_day=10, routine_cap_per_day=3,
    )
    sc_b.fetch("https://example.org/p2")  # same job → ok


# ---------------------------------------------------------------------------
# Backoff
# ---------------------------------------------------------------------------


def test_backoff_retries_on_429_then_succeeds(tmp_path):
    """429 → 429 → 200 should succeed after two retries."""
    responses = {
        "https://example.org/x": [
            (429, {}, b""),
            (429, {}, b""),
            (200, {}, b"final"),
        ],
    }
    transport = FakeTransport(responses=responses)
    scraper, _, sleeper = _make_scraper(tmp_path, transport=transport)

    r = scraper.fetch("https://example.org/x")
    assert r.status_code == 200
    assert r.content_bytes == b"final"
    # Should have slept 2s and 8s (the first two backoff slots).
    backoff_sleeps = [s for s in sleeper.calls if s >= 2.0]
    assert 2.0 in backoff_sleeps and 8.0 in backoff_sleeps


def test_backoff_exhausted_raises(tmp_path):
    """All retries fail with 503 → BackoffExhausted."""
    responses = {
        "https://example.org/x": [
            (503, {}, b""), (503, {}, b""), (503, {}, b""), (503, {}, b""),
        ],
    }
    transport = FakeTransport(responses=responses)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    with pytest.raises(BackoffExhausted) as excinfo:
        scraper.fetch("https://example.org/x")
    assert excinfo.value.last_status == 503


def test_403_raises_host_blocked_and_logs(tmp_path):
    """403 logged to validation/{date}_locator_blocks.json and raised."""
    responses = {"https://example.org/x": [(403, {}, b"")]}
    transport = FakeTransport(responses=responses)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    with pytest.raises(HostBlocked):
        scraper.fetch("https://example.org/x")

    block_log = tmp_path / "validation" / "2026-05-17_locator_blocks.json"
    assert block_log.exists()
    import json
    records = json.loads(block_log.read_text())
    assert len(records) == 1
    assert records[0]["url"] == "https://example.org/x"
    assert records[0]["status"] == 403


# ---------------------------------------------------------------------------
# Caching
# ---------------------------------------------------------------------------


def test_second_fetch_serves_from_cache(tmp_path):
    """Second fetch of the same URL returns from_cache=True; no transport call."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    r1 = scraper.fetch("https://example.org/x")
    assert r1.from_cache is False
    calls_after_first = len([c for c in transport.calls if not c[1].endswith("/robots.txt")])

    r2 = scraper.fetch("https://example.org/x")
    assert r2.from_cache is True
    assert r2.content_bytes == r1.content_bytes
    # No new real-URL transport call.
    calls_after_second = len([c for c in transport.calls if not c[1].endswith("/robots.txt")])
    assert calls_after_second == calls_after_first


def test_force_refresh_bypasses_cache(tmp_path):
    """force_refresh=True triggers a fresh fetch even with a cached response."""
    responses = {
        "https://example.org/x": [(200, {}, b"first"), (200, {}, b"second")],
    }
    transport = FakeTransport(responses=responses)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    r1 = scraper.fetch("https://example.org/x")
    assert r1.content_bytes == b"first"
    r2 = scraper.fetch("https://example.org/x", force_refresh=True)
    assert r2.from_cache is False
    assert r2.content_bytes == b"second"


def test_cache_quota_not_double_counted(tmp_path):
    """Cached fetches do not consume daily quota."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(
        tmp_path, transport=transport,
        routine_cap_per_day=2,
    )
    scraper.fetch("https://example.org/x")
    # Cached re-reads should not bump the quota.
    for _ in range(10):
        scraper.fetch("https://example.org/x")
    # Still have quota for one more *new* URL.
    scraper.fetch("https://example.org/y")
    with pytest.raises(QuotaExceeded):
        scraper.fetch("https://example.org/z")


# ---------------------------------------------------------------------------
# User-Agent & sources doc
# ---------------------------------------------------------------------------


def test_user_agent_is_identifying(tmp_path):
    """The transport receives our identifying User-Agent."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(tmp_path, transport=transport)
    scraper.fetch("https://example.org/x")
    ua_seen = [c[2].get("User-Agent", "") for c in transport.calls]
    assert all("RentalFinder-school-boundary-research" in ua for ua in ua_seen), ua_seen
    assert all("you@example.com" in ua for ua in ua_seen), ua_seen


def test_sources_md_records_first_scrape_per_host(tmp_path):
    """First scrape per host appends to locator_sources.md; subsequent
    scrapes of the same host do not duplicate the row."""
    transport = FakeTransport()
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    scraper.fetch("https://a.example/x", tos_url="https://a.example/terms")
    scraper.fetch("https://a.example/y")  # same host
    scraper.fetch("https://b.example/x")

    md = (tmp_path / "locator_sources.md").read_text()
    # Header is present once.
    assert md.count("| Host | First URL |") == 1
    # One row per host.
    assert md.count("| a.example |") == 1
    assert md.count("| b.example |") == 1
    # TOS URL recorded.
    assert "https://a.example/terms" in md


# ---------------------------------------------------------------------------
# ScrapeResult helpers
# ---------------------------------------------------------------------------


def test_scrape_result_decodes_text_and_json(tmp_path):
    """ScrapeResult.content_text + .json() work for utf-8 bodies."""
    body = b'{"district": "Bonsall"}'
    responses = {"https://example.org/x": [(200, {}, body)]}
    transport = FakeTransport(responses=responses)
    scraper, *_ = _make_scraper(tmp_path, transport=transport)

    r = scraper.fetch("https://example.org/x")
    assert r.content_text == '{"district": "Bonsall"}'
    assert r.json() == {"district": "Bonsall"}
