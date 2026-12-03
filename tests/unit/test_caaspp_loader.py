"""Cache-presence behavior for caaspp_loader.load_caaspp.

The three operational states the loader has to handle gracefully:

1. Neither cache nor zip on disk → FileNotFoundError (operator hasn't
   set up data at all).
2. Zip present, cache missing → parse zip (normal first-run).
3. Cache present, zip missing → serve cache (operator deleted the zip
   post-caching; this matches acgr_loader's behavior).

The "cache present + stale schema + zip missing" edge case still
serves the cache rather than crashing — the alternative is a hard
fail when an operator who's downstream-dependent on the data finds
themselves blocked because the upstream zip was rotated out.
"""

from __future__ import annotations

import json

import pytest

from src.scoring.caaspp_loader import load_caaspp


def test_missing_both_zip_and_cache_raises(tmp_path):
    """No data anywhere → FileNotFoundError with both paths in message."""
    zip_path = tmp_path / "no_zip.zip"
    cache_path = tmp_path / "no_cache.json"
    with pytest.raises(FileNotFoundError, match="CAASPP data missing"):
        load_caaspp(zip_path=zip_path, cache_path=cache_path)


def test_cache_present_zip_missing_serves_cache(tmp_path):
    """The operational state the bug fixed: cache on disk, raw zip gone."""
    zip_path = tmp_path / "deleted_zip.zip"
    cache_path = tmp_path / "cached.json"
    payload = {
        "del norte": {
            "name": "Del Norte High",
            "school_code": "37683381234567",
            "ela_pct": 75.0,
            "math_pct": 60.0,
            "ela_exceeded_pct": 30.0,
            "math_exceeded_pct": 20.0,
            "n_ela": 400,
            "n_math": 400,
        }
    }
    cache_path.write_text(json.dumps(payload))

    out = load_caaspp(zip_path=zip_path, cache_path=cache_path)
    assert out == payload  # served verbatim, no re-parse attempted
