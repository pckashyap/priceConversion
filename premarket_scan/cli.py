"""CLI entrypoint: `python -m premarket_scan.cli scan`."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from .pipeline import DEFAULT_CONFIG_DIR, Pipeline


def _fmt_pct(x: float) -> str:
    return f"{x:+.2f}%"


def _print_result(result, premarket_only: bool) -> None:
    print("\n=== Stage 1: Premarket Movers ===")
    for m in result.movers[:20]:
        print(
            f"  {m.ticker:6}  {_fmt_pct(m.pct):>7}  "
            f"RVOL={m.rvol:>4.1f}  ${m.dollar_volume/1e6:>6.1f}M  "
            f"sector={m.sector or '-':<20}  themes={','.join(m.themes) or '-'}"
        )

    print("\n=== Stage 2: Sector Momentum ===")
    for ss in result.sector_scores:
        print(
            f"  {ss.sector:22}  score={ss.score:+.2f}  "
            f"medPct={_fmt_pct(ss.median_pct_change):>7}  "
            f"ETF={_fmt_pct(ss.sector_etf_pct):>7}  "
            f"medRVOL={ss.median_rvol:>4.1f}  n={ss.n_movers}"
        )

    print("\n=== Stage 3: Breadth ===")
    for sector, bm in result.breadth_metrics.items():
        mark = "PASS" if bm.passed else "fail"
        print(
            f"  [{mark}] {sector:22}  up={bm.pct_up:>4.0f}%  "
            f"a/d={bm.advance_decline_ratio:>4.1f}  "
            f"aboveHi={bm.pct_above_prior_high:>4.0f}%  "
            f"rvol2+={bm.pct_rvol_above_2:>4.0f}%  diff={bm.diffusion:+.2f}"
        )

    print("\n=== Stage 4: Leaders per surviving sector ===")
    for sector, leaders in result.leaders_by_sector.items():
        print(f"  [{sector}]")
        for l in leaders:
            catalyst = "cat" if l.has_catalyst else "   "
            newhi = "NH" if l.new_pm_high else "  "
            ext = f"{l.extended_pct:+.1f}%" if l.extended_pct is not None else "  n/a"
            print(
                f"    {l.ticker:6}  score={l.score:>6.2f}  "
                f"{_fmt_pct(l.pct_change_pm):>7}  RVOL={l.rvol:>4.1f}  "
                f"{newhi} {catalyst}  ext(20d)={ext}"
            )

    if premarket_only:
        return

    print("\n=== Stage 5+6: Confirmed setups (post-open) ===")
    if not result.confirmed_setups:
        print("  (none)")
    for s in result.confirmed_setups:
        rs = result.rs_by_ticker.get(s.leader.ticker)
        rs_str = f"RS={rs.rs_score:+.2f}" if rs else "RS=n/a"
        print(
            f"  {s.leader.ticker:6}  {s.trigger_time.strftime('%H:%M')}  "
            f"trig=${s.trigger_price:.2f}  vwap=${s.vwap:.2f}  "
            f"OR=[{s.or_low:.2f},{s.or_high:.2f}]  PMH=${s.pm_high:.2f}  "
            f"cRVOL={s.cumulative_rvol:.1f}  {rs_str}"
        )


def _cmd_scan(args: argparse.Namespace) -> int:
    from .data.yfinance_provider import YFinanceProvider  # lazy: only for CLI
    provider = YFinanceProvider()
    pipe = Pipeline(provider=provider)
    result = pipe.run(premarket_only=args.premarket_only)
    if args.json:
        _print_json(result)
    else:
        _print_result(result, args.premarket_only)
    return 0


def _print_json(result) -> None:
    payload = {
        "movers": [
            {
                "ticker": m.ticker,
                "pct":    m.pct,
                "rvol":   m.rvol,
                "dollar_volume": m.dollar_volume,
                "sector": m.sector,
                "themes": m.themes,
            }
            for m in result.movers
        ],
        "sectors": [ss.__dict__ for ss in result.sector_scores],
        "breadth": {k: v.__dict__ for k, v in result.breadth_metrics.items()},
        "leaders": {
            k: [l.__dict__ for l in v] for k, v in result.leaders_by_sector.items()
        },
        "setups": [
            {
                "ticker": s.leader.ticker,
                "trigger_time":  s.trigger_time.isoformat(),
                "trigger_price": s.trigger_price,
                "vwap":          s.vwap,
                "pm_high":       s.pm_high,
                "or_high":       s.or_high,
                "cumulative_rvol": s.cumulative_rvol,
                "rs_score":      result.rs_by_ticker.get(s.leader.ticker).rs_score
                                 if s.leader.ticker in result.rs_by_ticker else None,
            }
            for s in result.confirmed_setups
        ],
    }
    print(json.dumps(payload, indent=2, default=str))


def _cmd_config(args: argparse.Namespace) -> int:
    settings = yaml.safe_load((DEFAULT_CONFIG_DIR / "settings.yaml").read_text())
    sectors = yaml.safe_load((DEFAULT_CONFIG_DIR / "sectors.yaml").read_text())
    print(yaml.safe_dump({"settings": settings, "sectors": sectors}, sort_keys=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="premarket_scan")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="run the full pipeline")
    p_scan.add_argument("--premarket-only", action="store_true",
                        help="stop after Stage 4 (before the open)")
    p_scan.add_argument("--json", action="store_true", help="emit JSON")
    p_scan.set_defaults(func=_cmd_scan)

    p_cfg = sub.add_parser("config", help="print merged config")
    p_cfg.set_defaults(func=_cmd_config)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
