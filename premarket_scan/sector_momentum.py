"""Stage 2 — Sector Momentum Score.

Aggregates Stage-1 movers by sector, adds the sector ETF's own PM move,
z-scores the components across sectors, and returns a ranked list.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Mapping, Optional

import pandas as pd

from .indicators import zscore
from .theme_scanner import TickerMove


@dataclass
class SectorScore:
    sector: str
    score: float                 # composite z-score
    median_pct_change: float
    sector_etf_pct: float
    median_rvol: float
    count_up_3pct: int
    dollar_volume: float
    n_movers: int
    top_movers: list[str]        # tickers, best-first


def _bucket_by_sector(movers: list[TickerMove]) -> dict[str, list[TickerMove]]:
    buckets: dict[str, list[TickerMove]] = {}
    for m in movers:
        if not m.sector:
            continue
        buckets.setdefault(m.sector, []).append(m)
    return buckets


def score(
    movers: list[TickerMove],
    sector_etf_pct_map: Mapping[str, float],
    *,
    weights: Optional[Mapping[str, float]] = None,
    top_n_per_sector: int = 10,
    min_qualifying_movers: int = 3,
    keep_top_n_sectors: int = 3,
) -> list[SectorScore]:
    """Return sectors ranked by composite z-score (highest first)."""
    weights = weights or {
        "median_pct_change": 0.35,
        "sector_etf_pct":    0.20,
        "median_rvol":       0.20,
        "count_up_3pct":     0.15,
        "dollar_volume":     0.10,
    }

    buckets = _bucket_by_sector(movers)
    rows: list[dict] = []
    for sector, sm in buckets.items():
        if len(sm) < min_qualifying_movers:
            continue
        sm_sorted = sorted(sm, key=lambda m: m.pct, reverse=True)[:top_n_per_sector]
        pcts = [m.pct for m in sm_sorted]
        rvols = [m.rvol for m in sm_sorted]
        rows.append(
            {
                "sector":             sector,
                "median_pct_change":  median(pcts) if pcts else 0.0,
                "sector_etf_pct":     float(sector_etf_pct_map.get(sector, 0.0)),
                "median_rvol":        median(rvols) if rvols else 0.0,
                "count_up_3pct":      sum(1 for p in pcts if p >= 3.0),
                "dollar_volume":      sum(m.dollar_volume for m in sm_sorted),
                "n_movers":           len(sm),
                "top_movers":         [m.ticker for m in sm_sorted],
            }
        )

    if not rows:
        return []

    df = pd.DataFrame(rows).set_index("sector")
    for col in weights:
        df[f"z_{col}"] = zscore(df[col])
    df["score"] = sum(df[f"z_{c}"] * w for c, w in weights.items())
    df = df.sort_values("score", ascending=False).head(keep_top_n_sectors)

    return [
        SectorScore(
            sector=idx,
            score=float(row["score"]),
            median_pct_change=float(row["median_pct_change"]),
            sector_etf_pct=float(row["sector_etf_pct"]),
            median_rvol=float(row["median_rvol"]),
            count_up_3pct=int(row["count_up_3pct"]),
            dollar_volume=float(row["dollar_volume"]),
            n_movers=int(row["n_movers"]),
            top_movers=list(row["top_movers"]),
        )
        for idx, row in df.iterrows()
    ]
