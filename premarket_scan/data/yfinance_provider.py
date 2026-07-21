"""Reference DataProvider backed by yfinance.

yfinance is an optional dependency; import it lazily so the rest of the package
works without it (for tests, or when a user brings their own provider).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Iterable, Optional

import pandas as pd

from .provider import DataProvider, TickerSnapshot

ET = "America/New_York"


class YFinanceProvider(DataProvider):
    def __init__(self):
        try:
            import yfinance as yf  # noqa: F401
        except ImportError as e:
            raise ImportError(
                "yfinance is required for YFinanceProvider. "
                "Install with: pip install yfinance"
            ) from e

    def premarket_snapshot(
        self,
        tickers: Iterable[str],
        as_of: Optional[datetime] = None,
    ) -> list[TickerSnapshot]:
        import yfinance as yf

        as_of = (as_of or datetime.now(tz=pd.Timestamp.now(tz=ET).tz)).astimezone(
            pd.Timestamp.now(tz=ET).tz
        )
        snaps: list[TickerSnapshot] = []

        for tk in tickers:
            try:
                snap = self._one_snapshot(tk, as_of, yf)
            except Exception:
                continue
            if snap is not None:
                snaps.append(snap)
        return snaps

    def _one_snapshot(self, tk: str, as_of, yf_mod) -> Optional[TickerSnapshot]:
        # 5 days of 1m bars with pre/post for the current session PM window
        bars = yf_mod.download(
            tk,
            period="5d",
            interval="1m",
            prepost=True,
            auto_adjust=False,
            progress=False,
            threads=False,
        )
        if bars is None or bars.empty:
            return None
        if isinstance(bars.columns, pd.MultiIndex):
            bars.columns = bars.columns.get_level_values(0)
        bars = bars.tz_convert(ET) if bars.index.tzinfo else bars.tz_localize(ET)

        session_day = as_of.date()
        pm = bars[
            (bars.index.date == session_day)
            & (bars.index.time >= time(4, 0))
            & (bars.index.time < time(9, 30))
        ]
        if pm.empty:
            return None

        daily = self.daily_bars(tk, lookback_days=30)
        if daily.empty:
            return None
        prior = daily.iloc[-1]

        pm_volume = int(pm["Volume"].sum())
        typical = (pm["High"] + pm["Low"] + pm["Close"]) / 3
        pm_vwap = float((typical * pm["Volume"]).sum() / max(pm["Volume"].sum(), 1))

        info_float = None
        try:
            info = yf_mod.Ticker(tk).get_info()
            info_float = info.get("floatShares") or info.get("sharesOutstanding")
        except Exception:
            info_float = None

        return TickerSnapshot(
            ticker=tk,
            prior_close=float(prior["Close"]),
            prior_high=float(prior["High"]),
            prior_low=float(prior["Low"]),
            pm_high=float(pm["High"].max()),
            pm_low=float(pm["Low"].min()),
            pm_last=float(pm["Close"].iloc[-1]),
            pm_volume=pm_volume,
            pm_vwap=pm_vwap,
            avg_daily_volume_20=float(daily["Volume"].tail(20).mean()),
            float_shares=int(info_float) if info_float else None,
            ma20_daily=float(daily["Close"].tail(20).mean()),
        )

    def intraday_bars(
        self,
        ticker: str,
        interval_minutes: int = 1,
        include_premarket: bool = True,
        session_date: Optional[date] = None,
    ) -> pd.DataFrame:
        import yfinance as yf

        interval = f"{interval_minutes}m"
        bars = yf.download(
            ticker,
            period="5d",
            interval=interval,
            prepost=include_premarket,
            auto_adjust=False,
            progress=False,
            threads=False,
        )
        if bars is None or bars.empty:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        if isinstance(bars.columns, pd.MultiIndex):
            bars.columns = bars.columns.get_level_values(0)
        bars = bars.tz_convert(ET) if bars.index.tzinfo else bars.tz_localize(ET)
        bars = bars.rename(
            columns={
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            }
        )[["open", "high", "low", "close", "volume"]]
        if session_date is not None:
            bars = bars[bars.index.date == session_date]
        return bars

    def daily_bars(self, ticker: str, lookback_days: int = 60) -> pd.DataFrame:
        import yfinance as yf

        period = f"{max(lookback_days, 30)}d"
        bars = yf.download(
            ticker,
            period=period,
            interval="1d",
            auto_adjust=False,
            progress=False,
            threads=False,
        )
        if bars is None or bars.empty:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
        if isinstance(bars.columns, pd.MultiIndex):
            bars.columns = bars.columns.get_level_values(0)
        return bars
