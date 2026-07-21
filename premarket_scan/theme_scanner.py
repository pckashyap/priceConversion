"""Stage 1 — Premarket Theme Scanner (04:00–09:30 ET).

Input : list[TickerSnapshot] from the DataProvider + config
Output: list[TickerMove] tagged with sector + themes
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from .data.provider import TickerSnapshot


@dataclass
class TickerMove:
    snapshot: TickerSnapshot
    sector: Optional[str]
    themes: list[str] = field(default_factory=list)

    @property
    def ticker(self) -> str:
        return self.snapshot.ticker

    @property
    def pct(self) -> float:
        return self.snapshot.pct_change_pm

    @property
    def rvol(self) -> float:
        return self.snapshot.rvol

    @property
    def dollar_volume(self) -> float:
        return self.snapshot.pm_dollar_volume


def _tag_ticker(
    ticker: str,
    sector_map: Mapping[str, list[str]],
    theme_map: Mapping[str, list[str]],
) -> tuple[Optional[str], list[str]]:
    sector = next((s for s, members in sector_map.items() if ticker in members), None)
    themes = [t for t, members in theme_map.items() if ticker in members]
    return sector, themes


def scan(
    snapshots: Iterable[TickerSnapshot],
    sector_members: Mapping[str, list[str]],
    theme_members: Mapping[str, list[str]],
    *,
    min_abs_pct_change: float = 2.0,
    min_pm_dollar_volume: float = 1_000_000,
    min_price: float = 2.0,
    min_float: Optional[int] = 5_000_000,
) -> list[TickerMove]:
    """Filter Stage-1 snapshots and tag survivors with sector + themes.

    Sorted by dollar-volume-weighted absolute % change, descending.
    """
    survivors: list[TickerMove] = []
    for snap in snapshots:
        if snap.pm_last < min_price:
            continue
        if abs(snap.pct_change_pm) < min_abs_pct_change:
            continue
        if snap.pm_dollar_volume < min_pm_dollar_volume:
            continue
        if (
            min_float is not None
            and snap.float_shares is not None
            and snap.float_shares < min_float
        ):
            continue
        sector, themes = _tag_ticker(snap.ticker, sector_members, theme_members)
        survivors.append(TickerMove(snapshot=snap, sector=sector, themes=themes))

    survivors.sort(
        key=lambda m: abs(m.pct) * max(m.dollar_volume, 1.0),
        reverse=True,
    )
    return survivors
