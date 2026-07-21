"""Data-provider abstraction.

The pipeline never talks to a broker or a vendor directly — it goes through
`DataProvider`. Implement the ABC to plug in Polygon / IBKR / Alpaca / etc.
The reference `YFinanceProvider` in `yfinance_provider.py` is enough to run
end-to-end using free data.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Iterable, Optional

import pandas as pd


@dataclass(frozen=True)
class Bar:
    ts: datetime          # bar close time, tz-aware, US/Eastern
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class Quote:
    ts: datetime
    bid: float
    ask: float
    last: float


@dataclass
class TickerSnapshot:
    """Everything Stage 1 needs to score a premarket mover."""
    ticker: str
    prior_close: float
    prior_high: float
    prior_low: float
    pm_high: float
    pm_low: float
    pm_last: float
    pm_volume: int
    pm_vwap: float
    avg_daily_volume_20: float
    float_shares: Optional[int] = None
    sector: Optional[str] = None
    themes: list[str] = field(default_factory=list)
    catalyst: Optional[str] = None      # short human-readable label
    ma20_daily: Optional[float] = None  # for extension check

    @property
    def pct_change_pm(self) -> float:
        if self.prior_close <= 0:
            return 0.0
        return (self.pm_last - self.prior_close) / self.prior_close * 100.0

    @property
    def pm_dollar_volume(self) -> float:
        return self.pm_volume * self.pm_vwap

    @property
    def rvol(self) -> float:
        """Very rough proxy — PM volume vs 1/5 of ADV20. Providers with a real
        premarket-baseline (Polygon, Databento) should override this via
        `override_rvol`.
        """
        if self.avg_daily_volume_20 <= 0:
            return 0.0
        pm_expected = self.avg_daily_volume_20 * 0.20
        return self.pm_volume / pm_expected if pm_expected else 0.0

    @property
    def float_rotation(self) -> float:
        if not self.float_shares or self.float_shares <= 0:
            return 0.0
        return self.pm_volume / self.float_shares


class DataProvider(ABC):
    """Every method must be safe to call on any US-listed common stock / ETF."""

    @abstractmethod
    def premarket_snapshot(
        self,
        tickers: Iterable[str],
        as_of: Optional[datetime] = None,
    ) -> list[TickerSnapshot]:
        """Return one TickerSnapshot per ticker with premarket + prior-day info."""

    @abstractmethod
    def intraday_bars(
        self,
        ticker: str,
        interval_minutes: int = 1,
        include_premarket: bool = True,
        session_date: Optional[date] = None,
    ) -> pd.DataFrame:
        """Return OHLCV DataFrame indexed by tz-aware Eastern timestamps.
        Columns: open, high, low, close, volume.
        """

    @abstractmethod
    def daily_bars(
        self,
        ticker: str,
        lookback_days: int = 60,
    ) -> pd.DataFrame:
        """Return daily OHLCV history for ADV / MA / prior-day levels."""
