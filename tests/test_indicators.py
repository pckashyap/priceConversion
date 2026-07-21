from datetime import datetime, time

import numpy as np
import pandas as pd
import pytest

from premarket_scan import indicators as ind

ET = "America/New_York"


def _bars(prices, volumes, start="2026-07-21 09:30", freq="1min"):
    idx = pd.date_range(start=start, periods=len(prices), freq=freq, tz=ET)
    return pd.DataFrame(
        {"open": prices, "high": prices, "low": prices, "close": prices, "volume": volumes},
        index=idx,
    )


def test_session_vwap_matches_manual():
    bars = _bars([10, 11, 12, 13], [100, 100, 100, 100])
    v = ind.session_vwap(bars)
    assert v.iloc[0] == pytest.approx(10.0)
    assert v.iloc[-1] == pytest.approx((10 + 11 + 12 + 13) / 4)


def test_ema_first_valid_index():
    s = pd.Series(np.arange(1, 21, dtype=float))
    e = ind.ema(s, span=9)
    assert e.iloc[:8].isna().all()
    assert not np.isnan(e.iloc[8])


def test_opening_range_5min():
    prices = [100, 101, 102, 103, 104, 105, 104, 103]
    bars = _bars(prices, [1_000] * len(prices))
    orh, orl = ind.opening_range(bars, minutes=5)
    assert orh == 104
    assert orl == 100


def test_opening_range_none_before_open():
    prices = [50, 51]
    bars = _bars(prices, [100, 100], start="2026-07-21 04:00")
    assert ind.opening_range(bars, minutes=5) is None


def test_premarket_high_low():
    pm_bars = _bars([10, 20, 15, 5], [100] * 4, start="2026-07-21 04:00")
    rth_bars = _bars([30, 31], [100, 100], start="2026-07-21 09:30")
    combined = pd.concat([pm_bars, rth_bars])
    hi, lo = ind.premarket_high_low(combined)
    assert hi == 20
    assert lo == 5


def test_zscore_zero_std_returns_zeros():
    s = pd.Series([5, 5, 5, 5])
    z = ind.zscore(s)
    assert (z == 0).all()


def test_zscore_normal():
    s = pd.Series([1, 2, 3, 4, 5])
    z = ind.zscore(s)
    assert z.mean() == pytest.approx(0.0, abs=1e-9)


def test_slope_positive_for_rising_series():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    assert ind.slope(s) > 0


def test_slope_zero_for_flat_series():
    s = pd.Series([3, 3, 3, 3, 3], dtype=float)
    assert ind.slope(s) == pytest.approx(0.0)


def test_atr_basic():
    bars = _bars([10, 11, 12, 13, 14], [100] * 5)
    bars["high"] = bars["close"] + 0.5
    bars["low"]  = bars["close"] - 0.5
    a = ind.atr(bars, length=3)
    assert a.iloc[:2].isna().all()
    assert not np.isnan(a.iloc[-1])


def test_rvol_cumulative_matches_expected():
    bars = _bars([10, 11, 12], [200, 200, 200])
    baseline = pd.Series(
        [100, 100, 100],
        index=[bars.index[0].strftime("%H:%M"),
               bars.index[1].strftime("%H:%M"),
               bars.index[2].strftime("%H:%M")],
    )
    rv = ind.rvol_cumulative(bars, baseline)
    assert rv.iloc[0] == pytest.approx(2.0)
    assert rv.iloc[-1] == pytest.approx(2.0)


def test_simple_rvol_guards_zero():
    assert ind.simple_rvol(100, 0) == 0.0
    assert ind.simple_rvol(100, 50) == 2.0
