"""Polite, robots-aware HTTP scraper for school-district sources.

Used by school-scoring workstreams B/H/J/K to scrape district-locator
APIs, school-choice reports, IDT reports, and HS-boundary artifacts
without burning publishers' bandwidth or inviting cease-and-desist.

Per docs/plans/2026-05-17-school-scoring-complete-sd-coverage.md
§K.2, the policy enforced here is:

- robots.txt honored per host. If a fetch is disallowed, raise
  `RobotsBlocked` and fail loud — never silently bypass.
- 1 request per second per host, single-threaded per host.
- 300 requests per host per calendar day (routine mode). Locator
  scrapes that hit the cap raise `QuotaExceeded`.
- One-off bulk mode raises the daily cap to 1000 but requires
  `bulk_job_id` and enforces a 7-day cooldown per host so two bulk
  jobs cannot stack on the same host.
- Exponential backoff on 429 / 5xx: 2s, 8s, 32s, then abort and
  raise `BackoffExhausted`.
- Identifying User-Agent string so a district admin can email rather
  than block.
- Every successful response cached under
  `{cache_root}/{host}/{request_hash}.json`. Re-runs serve from cache
  unless `force_refresh=True`.
- Block events (403 / 410) logged to `validation/{date}_locator_
  blocks.json` and `HostBlocked` raised.
- First scrape per host appends a row to
  `.school_data_cache/locator_sources.md` capturing the URL, ToS link,
  and date so we have an audit trail.

The actual HTTP layer is injected so tests don't hit the network.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import urllib.parse
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import requests

logger = logging.getLogger(__name__)

_DEFAULT_USER_AGENT = (
    "RentalFinder-school-boundary-research "
    "(contact: you@example.com)"
)

# Per-host limits, mirroring the §K.2 policy.
_DEFAULT_ROUTINE_CAP = 300
_DEFAULT_BULK_CAP = 1000
_DEFAULT_MIN_INTERVAL_S = 1.0
_BACKOFF_SCHEDULE_S: tuple[float, ...] = (2.0, 8.0, 32.0)
_BULK_COOLDOWN_DAYS = 7
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_BLOCK_STATUSES = frozenset({403, 410})


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScrapeResult:
    """Result of a successful fetch (cache hit or live)."""

    url: str
    status_code: int
    headers: dict
    content_bytes: bytes
    from_cache: bool
    fetched_at_iso: str

    @property
    def content_text(self) -> str:
        return self.content_bytes.decode("utf-8", errors="replace")

    def json(self) -> dict | list:
        return json.loads(self.content_text)


class PoliteScraperError(Exception):
    """Base class for all polite_scraper failures."""


class RobotsBlocked(PoliteScraperError):
    """robots.txt disallows the URL for our User-Agent."""

    def __init__(self, url: str, robots_url: str) -> None:
        super().__init__(
            f"robots.txt at {robots_url} disallows {url} for our User-Agent. "
            f"Manual triage required — do not bypass."
        )
        self.url = url
        self.robots_url = robots_url


class QuotaExceeded(PoliteScraperError):
    """Daily per-host quota is reached."""

    def __init__(self, host: str, count: int, cap: int) -> None:
        super().__init__(
            f"Daily quota for {host} exceeded: {count} ≥ {cap}. "
            f"Retry after midnight UTC."
        )
        self.host = host
        self.count = count
        self.cap = cap


class BackoffExhausted(PoliteScraperError):
    """429/5xx persisted past the backoff schedule."""

    def __init__(self, url: str, last_status: int) -> None:
        super().__init__(
            f"Backoff exhausted for {url}: still returning HTTP {last_status} "
            f"after {len(_BACKOFF_SCHEDULE_S)} retries."
        )
        self.url = url
        self.last_status = last_status


class HostBlocked(PoliteScraperError):
    """Host returned a hard-block status (403/410). Logged + raised."""

    def __init__(self, url: str, status_code: int) -> None:
        super().__init__(
            f"Host hard-blocked {url} with HTTP {status_code}. "
            f"Fall back to next-best data source per §K.2."
        )
        self.url = url
        self.status_code = status_code


class BulkJobConflict(PoliteScraperError):
    """Another bulk job ran against this host within the cooldown window."""

    def __init__(self, host: str, last_job_id: str, last_run_iso: str) -> None:
        super().__init__(
            f"Bulk job for {host} blocked: prior job {last_job_id!r} ran at "
            f"{last_run_iso}, within the {_BULK_COOLDOWN_DAYS}-day cooldown."
        )
        self.host = host
        self.last_job_id = last_job_id
        self.last_run_iso = last_run_iso


class BulkJobMissingId(PoliteScraperError):
    """bulk_cap_per_day > routine_cap requires a bulk_job_id."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _host_of(url: str) -> str:
    netloc = urllib.parse.urlparse(url).netloc.lower()
    if not netloc:
        raise ValueError(f"URL has no host component: {url!r}")
    return netloc


def _hash_url(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def _real_transport(method: str, url: str, headers: dict, timeout: float) -> tuple[int, dict, bytes]:
    """Default HTTP transport: requests.request → (status, headers, bytes)."""
    resp = requests.request(method, url, headers=headers, timeout=timeout, allow_redirects=True)
    return resp.status_code, dict(resp.headers), resp.content


# ---------------------------------------------------------------------------
# PoliteScraper
# ---------------------------------------------------------------------------


@dataclass
class _HostState:
    """Per-host state held in memory for the lifetime of a scraper."""

    last_request_monotonic: float | None = None
    robots: urllib.robotparser.RobotFileParser | None = None
    robots_url: str | None = None
    robots_loaded: bool = False
    sources_md_written: bool = False


class PoliteScraper:
    """Politely fetches URLs from one or more hosts, with caching + caps.

    The scraper is single-threaded per host by construction (it serializes
    every request through one process-wide instance). For multi-process
    or multi-thread orchestration, use one instance per worker and rely on
    the daily-quota file for cross-process coordination.
    """

    def __init__(
        self,
        *,
        cache_root: Path = Path(".school_data_cache/locator_raw"),
        sources_md: Path = Path(".school_data_cache/locator_sources.md"),
        validation_dir: Path = Path("validation"),
        bulk_job_id: str | None = None,
        bulk_cap_per_day: int | None = None,
        routine_cap_per_day: int = _DEFAULT_ROUTINE_CAP,
        min_interval_s: float = _DEFAULT_MIN_INTERVAL_S,
        user_agent: str = _DEFAULT_USER_AGENT,
        request_timeout_s: float = 30.0,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
        date_today: Callable[[], date] | None = None,
        now_utc: Callable[[], datetime] | None = None,
        transport: Callable[[str, str, dict, float], tuple[int, dict, bytes]] | None = None,
    ) -> None:
        self._cache_root = cache_root
        self._sources_md = sources_md
        self._validation_dir = validation_dir
        self._bulk_job_id = bulk_job_id
        self._routine_cap = routine_cap_per_day
        # Semantics:
        #   bulk_job_id=None              → daily cap = routine_cap.
        #   bulk_job_id set, cap=None     → daily cap = _DEFAULT_BULK_CAP (1000).
        #   bulk_job_id set, cap explicit → daily cap = cap.
        # Bulk-cap may not be raised without naming a job — that's how we
        # keep traffic attributable across runs.
        if bulk_job_id is None:
            if bulk_cap_per_day is not None and bulk_cap_per_day > routine_cap_per_day:
                raise BulkJobMissingId(
                    "bulk_cap_per_day exceeds routine_cap but no bulk_job_id "
                    "was supplied — bulk mode requires an explicit job id."
                )
            self._daily_cap = routine_cap_per_day
        else:
            self._daily_cap = bulk_cap_per_day if bulk_cap_per_day is not None else _DEFAULT_BULK_CAP
        self._min_interval_s = min_interval_s
        self._user_agent = user_agent
        self._timeout_s = request_timeout_s
        self._clock = clock or time.monotonic
        self._sleep = sleep or time.sleep
        self._date_today = date_today or (lambda: datetime.now(timezone.utc).date())
        self._now_utc = now_utc or (lambda: datetime.now(timezone.utc))
        self._transport = transport or _real_transport
        self._host_state: dict[str, _HostState] = {}

    # ---- Public API ----

    def fetch(
        self,
        url: str,
        *,
        force_refresh: bool = False,
        tos_url: str | None = None,
    ) -> ScrapeResult:
        """Fetch `url`, honoring policy. Returns from cache when possible."""
        host = _host_of(url)
        state = self._host_state.setdefault(host, _HostState())

        # Cache-first.
        cache_path = self._cache_path(host, url)
        if not force_refresh and cache_path.exists():
            return self._load_from_cache(cache_path)

        # robots.txt next.
        self._ensure_robots(host, state)
        if state.robots is not None and not state.robots.can_fetch(self._user_agent, url):
            raise RobotsBlocked(url, state.robots_url or f"https://{host}/robots.txt")

        # Daily quota check + bulk-job cooldown (bulk only).
        self._check_quota(host)
        if self._bulk_job_id is not None:
            self._check_bulk_cooldown(host)

        # Rate-limit gate.
        self._wait_for_slot(state)

        # Source documentation on first scrape per host per run.
        if not state.sources_md_written:
            self._append_source_md(host, url, tos_url)
            state.sources_md_written = True

        # The actual fetch with backoff on transient failures.
        result = self._fetch_with_backoff(url, host)

        # Persist cache + accounting (only on success).
        state.last_request_monotonic = self._clock()
        self._increment_quota(host)
        if self._bulk_job_id is not None:
            self._record_bulk_progress(host)
        self._save_to_cache(cache_path, result)
        return result

    # ---- robots.txt ----

    def _ensure_robots(self, host: str, state: _HostState) -> None:
        if state.robots_loaded:
            return
        state.robots_loaded = True
        robots_url = f"https://{host}/robots.txt"
        state.robots_url = robots_url
        try:
            status, _hdrs, body = self._transport(
                "GET", robots_url, {"User-Agent": self._user_agent}, self._timeout_s
            )
        except Exception as e:
            logger.warning("Could not fetch %s: %s — assuming allowed", robots_url, e)
            state.robots = None
            return
        if status >= 400:
            # No robots.txt or inaccessible → assume allowed, per RFC 9309.
            state.robots = None
            return
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(body.decode("utf-8", errors="replace").splitlines())
        state.robots = parser

    # ---- Quota & bulk cooldown ----

    def _quota_path(self, host: str) -> Path:
        return self._cache_root / host / "_quota.json"

    def _check_quota(self, host: str) -> None:
        path = self._quota_path(host)
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text())
        except Exception:
            return
        today = self._date_today().isoformat()
        count = int(data.get(today, 0))
        if count >= self._daily_cap:
            raise QuotaExceeded(host, count, self._daily_cap)

    def _increment_quota(self, host: str) -> None:
        path = self._quota_path(host)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text())
            except Exception:
                data = {}
        today = self._date_today().isoformat()
        data[today] = int(data.get(today, 0)) + 1
        # Prune entries older than 90 days to keep the file small.
        cutoff = self._date_today().toordinal() - 90
        for k in list(data.keys()):
            try:
                if date.fromisoformat(k).toordinal() < cutoff:
                    del data[k]
            except ValueError:
                del data[k]
        path.write_text(json.dumps(data, indent=2, sort_keys=True))

    def _bulk_log_path(self) -> Path:
        return self._cache_root / "_bulk_jobs.log"

    def _check_bulk_cooldown(self, host: str) -> None:
        path = self._bulk_log_path()
        if not path.exists():
            return
        cutoff_ord = self._date_today().toordinal() - _BULK_COOLDOWN_DAYS
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("host") != host:
                continue
            if rec.get("job_id") == self._bulk_job_id:
                # Resuming the same job — allowed.
                continue
            run_iso = rec.get("started_at", "")
            try:
                run_date = datetime.fromisoformat(run_iso).date()
            except ValueError:
                continue
            if run_date.toordinal() >= cutoff_ord:
                raise BulkJobConflict(host, rec.get("job_id", "?"), run_iso)

    def _record_bulk_progress(self, host: str) -> None:
        # Idempotent start record: first request of a (job_id, host) pair
        # writes the start row; subsequent requests are no-ops because
        # _check_bulk_cooldown tolerates same-job entries.
        path = self._bulk_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("host") == host and rec.get("job_id") == self._bulk_job_id:
                    return
        with path.open("a") as f:
            f.write(json.dumps({
                "host": host,
                "job_id": self._bulk_job_id,
                "started_at": self._now_utc().isoformat(),
            }) + "\n")

    # ---- Rate limit ----

    def _wait_for_slot(self, state: _HostState) -> None:
        if state.last_request_monotonic is None:
            return
        elapsed = self._clock() - state.last_request_monotonic
        remaining = self._min_interval_s - elapsed
        if remaining > 0:
            self._sleep(remaining)

    # ---- Cache ----

    def _cache_path(self, host: str, url: str) -> Path:
        return self._cache_root / host / f"{_hash_url(url)}.json"

    def _save_to_cache(self, path: Path, result: ScrapeResult) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "url": result.url,
            "status_code": result.status_code,
            "headers": result.headers,
            "content_b64": result.content_bytes.hex(),
            "fetched_at_iso": result.fetched_at_iso,
        }, indent=2))

    def _load_from_cache(self, path: Path) -> ScrapeResult:
        data = json.loads(path.read_text())
        return ScrapeResult(
            url=data["url"],
            status_code=int(data["status_code"]),
            headers=data.get("headers", {}),
            content_bytes=bytes.fromhex(data["content_b64"]),
            from_cache=True,
            fetched_at_iso=data["fetched_at_iso"],
        )

    # ---- Sources doc ----

    def _append_source_md(self, host: str, url: str, tos_url: str | None) -> None:
        self._sources_md.parent.mkdir(parents=True, exist_ok=True)
        if not self._sources_md.exists():
            self._sources_md.write_text(
                "# Locator sources audit\n\n"
                "Append-only record of every district / calibration source "
                "scraped via polite_scraper. Per §K.2 — TOS link + first-"
                "scrape date + whether the district was contacted in "
                "advance. Update the contact column when correspondence "
                "happens.\n\n"
                "| Host | First URL | First scrape (UTC) | ToS / robots | "
                "Contacted? |\n"
                "|---|---|---|---|---|\n"
            )
        line = (
            f"| {host} | {url} | {self._now_utc().isoformat()} | "
            f"{tos_url or '(unspecified)'} | no |\n"
        )
        # Skip if this host already has a row.
        existing = self._sources_md.read_text()
        if f"| {host} |" in existing:
            return
        with self._sources_md.open("a") as f:
            f.write(line)

    # ---- Block log ----

    def _log_block(self, url: str, status: int) -> None:
        self._validation_dir.mkdir(parents=True, exist_ok=True)
        path = self._validation_dir / f"{self._date_today().isoformat()}_locator_blocks.json"
        records = []
        if path.exists():
            try:
                records = json.loads(path.read_text())
            except Exception:
                records = []
        records.append({
            "url": url,
            "host": _host_of(url),
            "status": status,
            "logged_at": self._now_utc().isoformat(),
        })
        path.write_text(json.dumps(records, indent=2))

    # ---- Fetch + backoff ----

    def _fetch_with_backoff(self, url: str, host: str) -> ScrapeResult:
        attempts: list[int] = []
        last_status = -1
        for delay in (0.0, *_BACKOFF_SCHEDULE_S):
            if delay > 0:
                self._sleep(delay)
            try:
                status, headers, body = self._transport(
                    "GET", url, {"User-Agent": self._user_agent}, self._timeout_s
                )
            except Exception as e:
                logger.warning("Transport error fetching %s: %s", url, e)
                last_status = -1
                attempts.append(last_status)
                continue
            if status in _BLOCK_STATUSES:
                self._log_block(url, status)
                raise HostBlocked(url, status)
            if status in _RETRY_STATUSES:
                last_status = status
                attempts.append(status)
                logger.info("Got HTTP %d from %s; will retry", status, url)
                continue
            if 200 <= status < 400:
                return ScrapeResult(
                    url=url,
                    status_code=status,
                    headers=headers,
                    content_bytes=body,
                    from_cache=False,
                    fetched_at_iso=self._now_utc().isoformat(),
                )
            # Other 4xx — fail loud, do not retry.
            raise PoliteScraperError(
                f"Unexpected HTTP {status} from {url}; not retrying."
            )
        raise BackoffExhausted(url, last_status)
