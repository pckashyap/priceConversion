"""Runnable example using a hand-built MockProvider — no network required.

    python examples/mock_run.py
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from premarket_scan.data.provider import DataProvider, TickerSnapshot
from premarket_scan.pipeline import Pipeline

ET = "America/New_York"


class MockProvider(DataProvider):
    """Deterministic fake data. Enough to exercise every pipeline stage."""

    def __init__(self, seed: int = 7):
        self.rng = np.random.default_rng(seed)
        self._session_date = date(2026, 7, 21)

    def premarket_snapshot(self, tickers, as_of=None):
        # Make Technology / Semis / AI look strong; everything else near flat.
        hot = {
            # Technology sector members
            "AAPL", "MSFT", "NVDA", "GOOGL", "META", "AVGO", "ORCL", "CRM", "ADBE", "AMD",
            "CSCO", "ACN", "IBM", "NOW", "INTU", "QCOM", "TXN", "INTC", "MU", "PANW",
            # Semis / AI theme extras + ETFs
            "SMCI", "MRVL", "ARM", "TSM", "SMH", "PLTR", "ANET", "AI",
            "SNOW", "MDB", "IONQ", "RGTI", "XLK", "BOTZ",
        }
        snaps = []
        for tk in tickers:
            pct = self.rng.normal(3.5, 1.5) if tk in hot else self.rng.normal(0.0, 0.6)
            prior_close = float(self.rng.uniform(30, 400))
            pm_last = prior_close * (1 + pct / 100)
            pm_high = pm_last * (1 + abs(self.rng.normal(0, 0.002)))
            pm_low  = prior_close * (1 - abs(self.rng.normal(0, 0.003)))
            pm_vol  = int(self.rng.uniform(2e5, 5e6) * (3 if tk in hot else 1))
            adv     = int(self.rng.uniform(5e6, 5e7))
            snaps.append(
                TickerSnapshot(
                    ticker=tk,
                    prior_close=prior_close,
                    prior_high=prior_close * 1.005,
                    prior_low=prior_close * 0.99,
                    pm_high=pm_high,
                    pm_low=pm_low,
                    pm_last=pm_last,
                    pm_volume=pm_vol,
                    pm_vwap=pm_last * 0.999,
                    avg_daily_volume_20=adv,
                    float_shares=int(self.rng.uniform(5e7, 5e9)),
                    ma20_daily=prior_close * 0.98,
                    catalyst=("earnings beat" if tk in ("NVDA", "SMCI") else None),
                )
            )
        return snaps

    def intraday_bars(self, ticker, interval_minutes=1, include_premarket=True, session_date=None):
        # 5 days of intraday history so cumulative-RVOL has a real baseline.
        strong = ticker in {"NVDA", "MSFT", "INTC", "AMD", "AVGO", "SMCI", "XLK", "SMH"}
        frames = []
        for i in range(5, 0, -1):
            day = self._session_date - timedelta(days=i)
            frames.append(self._one_day(day, ticker, is_today=False, is_strong=False))
        frames.append(self._one_day(self._session_date, ticker, is_today=True, is_strong=strong))
        return pd.concat(frames)

    def _one_day(self, day: date, ticker: str, *, is_today: bool, is_strong: bool) -> pd.DataFrame:
        idx = pd.date_range(
            start=datetime.combine(day, time(4, 0)),
            end=datetime.combine(day, time(11, 0)),
            freq="1min",
            tz=ET,
        )
        # Realistic session shape: PM pops early then flattens; RTH gaps and trends.
        pm_early_mask = idx.time < time(6, 30)
        pm_late_mask  = (idx.time >= time(6, 30)) & (idx.time < time(9, 30))
        rth_mask      = idx.time >= time(9, 30)

        drift = np.zeros(len(idx))
        sigma = np.full(len(idx), 0.0009)
        if is_today and is_strong:
            drift[pm_early_mask] = 0.0025
            drift[pm_late_mask]  = -0.0002       # slight fade => PM high set early
            drift[rth_mask]      = 0.0020        # RTH trends up hard
        elif is_today:
            drift[:] = 0.0002
        else:
            drift[:] = 0.0001

        rets = self.rng.normal(drift, sigma)
        price = 100 * (1 + rets).cumprod()

        # Extra RTH kick so opening gap breaks the PM high
        if is_today and is_strong:
            first_rth = np.argmax(rth_mask)
            price[first_rth:] *= 1.005

        base_vol = self.rng.integers(20_000, 60_000, size=len(idx))
        # Today's regular-hours volume ~3x history => cumulative RVOL crosses threshold.
        vol = base_vol.copy()
        if is_today:
            rth_mask = (idx.time >= time(9, 30))
            vol[rth_mask] = (base_vol[rth_mask].astype(float) * 3.0).astype(int)

        return pd.DataFrame(
            {
                "open":  price,
                "high":  price * (1 + np.abs(self.rng.normal(0, 0.0008, len(idx)))),
                "low":   price * (1 - np.abs(self.rng.normal(0, 0.0008, len(idx)))),
                "close": price,
                "volume": vol,
            },
            index=idx,
        )

    def daily_bars(self, ticker, lookback_days=60):
        idx = pd.bdate_range(end=self._session_date, periods=lookback_days)
        price = 100 + np.cumsum(self.rng.normal(0.05, 1.0, size=len(idx)))
        return pd.DataFrame(
            {
                "Open": price, "High": price * 1.01, "Low": price * 0.99,
                "Close": price, "Volume": self.rng.integers(1e6, 5e7, size=len(idx)),
            },
            index=idx,
        )


def main() -> None:
    from premarket_scan.cli import _print_result
    pipe = Pipeline(provider=MockProvider())
    result = pipe.run()
    _print_result(result, premarket_only=False)


if __name__ == "__main__":
    main()
