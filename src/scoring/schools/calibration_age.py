"""Calibration-JSON staleness audit (Φ4.5 / workstream K.1).

The school-scoring system depends on per-school p_admit calibration
JSONs published by districts / charters. The audit tracks how old each
calibration entry is relative to "today" via its
`source_published_date` field — at some point a p_admit that was
accurate 2 years ago is no longer load-bearing for a buyer making a
10-year housing decision today.

Files walked by default (per `DEFAULT_CALIBRATION_FILES`):

    .school_data_cache/top_hs_padmit.json   (J.2 / Φ4 — pending external data)
    .school_data_cache/charter_padmit.json  (C.2 / Φ5 — pending external data)
    .school_data_cache/t2_padmit.json       (C.3 / Φ6 — pending external data)
    .school_data_cache/school_eligibility.json (J.3 / Φ8 — shipped)

For files whose entries don't carry `source_published_date` (the
shipped `school_eligibility.json` is in this state today — its
flags are stable booleans, not time-sensitive calibrations), the
walker skips those entries and the audit reports zero aging signal
from that file. This is intentional: eligibility flags don't age the
way lottery odds do, so they only carry citations, not dates.

The audit exposes the result to two consumers:

1. **Per-listing surfacing** — the max age across calibration entries
   becomes `custom_scores.school_calibration_max_age_days`, rendered
   by the Φ1 column wiring. The renderer flags ≥`warn_days` and
   ≥`fail_days` per the §G matrix.

2. **On-demand CLI audit** (`scripts/check_calibration_staleness.py`)
   produces a summary report `validation/{date}_staleness.json` and
   exits nonzero when any entry exceeds `fail_days`. Run manually
   before a search session to confirm calibration freshness; not
   auto-scheduled (per the runbook §6, single-developer cron isn't
   justified).

The §G fallback matrix encodes the user-facing behavior:

    Stale > warn_days  → lottery layer still applied; column flags
                         affected listings (amber).
    Stale > fail_days  → that calibration entry's contribution is
                         dropped (envelope contribution = 0 for that
                         lookup); the age column flags the row (red).

Today the Φ4/Φ5/Φ6 p_admit JSONs aren't populated (external data
sourcing pending), so `_calibration_max_age()` in user_scorer returns
None for every listing. The audit framework is fully wired and waits
for the data.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, asdict
from datetime import date
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)


DEFAULT_CALIBRATION_FILES: tuple[Path, ...] = (
    # Per-entry-dated files (Φ4 / Φ5 / Φ6 — blocked on data sourcing,
    # Φ8 — shipped 2026-05-18). The walker yields one entry per
    # calibrated row.
    Path(".school_data_cache/top_hs_padmit.json"),
    Path(".school_data_cache/charter_padmit.json"),
    Path(".school_data_cache/t2_padmit.json"),
    Path(".school_data_cache/school_eligibility.json"),
    # File-level-dated files (Φ16 / Φ8 — shipped 2026-05-18). The
    # walker yields a single `__file_level__` entry sourced from the
    # top-level `_curated_date` field — added 2026-05-19 to close the
    # prior coverage gap (these files weren't tracked by the audit at
    # all, even though they're shipped calibration data).
    Path(".school_data_cache/magnet_padmit.json"),
    Path(".school_data_cache/audition_base_rates.json"),
)

# Defaults from §G `staleness.*`. Caller-overridable via user config.
DEFAULT_WARN_DAYS = 400
DEFAULT_FAIL_DAYS = 730


@dataclass(frozen=True)
class CalibrationEntryAge:
    """One calibrated entry's age, derived from its source_published_date."""

    file: str
    key: str
    source_published_date: str  # ISO date string; empty string if unparseable
    age_days: int  # -1 when source_published_date was unparseable


@dataclass(frozen=True)
class StalenessReport:
    """Audit result for the whole calibration set."""

    entries: tuple[CalibrationEntryAge, ...]
    warn_days: int
    fail_days: int
    # Files the audit was asked to walk. Each entry has the path and
    # whether the file existed at audit time. A missing file is a
    # distinct signal from "file exists but has 0 calibrated entries":
    # the former means the operator hasn't run the template generator
    # yet, the latter means they've run it but haven't filled rows in.
    file_presence: tuple[tuple[str, bool], ...] = ()

    @property
    def n_total(self) -> int:
        return len(self.entries)

    @property
    def n_unparseable(self) -> int:
        return sum(1 for e in self.entries if e.age_days < 0)

    @property
    def n_warn(self) -> int:
        """Entries in the warn zone: warn_days ≤ age_days < fail_days."""
        return sum(
            1 for e in self.entries
            if e.age_days >= 0
            and self.warn_days <= e.age_days < self.fail_days
        )

    @property
    def n_fail(self) -> int:
        """Entries past the fail threshold."""
        return sum(1 for e in self.entries if e.age_days >= self.fail_days)

    @property
    def missing_files(self) -> tuple[str, ...]:
        """Files the audit was asked to walk that don't exist on disk."""
        return tuple(path for path, present in self.file_presence if not present)

    def max_age_days(self) -> int | None:
        """Max age across all parseable entries (None if none parsed)."""
        ages = [e.age_days for e in self.entries if e.age_days >= 0]
        return max(ages) if ages else None

    def to_dict(self) -> dict:
        return {
            "entries": [asdict(e) for e in self.entries],
            "warn_days": self.warn_days,
            "fail_days": self.fail_days,
            "n_total": self.n_total,
            "n_warn": self.n_warn,
            "n_fail": self.n_fail,
            "n_unparseable": self.n_unparseable,
            "max_age_days": self.max_age_days(),
            "file_presence": [
                {"path": p, "present": pr} for p, pr in self.file_presence
            ],
            "missing_files": list(self.missing_files),
        }


def _parse_iso_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s.strip())
    except (ValueError, AttributeError):
        return None


def _walk_calibration_json(path: Path) -> Iterable[tuple[str, dict]]:
    """Yield (key, entry) pairs from one calibration JSON file.

    Supported shapes:
    - `{key: entry}` — flat map (charter_padmit / t2_padmit shape)
    - `{key: {tier: entry}}` — per-tier nested map (top_hs_padmit shape)
    - File-level only: when no per-entry dates exist, synthesize one
      pseudo-entry from the top-level `_curated_date` field. This
      lets the audit cover magnet_padmit / audition_base_rates which
      carry only a single file-level curation date instead of per-row
      stamps. The synthesized entry has `source_published_date` set
      to `_curated_date` and key `__file_level__`.

    Entries that aren't dicts are skipped (the JSON file may carry
    metadata at the top level which isn't an entry).
    """
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Could not parse %s for staleness audit: %s", path, e)
        return
    if not isinstance(data, dict):
        return
    yielded = False
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        # Heuristic: an entry carries source_published_date directly, OR
        # it's a per-tier map whose values carry it.
        if "source_published_date" in value or "year" in value:
            yield (key, value)
            yielded = True
        else:
            for sub_key, sub_value in value.items():
                if not isinstance(sub_value, dict):
                    continue
                if "source_published_date" in sub_value or "year" in sub_value:
                    yield (f"{key}::{sub_key}", sub_value)
                    yielded = True
    # File-level fallback: when no per-entry dates were yielded but
    # the file carries a `_curated_date` top-level metadata field
    # (magnet_padmit / audition_base_rates pattern), synthesize one
    # pseudo-entry so the file is included in the staleness audit at
    # the file level. Without this, files curated at the file level
    # were silently absent from the audit even though they contained
    # operationally-relevant calibration data.
    if not yielded:
        curated = data.get("_curated_date")
        if isinstance(curated, str) and curated.strip():
            yield ("__file_level__", {
                "source_published_date": curated.strip(),
            })


def audit_calibration_files(
    files: Iterable[Path] = DEFAULT_CALIBRATION_FILES,
    *,
    today: date | None = None,
    warn_days: int = DEFAULT_WARN_DAYS,
    fail_days: int = DEFAULT_FAIL_DAYS,
) -> StalenessReport:
    """Walk the calibration JSONs and compute per-entry age in days.

    Args:
        files: paths to the JSONs to audit. Missing files are skipped.
        today: date to compute age against (defaults to today's date).
        warn_days, fail_days: thresholds for `n_warn` / `n_fail`.

    Returns:
        StalenessReport with per-entry CalibrationEntryAge + aggregate
        counts. Empty entries tuple when no files have parseable data.
    """
    today = today or date.today()
    entries: list[CalibrationEntryAge] = []
    presence: list[tuple[str, bool]] = []
    for path in files:
        presence.append((str(path), path.exists()))
        for key, entry in _walk_calibration_json(path):
            iso = entry.get("source_published_date", "") or ""
            published = _parse_iso_date(iso)
            if published is None:
                age = -1
            else:
                age = (today - published).days
            entries.append(CalibrationEntryAge(
                file=str(path),
                key=key,
                source_published_date=iso if isinstance(iso, str) else "",
                age_days=age,
            ))
    return StalenessReport(
        entries=tuple(entries),
        warn_days=warn_days,
        fail_days=fail_days,
        file_presence=tuple(presence),
    )


def write_audit_report(
    report: StalenessReport,
    *,
    log_dir: Path = Path("validation"),
    today: date | None = None,
) -> Path:
    """Persist the staleness audit to `validation/{date}_staleness.json`."""
    today = today or date.today()
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{today.isoformat()}_staleness.json"
    path.write_text(json.dumps(report.to_dict(), indent=2))
    return path


def fails_audit(report: StalenessReport) -> bool:
    """True if any calibration entry's age exceeds fail_days."""
    return report.n_fail > 0
