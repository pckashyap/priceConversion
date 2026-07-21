from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from premarket_scan import confirmation, relative_strength
from premarket_scan.leadership import Leader

ET = "America/New_York"


def _make_session(rising: bool = True) -> pd.DataFrame:
    pm_idx = pd.date_range("2026-07-21 04:00", "2026-07-21 09:29", freq="1min", tz=ET)
    pm_close = np.linspace(100, 102, len(pm_idx))
    pm_vol = np.full(len(pm_idx), 5_000, dtype=int)

    rth_idx = pd.date_range("2026-07-21 09:30", "2026-07-21 10:30", freq="1min", tz=ET)
    if rising:
        rth_close = np.linspace(102.5, 108, len(rth_idx))
    else:
        rth_close = np.linspace(102.5, 100, len(rth_idx))
    rth_vol = np.full(len(rth_idx), 20_000, dtype=int)

    idx = pm_idx.append(rth_idx)
    close = np.concatenate([pm_close, rth_close])
    vol = np.concatenate([pm_vol, rth_vol])
    return pd.DataFrame(
        {
            "open": close,
            "high": close + 0.2,
            "low":  close - 0.2,
            "close": close,
            "volume": vol,
        },
        index=idx,
    )


def _leader() -> Leader:
    return Leader(
        ticker="NVDA",
        sector="Technology",
        score=10.0,
        pct_change_pm=5.0,
        rvol=3.0,
        new_pm_high=True,
        has_catalyst=True,
        float_rotation=0.02,
        extended_pct=5.0,
    )


def test_confirmation_fires_when_all_rules_pass():
    bars = _make_session(rising=True)
    baseline = pd.Series(1_000, index=bars.index.strftime("%H:%M"))
    setup = confirmation.confirm(
        _leader(),
        bars,
        baseline,
        opening_range_minutes=5,
        min_cumulative_rvol=1.5,
    )
    assert setup is not None
    assert setup.check.all_pass
    assert setup.trigger_price > setup.vwap
    assert setup.trigger_price > setup.or_high
    assert setup.trigger_price > setup.pm_high


def test_confirmation_returns_none_when_falling():
    bars = _make_session(rising=False)
    baseline = pd.Series(1_000, index=bars.index.strftime("%H:%M"))
    setup = confirmation.confirm(
        _leader(),
        bars,
        baseline,
        opening_range_minutes=5,
        min_cumulative_rvol=1.5,
    )
    assert setup is None


def test_rs_score_positive_when_stock_outperforms_etf():
    stock = _make_session(rising=True)
    etf_idx = stock.index
    flat = np.full(len(etf_idx), 50.0)
    etf = pd.DataFrame(
        {"open": flat, "high": flat, "low": flat, "close": flat, "volume": 1_000},
        index=etf_idx,
    )
    rs = relative_strength.compute("NVDA", "Technology", "XLK", stock, etf)
    assert rs is not None
    assert rs.rs_score > 0


def test_rs_bars_below_zero_streak():
    s = pd.Series([1.0, 0.5, -0.2, -0.3, -0.1])
    assert relative_strength.bars_below_zero(s) == 3
    s2 = pd.Series([-1.0, 0.5, 0.2])
    assert relative_strength.bars_below_zero(s2) == 0
