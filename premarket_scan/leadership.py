"""Stage 4 — Leadership Scan.

Rank members inside each surviving sector and return the top N leaders
per sector. Applies an "extension" filter to skip already-exhausted moves.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Optional

from .theme_scanner import TickerMove


@dataclass
class Leader:
    ticker: str
    sector: str
    score: float
    pct_change_pm: float
    rvol: float
    new_pm_high: bool
    has_catalyst: bool
    float_rotation: float
    extended_pct: Optional[float]      # % above 20d MA, None if unknown


def _leader_score(m: TickerMove, weights: Mapping[str, float]) -> float:
    s = m.snapshot
    new_pm_high = 1.0 if s.pm_last >= s.pm_high else 0.0    # last tick is near PM high
    breakout = 1.0 if s.pm_last > s.prior_high else new_pm_high
    catalyst = 1.0 if s.catalyst else 0.0
    rotation = s.float_rotation
    return (
        weights["pct_change_pm"]  * s.pct_change_pm
        + weights["rvol"]         * s.rvol
        + weights["new_pm_high"]  * 10.0 * breakout
        + weights["has_catalyst"] * 10.0 * catalyst
        + weights["float_rotation"] * 100.0 * rotation
    )


def _extended_pct(m: TickerMove) -> Optional[float]:
    ma = m.snapshot.ma20_daily
    if not ma or ma <= 0:
        return None
    return (m.snapshot.pm_last - ma) / ma * 100.0


def rank(
    movers_by_sector: Mapping[str, Iterable[TickerMove]],
    *,
    weights: Optional[Mapping[str, float]] = None,
    top_n_leaders: int = 3,
    max_extension_pct: Optional[float] = 15.0,
) -> dict[str, list[Leader]]:
    weights = weights or {
        "pct_change_pm":  0.30,
        "rvol":           0.25,
        "new_pm_high":    0.20,
        "has_catalyst":   0.15,
        "float_rotation": 0.10,
    }

    out: dict[str, list[Leader]] = {}
    for sector, movers in movers_by_sector.items():
        ranked: list[Leader] = []
        for m in movers:
            ext = _extended_pct(m)
            if (
                max_extension_pct is not None
                and ext is not None
                and ext > max_extension_pct
            ):
                continue
            s = m.snapshot
            ranked.append(
                Leader(
                    ticker=s.ticker,
                    sector=sector,
                    score=_leader_score(m, weights),
                    pct_change_pm=s.pct_change_pm,
                    rvol=s.rvol,
                    new_pm_high=s.pm_last >= s.pm_high,
                    has_catalyst=bool(s.catalyst),
                    float_rotation=s.float_rotation,
                    extended_pct=ext,
                )
            )
        ranked.sort(key=lambda l: l.score, reverse=True)
        out[sector] = ranked[:top_n_leaders]
    return out
