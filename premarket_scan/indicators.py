"""Pure indicator functions. All operate on pandas DataFrames / Series and
return numpy-friendly outputs; no I/O, no state.

Bar DataFrames use lower-case columns: open, high, low, close, volume.
"""
from __future__ import annotations

from datetime import time

import numpy as np
import pandas as pd

REGULAR_OPEN = time(9, 30)
REGULAR_CLOSE = time(16, 0)


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def session_vwap(bars: pd.DataFrame) -> pd.Series:
    """Anchored (session-start) cumulative VWAP over a single session's bars."""
    typical = (bars["high"] + bars["low"] + bars["close"]) / 3.0
    pv = typical * bars["volume"]
    return pv.cumsum() / bars["volume"].cumsum().replace(0, np.nan)


def rvol_cumulative(
    session_bars: pd.DataFrame,
    intraday_baseline_by_minute: pd.Series,
) -> pd.Series:
    """Cumulative RVOL: sum(vol_so_far) / sum(baseline_vol_so_far).

    `intraday_baseline_by_minute` is a Series indexed by minute-of-day
    (`HH:MM`) giving the historical average volume for that minute.
    """
    if session_bars.empty:
        return pd.Series(dtype=float)
    minute_key = session_bars.index.strftime("%H:%M")
    baseline = intraday_baseline_by_minute.reindex(minute_key).fillna(0).values
    baseline_cum = np.cumsum(baseline)
    vol_cum = session_bars["volume"].cumsum().values
    with np.errstate(divide="ignore", invalid="ignore"):
        rv = np.where(baseline_cum > 0, vol_cum / baseline_cum, np.nan)
    return pd.Series(rv, index=session_bars.index)


def simple_rvol(volume: float, avg_baseline: float) -> float:
    if avg_baseline <= 0:
        return 0.0
    return float(volume) / float(avg_baseline)


def opening_range(
    session_bars: pd.DataFrame,
    minutes: int = 5,
) -> tuple[float, float] | None:
    """Return (OR_high, OR_low) from the first `minutes` of regular-hours bars.
    Returns None if there aren't enough post-open bars yet.
    """
    rth = session_bars[
        (session_bars.index.time >= REGULAR_OPEN)
        & (session_bars.index.time < REGULAR_CLOSE)
    ]
    if rth.empty:
        return None
    open_ts = rth.index[0]
    window = rth[rth.index < open_ts + pd.Timedelta(minutes=minutes)]
    if window.empty:
        return None
    return float(window["high"].max()), float(window["low"].min())


def premarket_high_low(session_bars: pd.DataFrame) -> tuple[float, float] | None:
    pm = session_bars[session_bars.index.time < REGULAR_OPEN]
    if pm.empty:
        return None
    return float(pm["high"].max()), float(pm["low"].min())


def atr(bars: pd.DataFrame, length: int = 14) -> pd.Series:
    prev_close = bars["close"].shift(1)
    tr = pd.concat(
        [
            bars["high"] - bars["low"],
            (bars["high"] - prev_close).abs(),
            (bars["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.rolling(length, min_periods=length).mean()


def zscore(series: pd.Series) -> pd.Series:
    """Cross-sectional z-score. Returns 0 where std == 0."""
    mu = series.mean()
    sd = series.std(ddof=0)
    if not sd or np.isnan(sd):
        return pd.Series(0.0, index=series.index)
    return (series - mu) / sd


def slope(series: pd.Series, lookback: int = 3) -> float:
    """Return the last-window linear slope of a Series (per bar)."""
    s = series.dropna().tail(lookback)
    if len(s) < 2:
        return 0.0
    x = np.arange(len(s), dtype=float)
    y = s.values.astype(float)
    m, _ = np.polyfit(x, y, 1)
    return float(m)
