"""Φ16 / workstream E — magnet-program p_admit overrides.

Magnet programs are district schools whose enrollment is determined by
a per-program lottery rather than by attendance boundary. Without an
override the access-set enumerator assigns them the same T2 district
default p_admit as a regular boundary school, which over-credits
high-demand magnets (Mission Bay HS, SDSCPA, Language Academy, Del
Lago Academy, etc.).

This module loads `.school_data_cache/magnet_padmit.json` — a small
hand-curated file mapping CDS → per-magnet p_admit — and exposes a
lookup helper used by `access_set.enumerate_access_set` when the
school's `magnet` flag is True.

The split with J.3 (per the v4.1 plan §E cross-reference): this
module handles QUANTITATIVE p_admit (probability of getting into the
lottery); J.3 handles STRUCTURAL filters (income / first-gen /
language / audition). When a magnet is audition-required, J.3's
`audition_skill_discount` further multiplies the p_admit emitted here.

Citations and per-magnet confidence live inline in the JSON file.
The current curation is the conservative-default tier (Source 3 in
the v4.1 J.2 taxonomy) — every entry is `confidence='low'` pending
real published magnet-program acceptance reports.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)

_DEFAULT_PATH = Path(".school_data_cache/magnet_padmit.json")


@dataclass(frozen=True)
class MagnetEntry:
    school_name: str
    cds: str
    p_admit: float
    notes: str = ""

    def __post_init__(self):
        """Clamp p_admit to [0.0, 1.0] — it's a probability by definition.

        Defense-in-depth against a typo in the hand-curated
        `magnet_padmit.json` (e.g., 1.5 where 0.15 was intended).
        Without this clamp, the typo'd value silently inflates the
        envelope_score in access_set.py and the operator wouldn't
        notice the bug until reviewing per-listing scores. Frozen
        dataclass requires `object.__setattr__` for self-mutation.
        """
        v = self.p_admit
        try:
            v_float = float(v)
        except (TypeError, ValueError):
            logger.warning(
                "MagnetEntry(%s).p_admit=%r non-numeric; clamped to 0.0",
                self.school_name, v,
            )
            object.__setattr__(self, "p_admit", 0.0)
            return
        if v_float != v_float:  # NaN check
            logger.warning(
                "MagnetEntry(%s).p_admit is NaN; clamped to 0.0",
                self.school_name,
            )
            object.__setattr__(self, "p_admit", 0.0)
            return
        if v_float < 0.0:
            logger.warning(
                "MagnetEntry(%s).p_admit=%.3f below [0, 1]; clamped to 0.0",
                self.school_name, v_float,
            )
            object.__setattr__(self, "p_admit", 0.0)
        elif v_float > 1.0:
            logger.warning(
                "MagnetEntry(%s).p_admit=%.3f above [0, 1]; clamped to 1.0",
                self.school_name, v_float,
            )
            object.__setattr__(self, "p_admit", 1.0)


@dataclass(frozen=True)
class MagnetDB:
    by_cds: dict[str, MagnetEntry] = field(default_factory=dict)
    confidence: str = "low"

    def lookup(self, cds: str | None) -> MagnetEntry | None:
        if cds and cds in self.by_cds:
            return self.by_cds[cds]
        return None


@lru_cache(maxsize=4)
def load_magnet_db(path: Path = _DEFAULT_PATH) -> MagnetDB:
    """Load the magnet-program p_admit overrides from the curated JSON.

    @lru_cache pins the parsed DB in memory for the process lifetime —
    access_set.enumerate_access_set calls this once per pass (3× per
    listing), and pre-cache that meant 3× JSON-parse per listing.
    MagnetDB is frozen so cache reuse is safe.

    A missing file is logged at info level and produces an empty DB —
    the access set then falls back to district-default T2 p_admit for
    every magnet (the pre-Φ16 behavior). This keeps the rest of the
    pipeline working when running on a fresh checkout before the data
    file is populated.
    """
    if not path.exists():
        logger.info(
            "Magnet p_admit curation missing (%s); access set falls back "
            "to district-default T2 for magnets.",
            path,
        )
        return MagnetDB(by_cds={}, confidence="low")
    with open(path) as f:
        data = json.load(f)
    out: dict[str, MagnetEntry] = {}
    for cds, raw in (data.get("by_cds") or {}).items():
        out[cds] = MagnetEntry(
            school_name=raw.get("school_name", ""),
            cds=cds,
            p_admit=float(raw["p_admit"]),
            notes=str(raw.get("notes", "")),
        )
    return MagnetDB(by_cds=out, confidence=str(data.get("_confidence", "low")))
