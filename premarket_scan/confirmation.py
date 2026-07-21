"""Stage 5 — Post-open confirmation.

Waits for the regular session and requires all of:
  * price > VWAP and VWAP sloping up
  * break of opening-range high
  * reclaim of premarket high
  * cumulative RVOL >= threshold
  * 9 EMA > 20 EMA on the trigger timeframe
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pandas as pd

from . import indicators as ind
from .leadership import Leader


@dataclass
class ConfirmationCheck:
    price_above_vwap: bool
    vwap_sloping_up: bool
    broke_or_high: bool
    reclaimed_pm_high: bool
    rvol_ok: bool
    ema9_gt_ema20: bool

    @property
    def all_pass(self) -> bool:
        return all(vars(self).values())


@dataclass
class ConfirmedSetup:
    leader: Leader
    trigger_time: pd.Timestamp
    trigger_price: float
    vwap: float
    or_high: float
    or_low: float
    pm_high: float
    cumulative_rvol: float
    ema9: float
    ema20: float
    check: ConfirmationCheck


def confirm(
    leader: Leader,
    session_bars: pd.DataFrame,
    intraday_baseline_by_minute: pd.Series,
    *,
    opening_range_minutes: int = 5,
    min_cumulative_rvol: float = 2.0,
    require_price_above_vwap: bool = True,
    require_vwap_sloping_up: bool = True,
    require_break_of_or_high: bool = True,
    require_reclaim_of_pm_high: bool = True,
    require_ema9_gt_ema20: bool = True,
    ema_fast: int = 9,
    ema_slow: int = 20,
) -> Optional[ConfirmedSetup]:
    """Return the first bar where every enabled rule passes; None otherwise."""
    if session_bars.empty:
        return None

    # Isolate the latest session so cross-day bars don't leak into VWAP / RVOL.
    latest = session_bars.index.date.max()
    today_bars = session_bars[session_bars.index.date == latest]
    if today_bars.empty:
        return None

    pmhl = ind.premarket_high_low(today_bars)
    pm_high = pmhl[0] if pmhl else float("nan")

    orh = ind.opening_range(today_bars, minutes=opening_range_minutes)
    if not orh:
        return None
    or_high, or_low = orh

    rth = today_bars[today_bars.index.time >= ind.REGULAR_OPEN]
    if rth.empty:
        return None

    vwap = ind.session_vwap(rth)
    ema_f = ind.ema(rth["close"], ema_fast)
    ema_s = ind.ema(rth["close"], ema_slow)
    rvol_c = ind.rvol_cumulative(rth, intraday_baseline_by_minute)

    open_ts = rth.index[0]
    or_end  = open_ts + pd.Timedelta(minutes=opening_range_minutes)

    for i, ts in enumerate(rth.index):
        if ts < or_end:
            continue
        price = float(rth["close"].iloc[i])
        v = float(vwap.iloc[i])
        e_fast = float(ema_f.iloc[i]) if pd.notna(ema_f.iloc[i]) else None
        e_slow = float(ema_s.iloc[i]) if pd.notna(ema_s.iloc[i]) else None
        rv = float(rvol_c.iloc[i]) if pd.notna(rvol_c.iloc[i]) else 0.0
        vwap_slope = ind.slope(vwap.iloc[: i + 1], lookback=5)

        check = ConfirmationCheck(
            price_above_vwap  = (price > v) if require_price_above_vwap else True,
            vwap_sloping_up   = (vwap_slope > 0) if require_vwap_sloping_up else True,
            broke_or_high     = (price > or_high) if require_break_of_or_high else True,
            reclaimed_pm_high = (price > pm_high) if require_reclaim_of_pm_high else True,
            rvol_ok           = rv >= min_cumulative_rvol,
            ema9_gt_ema20     = (
                (e_fast is not None and e_slow is not None and e_fast > e_slow)
                if require_ema9_gt_ema20 else True
            ),
        )
        if check.all_pass:
            return ConfirmedSetup(
                leader=leader,
                trigger_time=ts,
                trigger_price=price,
                vwap=v,
                or_high=or_high,
                or_low=or_low,
                pm_high=pm_high,
                cumulative_rvol=rv,
                ema9=e_fast or float("nan"),
                ema20=e_slow or float("nan"),
                check=check,
            )
    return None
