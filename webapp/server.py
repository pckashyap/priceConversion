"""FastAPI backend for the premarket-scanner web dashboard.

Launch:
    uvicorn webapp.server:app --reload

Endpoints:
    GET  /                    - dashboard HTML
    GET  /api/scan            - run the pipeline, return JSON
        query params:
          provider=mock|yfinance     (default: mock)
          premarket_only=true|false  (default: false)
    GET  /api/health          - liveness probe
"""
from __future__ import annotations

import sys
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from premarket_scan.pipeline import Pipeline, PipelineResult  # noqa: E402

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Premarket Sector-Momentum Scanner")


# --- serialization ---------------------------------------------------------

def _json_safe(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if is_dataclass(v):
        return {k: _json_safe(val) for k, val in asdict(v).items()}
    if isinstance(v, dict):
        return {str(k): _json_safe(val) for k, val in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_json_safe(x) for x in v]
    try:
        return v.isoformat()          # datetimes
    except AttributeError:
        return str(v)


def _serialize(result: PipelineResult, elapsed_ms: float) -> dict:
    return {
        "elapsed_ms": round(elapsed_ms, 1),
        "counts": {
            "movers":              len(result.movers),
            "ranked_sectors":      len(result.sector_scores),
            "passing_breadth":     sum(1 for b in result.breadth_metrics.values() if b.passed),
            "surviving_sectors":   len(result.surviving_sectors),
            "leaders":             sum(len(v) for v in result.leaders_by_sector.values()),
            "confirmed_setups":    len(result.confirmed_setups),
        },
        "movers": [
            {
                "ticker":         m.ticker,
                "pct":            m.pct,
                "rvol":           m.rvol,
                "dollar_volume":  m.dollar_volume,
                "sector":         m.sector,
                "themes":         m.themes,
                "catalyst":       m.snapshot.catalyst,
                "pm_last":        m.snapshot.pm_last,
                "pm_high":        m.snapshot.pm_high,
                "prior_close":    m.snapshot.prior_close,
                "prior_high":     m.snapshot.prior_high,
            }
            for m in result.movers
        ],
        "sector_scores":    _json_safe(result.sector_scores),
        "breadth_metrics":  _json_safe(result.breadth_metrics),
        "leaders_by_sector": _json_safe(result.leaders_by_sector),
        "confirmed_setups": [
            {
                "ticker":       s.leader.ticker,
                "sector":       s.leader.sector,
                "trigger_time": s.trigger_time.isoformat(),
                "trigger_price": s.trigger_price,
                "vwap":         s.vwap,
                "or_low":       s.or_low,
                "or_high":      s.or_high,
                "pm_high":      s.pm_high,
                "cumulative_rvol": s.cumulative_rvol,
                "ema9":         s.ema9,
                "ema20":        s.ema20,
                "rs_score":     (
                    result.rs_by_ticker[s.leader.ticker].rs_score
                    if s.leader.ticker in result.rs_by_ticker else None
                ),
            }
            for s in result.confirmed_setups
        ],
    }


# --- routes ----------------------------------------------------------------

@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/scan")
def api_scan(
    provider: str = Query("mock", pattern="^(mock|yfinance)$"),
    premarket_only: bool = Query(False),
):
    t0 = time.perf_counter()
    try:
        if provider == "mock":
            from examples.mock_run import MockProvider
            p = MockProvider()
        else:
            from premarket_scan.data.yfinance_provider import YFinanceProvider
            p = YFinanceProvider()
        result = Pipeline(provider=p).run(premarket_only=premarket_only)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {e}") from e
    elapsed_ms = (time.perf_counter() - t0) * 1000
    return JSONResponse(_serialize(result, elapsed_ms))


@app.get("/")
def root() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
