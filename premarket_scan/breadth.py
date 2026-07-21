"""Stage 3 — Internal Sector Breadth.

We only trust a sector move if it's broad. A megacap dragging its ETF green
while the rest of the group bleeds should fail this stage.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .data.provider import TickerSnapshot


@dataclass
class BreadthMetrics:
    sector: str
    pct_up: float
    advance_decline_ratio: float
    pct_above_prior_high: float
    pct_rvol_above_2: float
    diffusion: float
    checks_passed: int
    passed: bool


def compute(
    sector: str,
    member_snapshots: Iterable[TickerSnapshot],
    *,
    min_pct_up: float = 60.0,
    min_advance_decline_ratio: float = 2.0,
    min_pct_above_prior_high: float = 30.0,
    min_pct_rvol_above_2: float = 40.0,
    min_diffusion: float = 0.4,
    min_checks_passed: int = 3,
) -> BreadthMetrics:
    members = [m for m in member_snapshots if m is not None]
    n = len(members)
    if n == 0:
        return BreadthMetrics(sector, 0, 0, 0, 0, 0, 0, False)

    up   = sum(1 for m in members if m.pct_change_pm > 0)
    down = sum(1 for m in members if m.pct_change_pm < 0)

    pct_up = up / n * 100
    ad = up / max(down, 1)
    pct_above_hi = (
        sum(1 for m in members if m.pm_last > m.prior_high) / n * 100
    )
    pct_rvol_hi = sum(1 for m in members if m.rvol >= 2.0) / n * 100
    diffusion = sum(
        1 if m.pct_change_pm > 0 else (-1 if m.pct_change_pm < 0 else 0)
        for m in members
    ) / n

    checks = [
        pct_up               >= min_pct_up,
        ad                   >= min_advance_decline_ratio,
        pct_above_hi         >= min_pct_above_prior_high,
        pct_rvol_hi          >= min_pct_rvol_above_2,
        diffusion            >= min_diffusion,
    ]
    checks_passed = sum(checks)

    return BreadthMetrics(
        sector=sector,
        pct_up=pct_up,
        advance_decline_ratio=ad,
        pct_above_prior_high=pct_above_hi,
        pct_rvol_above_2=pct_rvol_hi,
        diffusion=diffusion,
        checks_passed=checks_passed,
        passed=checks_passed >= min_checks_passed,
    )


def filter_by_breadth(
    ranked_sectors: list,
    snapshots_by_sector: Mapping[str, list[TickerSnapshot]],
    **kwargs,
) -> tuple[list, dict[str, BreadthMetrics]]:
    """Return (sectors_that_passed, per_sector_metrics)."""
    metrics: dict[str, BreadthMetrics] = {}
    kept = []
    for ss in ranked_sectors:
        bm = compute(ss.sector, snapshots_by_sector.get(ss.sector, []), **kwargs)
        metrics[ss.sector] = bm
        if bm.passed:
            kept.append(ss)
    return kept, metrics
