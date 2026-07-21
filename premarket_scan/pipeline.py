"""End-to-end orchestrator.

The `Pipeline.run()` method walks all six stages and returns a `PipelineResult`
with every intermediate output so callers can inspect *why* a name did or did
not survive.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd
import yaml

from . import (
    breadth,
    confirmation,
    leadership,
    relative_strength,
    sector_momentum,
    theme_scanner,
)
from .breadth import BreadthMetrics
from .confirmation import ConfirmedSetup
from .data.provider import DataProvider, TickerSnapshot
from .leadership import Leader
from .sector_momentum import SectorScore
from .theme_scanner import TickerMove

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


@dataclass
class PipelineResult:
    movers: list[TickerMove] = field(default_factory=list)
    sector_scores: list[SectorScore] = field(default_factory=list)
    breadth_metrics: dict[str, BreadthMetrics] = field(default_factory=dict)
    surviving_sectors: list[SectorScore] = field(default_factory=list)
    leaders_by_sector: dict[str, list[Leader]] = field(default_factory=dict)
    confirmed_setups: list[ConfirmedSetup] = field(default_factory=list)
    rs_by_ticker: dict[str, "relative_strength.RSResult"] = field(default_factory=dict)


def _load_yaml(path: Path) -> dict:
    with path.open() as fh:
        return yaml.safe_load(fh) or {}


def _stringify_tickers(cfg: dict) -> dict:
    """YAML 1.1 parses 'ON', 'NO', 'Y' etc. as booleans; coerce members back
    to strings and drop entries that lost their identity (empty, None).
    """
    def _clean(members):
        out = []
        for m in members or []:
            if m is None or m is False:
                continue
            if m is True:
                out.append("ON")     # only real ticker that hits this
                continue
            out.append(str(m).upper())
        return out

    for section in ("sectors", "themes"):
        for name, entry in (cfg.get(section) or {}).items():
            entry["members"] = _clean(entry.get("members"))
            etf = entry.get("etf")
            entry["etf"] = str(etf).upper() if isinstance(etf, str) and etf else None
    return cfg


class Pipeline:
    def __init__(
        self,
        provider: DataProvider,
        *,
        sectors_config: Optional[Path] = None,
        settings_config: Optional[Path] = None,
    ):
        self.provider = provider
        self.sectors_cfg = _stringify_tickers(
            _load_yaml(sectors_config or DEFAULT_CONFIG_DIR / "sectors.yaml")
        )
        self.settings    = _load_yaml(settings_config or DEFAULT_CONFIG_DIR / "settings.yaml")

    # --- helpers -----------------------------------------------------------

    def _sector_members(self) -> dict[str, list[str]]:
        return {name: cfg["members"] for name, cfg in self.sectors_cfg["sectors"].items()}

    def _theme_members(self) -> dict[str, list[str]]:
        return {name: cfg["members"] for name, cfg in self.sectors_cfg.get("themes", {}).items()}

    def _sector_etf(self, sector: str) -> Optional[str]:
        return self.sectors_cfg["sectors"].get(sector, {}).get("etf")

    def _all_scan_tickers(self) -> list[str]:
        tickers: set[str] = set()
        for cfg in self.sectors_cfg["sectors"].values():
            tickers.update(cfg["members"])
            if cfg.get("etf"):
                tickers.add(cfg["etf"])
        for cfg in self.sectors_cfg.get("themes", {}).values():
            tickers.update(cfg["members"])
            if cfg.get("etf"):
                tickers.add(cfg["etf"])
        return sorted(tickers)

    # --- stages ------------------------------------------------------------

    def _stage2_etf_pct_map(
        self,
        snapshots: dict[str, TickerSnapshot],
    ) -> dict[str, float]:
        pct_map: dict[str, float] = {}
        for sector, cfg in self.sectors_cfg["sectors"].items():
            etf = cfg.get("etf")
            snap = snapshots.get(etf) if etf else None
            pct_map[sector] = snap.pct_change_pm if snap else 0.0
        return pct_map

    def _snapshots_by_sector(
        self,
        snapshots: dict[str, TickerSnapshot],
    ) -> dict[str, list[TickerSnapshot]]:
        out: dict[str, list[TickerSnapshot]] = {}
        for sector, cfg in self.sectors_cfg["sectors"].items():
            out[sector] = [snapshots[t] for t in cfg["members"] if t in snapshots]
        return out

    def _movers_by_sector(
        self,
        movers: list[TickerMove],
    ) -> dict[str, list[TickerMove]]:
        out: dict[str, list[TickerMove]] = {}
        for m in movers:
            if m.sector:
                out.setdefault(m.sector, []).append(m)
        return out

    # --- entry point -------------------------------------------------------

    def run(
        self,
        *,
        as_of: Optional[datetime] = None,
        premarket_only: bool = False,
    ) -> PipelineResult:
        result = PipelineResult()

        universe = self._all_scan_tickers()
        snaps = self.provider.premarket_snapshot(universe, as_of=as_of)
        snaps_by_ticker = {s.ticker: s for s in snaps}

        s1 = self.settings["stage1_theme_scanner"]
        result.movers = theme_scanner.scan(
            snaps,
            self._sector_members(),
            self._theme_members(),
            min_abs_pct_change=s1["min_abs_pct_change"],
            min_pm_dollar_volume=s1["min_pm_dollar_volume"],
            min_price=s1["min_price"],
            min_float=s1["min_float"],
        )

        s2 = self.settings["stage2_sector_momentum"]
        result.sector_scores = sector_momentum.score(
            result.movers,
            self._stage2_etf_pct_map(snaps_by_ticker),
            weights=s2["weights"],
            top_n_per_sector=s2["top_n_per_sector"],
            min_qualifying_movers=s2["min_qualifying_movers"],
            keep_top_n_sectors=s2["keep_top_n_sectors"],
        )

        s3 = self.settings["stage3_breadth"]
        result.surviving_sectors, result.breadth_metrics = breadth.filter_by_breadth(
            result.sector_scores,
            self._snapshots_by_sector(snaps_by_ticker),
            min_pct_up=s3["min_pct_up"],
            min_advance_decline_ratio=s3["min_advance_decline_ratio"],
            min_pct_above_prior_high=s3["min_pct_above_prior_high"],
            min_pct_rvol_above_2=s3["min_pct_rvol_above_2"],
            min_diffusion=s3["min_diffusion"],
            min_checks_passed=s3["min_checks_passed"],
        )

        s4 = self.settings["stage4_leadership"]
        movers_by_sector = self._movers_by_sector(result.movers)
        surviving = {ss.sector: movers_by_sector.get(ss.sector, []) for ss in result.surviving_sectors}
        result.leaders_by_sector = leadership.rank(
            surviving,
            weights=s4["weights"],
            top_n_leaders=s4["top_n_leaders"],
            max_extension_pct=s4.get("max_extension_pct"),
        )

        if premarket_only:
            return result

        s5 = self.settings["stage5_confirmation"]
        s6 = self.settings["stage6_relative_strength"]

        for sector, leaders in result.leaders_by_sector.items():
            etf = self._sector_etf(sector)
            for leader in leaders:
                bars = self.provider.intraday_bars(
                    leader.ticker,
                    interval_minutes=s5["ema_timeframe_minutes"],
                    include_premarket=True,
                )
                if bars.empty:
                    continue
                baseline = _minute_baseline(bars)
                setup = confirmation.confirm(
                    leader,
                    bars,
                    baseline,
                    opening_range_minutes=s5["opening_range_minutes"],
                    min_cumulative_rvol=s5["min_cumulative_rvol"],
                    require_price_above_vwap=s5["require_price_above_vwap"],
                    require_vwap_sloping_up=s5["require_vwap_sloping_up"],
                    require_break_of_or_high=s5["require_break_of_or_high"],
                    require_reclaim_of_pm_high=s5["require_reclaim_of_pm_high"],
                    require_ema9_gt_ema20=s5["require_ema9_gt_ema20"],
                    ema_fast=s5["ema_fast"],
                    ema_slow=s5["ema_slow"],
                )
                if setup is None:
                    continue

                rs = None
                if etf:
                    etf_bars = self.provider.intraday_bars(
                        etf, interval_minutes=s5["ema_timeframe_minutes"], include_premarket=True,
                    )
                    rs = relative_strength.compute(leader.ticker, sector, etf, bars, etf_bars)
                    if rs is not None:
                        result.rs_by_ticker[leader.ticker] = rs

                if rs is not None and rs.rs_score < s6["min_rs_score_for_entry"]:
                    continue
                result.confirmed_setups.append(setup)

        result.confirmed_setups.sort(
            key=lambda s: result.rs_by_ticker.get(s.leader.ticker).rs_score
            if s.leader.ticker in result.rs_by_ticker else 0.0,
            reverse=True,
        )
        return result


def _minute_baseline(bars: pd.DataFrame) -> pd.Series:
    """Baseline avg volume per intraday minute, from history days only.
    Falls back to all bars if there is only one session.
    """
    if bars.empty:
        return pd.Series(dtype=float)
    latest = bars.index.date.max()
    history = bars[bars.index.date < latest]
    src = history if not history.empty else bars
    return src["volume"].groupby(src.index.strftime("%H:%M")).mean()
