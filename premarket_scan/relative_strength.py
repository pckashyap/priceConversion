"""Stage 6 — Relative Strength vs sector ETF.

RS_ratio(t) = (stock_price(t) / stock_price(open))
            / (sector_etf(t)  / sector_etf(open))

RS_score    = (RS_ratio - 1) * 100        # in "% outperformance"

Positive score => outperforming the sector at time t.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time

import numpy as np
import pandas as pd

from .indicators import REGULAR_OPEN


@dataclass
class RSResult:
    ticker: str
    sector: str
    etf: str
    open_stock: float
    open_etf: float
    last_stock: float
    last_etf: float
    rs_ratio: float
    rs_score: float
    series: pd.Series          # rs_score over time (Eastern-indexed)


def _session_open_price(bars: pd.DataFrame) -> float | None:
    rth = bars[bars.index.time >= REGULAR_OPEN]
    if rth.empty:
        return None
    return float(rth["open"].iloc[0])


def compute(
    ticker: str,
    sector: str,
    etf: str,
    stock_bars: pd.DataFrame,
    etf_bars: pd.DataFrame,
) -> RSResult | None:
    if stock_bars.empty or etf_bars.empty:
        return None

    open_s = _session_open_price(stock_bars)
    open_e = _session_open_price(etf_bars)
    if not open_s or not open_e:
        return None

    aligned = stock_bars[["close"]].join(
        etf_bars[["close"]].rename(columns={"close": "etf_close"}),
        how="inner",
    )
    if aligned.empty:
        return None

    stock_ret = aligned["close"] / open_s
    etf_ret   = aligned["etf_close"] / open_e
    with np.errstate(divide="ignore", invalid="ignore"):
        rs_ratio = stock_ret / etf_ret.replace(0, np.nan)
    rs_score = (rs_ratio - 1.0) * 100.0

    return RSResult(
        ticker=ticker,
        sector=sector,
        etf=etf,
        open_stock=open_s,
        open_etf=open_e,
        last_stock=float(aligned["close"].iloc[-1]),
        last_etf=float(aligned["etf_close"].iloc[-1]),
        rs_ratio=float(rs_ratio.iloc[-1]),
        rs_score=float(rs_score.iloc[-1]),
        series=rs_score,
    )


def bars_below_zero(series: pd.Series) -> int:
    """Longest trailing streak where rs_score < 0. Used for the trailing rule."""
    if series.empty:
        return 0
    tail = series.dropna().values[::-1]
    n = 0
    for v in tail:
        if v < 0:
            n += 1
        else:
            break
    return n
