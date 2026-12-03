"""Shared check for whether the school-scoring data files are on disk.

Tests that exercise the full school-scoring stack (boundary.py + the
loaders + score_house) skip when the data files aren't present so the
test suite stays portable across machines that haven't downloaded
~80 MB of CDE source data.

Each loader (caaspp_loader / acgr_loader / cgr_loader / pubschls_loader)
accepts EITHER the raw CDE file OR a parsed-JSON cache. This helper
checks both via the actual cache filenames — replacing the pre-existing
inline `p.with_suffix(p.suffix + '.json').exists()` pattern that
checked the wrong cache paths (e.g., looked for `pubschls.txt.json` when
the actual cache is `pubschls_parsed.json`) and therefore never matched.

The previous broken OR-branch meant operators who'd done a "kept cache,
deleted raw" cleanup saw tests skip silently even though the loaders
would have loaded fine. This module makes the check honest.
"""

from __future__ import annotations

from pathlib import Path

# Mapping from raw-file path → parsed-cache path. SABS has no separate
# cache file (geopandas loads the .gpkg directly), so it maps to None.
_CACHE_MAP: dict[str, str | None] = {
    ".school_data_cache/boundary/sd_county_sabs.gpkg": None,
    ".school_data_cache/sb_ca2024_all_37_csv_v1.zip":
        ".school_data_cache/caaspp_parsed.json",
    ".school_data_cache/sb_ca2022_all_37_csv_v1.zip":
        ".school_data_cache/caaspp_multi_year.json",
    ".school_data_cache/sb_ca2023_all_37_csv_v1.zip":
        ".school_data_cache/caaspp_multi_year.json",
    ".school_data_cache/acgr24.txt":
        ".school_data_cache/acgr_parsed.json",
    ".school_data_cache/cgr12mo23.txt":
        ".school_data_cache/cgr12mo23_parsed.json",
    ".school_data_cache/pubschls.txt":
        ".school_data_cache/pubschls_parsed.json",
}


def school_data_loadable(*paths: Path) -> bool:
    """True when every path has either the raw file or a parsed cache present.

    Args:
        paths: raw-file paths the caller expects to be present.

    Returns:
        True if each path's raw file exists OR (when the raw is missing)
        the corresponding parsed-cache file exists. False if any path
        has neither.

    Unknown paths fall back to the raw-only existence check — the
    helper doesn't pretend to know about caches it hasn't been
    configured for.
    """
    for p in paths:
        if p.exists():
            continue
        cache_str = _CACHE_MAP.get(str(p))
        if cache_str is not None and Path(cache_str).exists():
            continue
        return False
    return True
