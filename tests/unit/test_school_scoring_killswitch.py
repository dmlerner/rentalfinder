"""§G kill-switch + missing-data fallback matrix tests.

The v4.1 plan §G specifies deterministic behavior across all failure
modes. This file covers the row that's testable today —
`lottery_layer_enabled=False` makes envelope == floor for every
listing, T2/T3/T4 flags False, no exceptions.

Other rows in the matrix (`on_calibration_missing` = fail_loud, stale
> fail_days) test more cleanly once Φ4/Φ5/Φ6 calibration JSONs are
populated and carry real source_published_date values.
"""

from __future__ import annotations
from pathlib import Path

import pytest
from tests._school_data_helpers import school_data_loadable

SABS_GPKG = Path(".school_data_cache/boundary/sd_county_sabs.gpkg")
PUBSCHLS = Path(".school_data_cache/pubschls.txt")
CAASPP = Path(".school_data_cache/sb_ca2024_all_37_csv_v1.zip")
ACGR = Path(".school_data_cache/acgr24.txt")
CGR = Path(".school_data_cache/cgr12mo23.txt")

_have_data = school_data_loadable(*[SABS_GPKG, CAASPP, ACGR, CGR, PUBSCHLS])

pytestmark = pytest.mark.skipif(
    not _have_data,
    reason="school data files not all present",
)


def _signals():
    from src.scoring.caaspp_loader import load_caaspp
    from src.scoring.acgr_loader import load_acgr
    from src.scoring.schools.cgr_loader import load_cgr
    from src.scoring.schools.caaspp_trend import load_caaspp_multi_year
    return dict(
        caaspp=load_caaspp(),
        acgr=load_acgr(),
        cgr=load_cgr(),
        caaspp_trend=load_caaspp_multi_year(),
    )


# Spread across SABS-covered + inferred + lottery-only-T4 territory so the
# kill switch is exercised against every access-set scenario.
_CASES = [
    ("Carmel Valley TP-zone", 32.9281, -117.19765),
    ("UC/UTC SDUSD",          32.870, -117.222),
    ("4S Ranch Del Norte",    33.03445, -117.10952),
    ("SITE-N Bonsall inferred", 39.296, -105.176),
    ("Oakdale inferred",       39.038, -104.866),
]


@pytest.mark.parametrize("label,lat,lon", _CASES)
def test_killswitch_collapses_envelope_to_floor(label, lat, lon):
    """With lottery_layer_enabled=False, envelope == floor for every listing.

    The v4.1 §G acceptance criterion: 'lottery_layer_enabled: false on
    a user's config produces envelope == floor for every listing, no
    exceptions.' This is the literal acceptance — the off-mode envelope
    drops *both* the ceiling+trend blend and the lottery lift, leaving
    only the floor signal. Operators use it as an audit fallback when
    they suspect the lottery / ceiling layers are misbehaving.

    Note: the off-mode envelope may exceed the on-mode envelope when
    the ceiling/trend signals are pessimistic relative to floor (e.g.,
    weak top-quartile %). This is correct — the on-mode composite
    blend is a richer signal than the bare floor.
    """
    from src.scoring.schools.house import score_house
    signals = _signals()

    off = score_house(lat, lon, **signals, lottery_layer_enabled=False)

    # The off-state envelope must equal its floor exactly — the §G
    # acceptance criterion in literal form.
    if off.envelope_composite is not None and off.floor_composite is not None:
        assert off.envelope_composite == pytest.approx(off.floor_composite), (
            f"{label}: kill-switch did not collapse envelope to floor "
            f"(envelope={off.envelope_composite}, floor={off.floor_composite})"
        )


@pytest.mark.parametrize("label,lat,lon", _CASES)
def test_killswitch_zeroes_t2_t3_t4_flags(label, lat, lon):
    """T2/T3/T4 reachability flags are all False when the kill switch is on."""
    from src.scoring.schools.house import score_house
    h = score_house(lat, lon, **_signals(), lottery_layer_enabled=False)
    t = h.top_hs_access
    assert t is not None
    assert t.top_hs_reachable_T2 is False, f"{label}: T2 should be off"
    assert t.top_hs_reachable_T3 is False, f"{label}: T3 should be off"
    assert t.top_hs_reachable_T4 is False, f"{label}: T4 should be off"


def test_killswitch_preserves_t1_flag():
    """T1 zoning comes from the assigned-school path, NOT the lottery layer —
    it must remain accurate even with lottery_layer_enabled=False."""
    from src.scoring.schools.house import score_house
    h = score_house(
        32.9281, -117.19765,  # TP-zoned address
        **_signals(),
        lottery_layer_enabled=False,
    )
    assert h.top_hs_access is not None
    # TP is in the focus list → T1 stays True regardless of kill switch.
    assert h.top_hs_access.top_hs_reachable_T1 is True


def test_killswitch_preserves_floor_components():
    """Per-level floor scores must NOT change when lottery is killed —
    they come from CAASPP/ACGR/CGR, not from T2/T4 enumeration."""
    from src.scoring.schools.house import score_house
    signals = _signals()
    lat, lon = 32.9281, -117.19765  # TP-zone

    on = score_house(lat, lon, **signals, lottery_layer_enabled=True)
    off = score_house(lat, lon, **signals, lottery_layer_enabled=False)

    assert on.floor_composite == off.floor_composite
    # Per-level scores also unchanged.
    assert on.quality_E.composite == off.quality_E.composite
    assert on.quality_M.composite == off.quality_M.composite
    assert on.quality_H.composite == off.quality_H.composite


def test_killswitch_default_is_on():
    """The default `lottery_layer_enabled=True` keeps the legacy path active."""
    from src.scoring.schools.house import score_house
    # Calling score_house without specifying the flag should produce
    # the same result as explicitly passing True.
    signals = _signals()
    default = score_house(32.9281, -117.19765, **signals)
    explicit = score_house(32.9281, -117.19765, **signals, lottery_layer_enabled=True)
    assert default.envelope_composite == explicit.envelope_composite


def test_userscorer_threads_killswitch_from_config():
    """UserScorer reads config.school_scoring['lottery_layer_enabled'] and
    threads it into score_house."""
    from src.scoring.user_scorer import UserScorer
    from src.user_config import UserConfig

    cfg_off = UserConfig(
        name="Test", email="", sheet_id="abc",
        listing_mode="buy",
        school_scoring={"lottery_layer_enabled": False},
    )
    cfg_on = UserConfig(
        name="Test", email="", sheet_id="abc",
        listing_mode="buy",
        school_scoring={"lottery_layer_enabled": True},
    )
    listing = {"latitude": 32.9281, "longitude": -117.19765}

    off_out = UserScorer(cfg_off)._schools_to_details(listing)
    on_out = UserScorer(cfg_on)._schools_to_details(listing)

    assert off_out is not None and on_out is not None
    # §G acceptance: off-mode envelope equals floor exactly.
    if off_out["school_envelope"] is not None and off_out["school_floor"] is not None:
        assert off_out["school_envelope"] == pytest.approx(off_out["school_floor"])
    # T2/T4 reachability flags off in kill-switch mode.
    assert off_out["school_top_hs_reachable_T2"] is False
    assert off_out["school_top_hs_reachable_T4"] is False
    # on-mode envelope is computed by the richer blend — usually distinct
    # from floor; we don't constrain direction here.
    assert on_out["school_envelope"] is not None


def test_userscorer_defaults_to_lottery_layer_on():
    """A UserConfig with no school_scoring block defaults to lottery layer on."""
    from src.scoring.user_scorer import UserScorer
    from src.user_config import UserConfig

    cfg = UserConfig(name="Test", email="", sheet_id="abc")
    scorer = UserScorer(cfg)
    assert scorer._lottery_layer_enabled() is True
