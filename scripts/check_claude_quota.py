"""Pre-flight Claude quota guard.

Fetches the live 5-hour / 7-day utilization percentages from Anthropic's
`/api/oauth/usage` endpoint (the same one the in-CLI `/usage` slash
command uses) and refuses to proceed if the *current* utilization is
already at or above the headroom floor (default: refuse when 5h >= 80%
or 7d >= 80%).

Why this exists: heavy pipeline runs share Alex's Claude subscription
with his interactive Claude Code sessions. Burning the window mid-run
leaves him unable to use Claude for hours. This script is the safety net.

Important: Anthropic only exposes `utilization` as a 0-100 percent — not
raw token counts. There's no published per-tier cap, so we can't project
"will this run breach 80%?". We can only check current state. Caller is
responsible for sizing the run conservatively given the headroom shown.

The endpoint is *aggressively rate-limited* (github.com/anthropics/
claude-code/issues/31637 — sometimes locks to 5+ min between calls), so
we cache successful responses for `_CACHE_TTL` and degrade to the cache
when the live call returns 429.

Usage (standalone):
    python scripts/check_claude_quota.py

Usage (programmatic):
    from scripts.check_claude_quota import check_or_die
    check_or_die()

Exit codes:
    0 — safe to proceed
    1 — utilization breach: do NOT proceed
    2 — couldn't determine usage (no live data, no cache) — fail-closed
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_CREDENTIALS = Path.home() / ".claude" / ".credentials.json"
_CACHE_FILE = Path.home() / ".claude" / "_usage_cache.json"
_CACHE_TTL_SECONDS = 5 * 60  # 5 min — matches the endpoint's effective rate limit
_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
_DEFAULT_FLOOR_PCT = 80.0


def _load_token() -> str:
    with open(_CREDENTIALS) as f:
        return json.load(f)["claudeAiOauth"]["accessToken"]


def _fetch_live() -> dict:
    """Hit the /api/oauth/usage endpoint. Raises on non-2xx."""
    req = urllib.request.Request(
        _USAGE_URL,
        headers={
            "Authorization": f"Bearer {_load_token()}",
            "anthropic-beta": "oauth-2025-04-20",
            "Content-Type": "application/json",
            "User-Agent": "claude-cli/2.1.139",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def _read_cache() -> dict | None:
    """Return cached usage dict if fresher than _CACHE_TTL_SECONDS, else None."""
    if not _CACHE_FILE.exists():
        return None
    try:
        with open(_CACHE_FILE) as f:
            wrapped = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    age = time.time() - wrapped.get("cached_at", 0)
    if age > _CACHE_TTL_SECONDS:
        return None
    return wrapped["data"]


def _write_cache(data: dict) -> None:
    try:
        with open(_CACHE_FILE, "w") as f:
            json.dump({"cached_at": time.time(), "data": data}, f)
    except OSError:
        pass  # cache is best-effort


def get_usage(use_cache: bool = True) -> tuple[dict, str]:
    """Get current usage dict. Returns (data, source) where source is
    "live", "cache", or raises RuntimeError if both unavailable.

    Cache is checked before the live call (cheap path), and again as
    fallback if live returns 429.
    """
    if use_cache:
        cached = _read_cache()
        if cached is not None:
            return cached, "cache"
    try:
        data = _fetch_live()
        if "error" in data and (data["error"] or {}).get("type") == "rate_limit_error":
            # Endpoint is throttling us — fall through to cache below
            raise urllib.error.HTTPError(_USAGE_URL, 429, "rate_limited", {}, None)
        _write_cache(data)
        return data, "live"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        cached = _read_cache()
        if cached is not None:
            return cached, "cache"
        raise RuntimeError(
            "No live usage data (endpoint rate-limited or unreachable) and no cached "
            f"response within {_CACHE_TTL_SECONDS}s. Cannot make a safe go/no-go call."
        )


def _fmt_resets(iso: str) -> str:
    """Format an ISO timestamp as local-time HH:MM."""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone()
        return dt.strftime("%H:%M %Z")
    except (ValueError, TypeError):
        return iso or "?"


def summarize(data: dict, source: str) -> str:
    """One-line human summary of the usage payload."""
    parts = [f"[{source}]"]
    for key, label in [
        ("five_hour", "5h"),
        ("seven_day", "7d"),
        ("seven_day_opus", "7d-opus"),
    ]:
        sub = data.get(key)
        if not sub:
            continue
        u = sub.get("utilization", 0)
        r = _fmt_resets(sub.get("resets_at", ""))
        parts.append(f"{label}={u}% (resets {r})")
    return "  ".join(parts)


def check(
    floor_pct: float = _DEFAULT_FLOOR_PCT,
    use_cache: bool = True,
) -> tuple[bool, str, dict]:
    """Decide if it's safe to run.

    Returns (ok, message, data). ok=False means caller should abort.
    Raises RuntimeError if usage can't be determined at all — caller
    should treat that as a hard stop (fail-closed).
    """
    data, source = get_usage(use_cache=use_cache)
    summary = summarize(data, source)
    breaches: list[str] = []
    for key, label in [
        ("five_hour", "5h window"),
        ("seven_day", "7-day window"),
        ("seven_day_opus", "7-day Opus window"),
    ]:
        sub = data.get(key)
        if not sub:
            continue
        u = sub.get("utilization", 0)
        if u >= floor_pct:
            breaches.append(f"{label} at {u}% (>= {floor_pct}% floor)")
    if breaches:
        return (
            False,
            summary + "\nBREACH: " + "; ".join(breaches) + " — refusing to run.",
            data,
        )
    return True, summary + f"\nOK: all windows below {floor_pct}% floor.", data


def check_or_die(
    floor_pct: float = _DEFAULT_FLOOR_PCT,
    ignore: bool = False,
    use_cache: bool = True,
) -> None:
    """Exit non-zero on breach unless ignore=True."""
    try:
        ok, msg, _ = check(floor_pct=floor_pct, use_cache=use_cache)
    except RuntimeError as e:
        print(f"Quota guard FAIL-CLOSED: {e}", file=sys.stderr)
        if ignore:
            print("--ignore-quota-guard set; proceeding anyway.", file=sys.stderr)
            return
        sys.exit(2)
    print(msg, file=sys.stderr)
    if not ok:
        if ignore:
            print("--ignore-quota-guard set; proceeding despite breach.", file=sys.stderr)
            return
        sys.exit(1)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "--floor-pct",
        type=float,
        default=_DEFAULT_FLOOR_PCT,
        help=f"Refuse to run if any window utilization >= this. Default {_DEFAULT_FLOOR_PCT}.",
    )
    p.add_argument(
        "--no-cache",
        action="store_true",
        help="Force a live fetch even if a fresh cached response is available.",
    )
    p.add_argument(
        "--ignore",
        action="store_true",
        help="Print breach but exit 0 anyway (explicit human OK).",
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Emit the raw usage payload as JSON, then exit (no check).",
    )
    args = p.parse_args()

    if args.json:
        try:
            data, source = get_usage(use_cache=not args.no_cache)
        except RuntimeError as e:
            print(json.dumps({"error": str(e)}))
            return 2
        print(json.dumps({"source": source, "data": data}, indent=2))
        return 0

    try:
        ok, msg, _ = check(floor_pct=args.floor_pct, use_cache=not args.no_cache)
    except RuntimeError as e:
        print(f"Quota guard FAIL-CLOSED: {e}")
        return 0 if args.ignore else 2
    print(msg)
    if ok:
        return 0
    return 0 if args.ignore else 1


if __name__ == "__main__":
    raise SystemExit(main())
