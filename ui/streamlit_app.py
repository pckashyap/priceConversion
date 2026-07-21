"""Premarket Sector-Momentum Scanner — Streamlit dashboard.

Launch:
    streamlit run ui/streamlit_app.py

Uses the pipeline in `premarket_scan/` — pick Mock (deterministic, no network)
or yfinance (real premarket data) from the sidebar.
"""
from __future__ import annotations

import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

# Repo root on path so `premarket_scan` and `examples` import when Streamlit
# runs the script from any cwd.
_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from premarket_scan.pipeline import Pipeline, PipelineResult  # noqa: E402


st.set_page_config(
    page_title="Premarket Sector-Momentum Scanner",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- session state ---------------------------------------------------------

if "result" not in st.session_state:
    st.session_state.result = None
if "last_run" not in st.session_state:
    st.session_state.last_run = None
if "last_error" not in st.session_state:
    st.session_state.last_error = None


# --- helpers ---------------------------------------------------------------

def _build_provider(name: str):
    if name == "Mock (deterministic, no network)":
        from examples.mock_run import MockProvider
        return MockProvider()
    from premarket_scan.data.yfinance_provider import YFinanceProvider
    return YFinanceProvider()


def _run(provider_name: str, premarket_only: bool) -> None:
    try:
        provider = _build_provider(provider_name)
        pipe = Pipeline(provider=provider)
        st.session_state.result = pipe.run(premarket_only=premarket_only)
        st.session_state.last_run = datetime.now()
        st.session_state.last_error = None
    except Exception as e:
        st.session_state.last_error = f"{type(e).__name__}: {e}\n\n{traceback.format_exc()}"


def _style_pct(v: float) -> str:
    if v is None or pd.isna(v):
        return ""
    return "color: #16a34a" if v > 0 else ("color: #dc2626" if v < 0 else "")


def _movers_df(result: PipelineResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Ticker":       m.ticker,
                "% PM":         m.pct,
                "RVOL":         m.rvol,
                "$ Volume (M)": m.dollar_volume / 1e6,
                "Sector":       m.sector or "—",
                "Themes":       ", ".join(m.themes) or "—",
                "Catalyst":     m.snapshot.catalyst or "",
            }
            for m in result.movers
        ]
    )


def _sectors_df(result: PipelineResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Sector":       ss.sector,
                "Score":        ss.score,
                "Median % PM":  ss.median_pct_change,
                "Sector ETF %": ss.sector_etf_pct,
                "Median RVOL":  ss.median_rvol,
                "Count Up >3%": ss.count_up_3pct,
                "$ Vol (M)":    ss.dollar_volume / 1e6,
                "N Movers":     ss.n_movers,
                "Top Movers":   ", ".join(ss.top_movers[:5]),
            }
            for ss in result.sector_scores
        ]
    )


def _leaders_df(leaders) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Ticker":         l.ticker,
                "Score":          l.score,
                "% PM":           l.pct_change_pm,
                "RVOL":           l.rvol,
                "New PM High":    "✓" if l.new_pm_high else "",
                "Catalyst":       "✓" if l.has_catalyst else "",
                "Float Rotation": l.float_rotation,
                "Ext % (20d MA)": l.extended_pct,
            }
            for l in leaders
        ]
    )


def _setups_df(result: PipelineResult) -> pd.DataFrame:
    rows = []
    for s in result.confirmed_setups:
        rs = result.rs_by_ticker.get(s.leader.ticker)
        rows.append(
            {
                "Ticker":       s.leader.ticker,
                "Sector":       s.leader.sector,
                "Trigger Time": s.trigger_time.strftime("%H:%M:%S"),
                "Trigger $":    s.trigger_price,
                "VWAP":         s.vwap,
                "OR Low":       s.or_low,
                "OR High":      s.or_high,
                "PM High":      s.pm_high,
                "cRVOL":        s.cumulative_rvol,
                "9 EMA":        s.ema9,
                "20 EMA":       s.ema20,
                "RS Score":     rs.rs_score if rs else None,
            }
        )
    return pd.DataFrame(rows)


# --- sidebar ---------------------------------------------------------------

with st.sidebar:
    st.title("📈 Scanner")
    st.caption("News/Theme → Sector → Leaders → Entry")

    provider_name = st.radio(
        "Data provider",
        ["Mock (deterministic, no network)", "yfinance (real premarket data)"],
        index=0,
        help="Mock is fast and deterministic — good for a demo. yfinance "
             "hits the network for every ticker; can take 1–2 minutes.",
    )

    premarket_only = st.checkbox(
        "Premarket only (stop after Stage 4)",
        value=False,
        help="Skip Stage 5+6 if the market hasn't opened yet.",
    )

    st.divider()

    run_clicked = st.button("Run Scan", type="primary", use_container_width=True)

    if st.session_state.last_run:
        st.caption(f"Last run: **{st.session_state.last_run.strftime('%Y-%m-%d %H:%M:%S')}**")

    with st.expander("Strategy at a glance", expanded=False):
        st.markdown(
            """
            1. **Premarket Theme Scanner** — filter by %, PM $ vol, price, float
            2. **Sector Momentum Score** — weighted z-score across sectors
            3. **Internal Breadth** — % up, A/D, above prior high, RVOL, diffusion
            4. **Leadership Scan** — top members per sector
            5. **Confirmation** — VWAP · OR break · PM-high reclaim · RVOL · 9>20 EMA
            6. **Relative Strength** — vs sector ETF, entry gate + trailing
            """
        )

if run_clicked:
    with st.spinner("Running pipeline…"):
        t0 = time.perf_counter()
        _run(provider_name, premarket_only)
        elapsed = time.perf_counter() - t0
    if st.session_state.last_error:
        st.error(f"Scan failed in {elapsed:.1f}s")
    else:
        st.toast(f"Scan finished in {elapsed:.1f}s", icon="✅")


# --- main ------------------------------------------------------------------

st.title("Premarket Sector-Momentum Dashboard")

if st.session_state.last_error:
    with st.expander("Error trace", expanded=True):
        st.code(st.session_state.last_error, language="text")

result: PipelineResult | None = st.session_state.result

if result is None:
    st.info(
        "No scan yet. Pick a provider in the sidebar and click **Run Scan**. "
        "The Mock provider is a good first click — it's instant and shows "
        "every stage firing."
    )
    st.stop()

# top-line metrics
c1, c2, c3, c4 = st.columns(4)
c1.metric("Movers (Stage 1)", len(result.movers))
c2.metric("Ranked Sectors (Stage 2)", len(result.sector_scores))
c3.metric(
    "Passing Breadth (Stage 3)",
    sum(1 for b in result.breadth_metrics.values() if b.passed),
)
c4.metric("Confirmed Setups (Stage 5+6)", len(result.confirmed_setups))

st.divider()

tab_setups, tab_movers, tab_sectors, tab_breadth, tab_leaders = st.tabs(
    [
        f"🎯 Setups ({len(result.confirmed_setups)})",
        f"1 · Movers ({len(result.movers)})",
        f"2 · Sector Momentum ({len(result.sector_scores)})",
        f"3 · Breadth ({sum(1 for b in result.breadth_metrics.values() if b.passed)}/{len(result.breadth_metrics)})",
        f"4 · Leaders ({sum(len(v) for v in result.leaders_by_sector.values())})",
    ]
)

with tab_setups:
    st.subheader("Confirmed Setups (Stage 5 + 6)")
    st.caption(
        "All confirmation rules green AND RS vs sector ETF ≥ threshold. "
        "Sorted by RS descending."
    )
    df = _setups_df(result)
    if df.empty:
        st.info(
            "No setups meet every rule right now — check the Movers / Sectors "
            "tabs to see how far the universe got in the pipeline."
        )
    else:
        st.dataframe(
            df.style.map(_style_pct, subset=["RS Score"]).format(
                {
                    "Trigger $": "${:,.2f}",
                    "VWAP":      "${:,.2f}",
                    "OR Low":    "${:,.2f}",
                    "OR High":   "${:,.2f}",
                    "PM High":   "${:,.2f}",
                    "9 EMA":     "${:,.2f}",
                    "20 EMA":    "${:,.2f}",
                    "cRVOL":     "{:.2f}",
                    "RS Score":  "{:+.2f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

with tab_movers:
    st.subheader("Stage 1 · Premarket Movers")
    st.caption("After % change / $ volume / price / float filters, sector + theme tagged.")
    df = _movers_df(result)
    if df.empty:
        st.info("No movers survived Stage 1 filters.")
    else:
        st.dataframe(
            df.style.map(_style_pct, subset=["% PM"]).format(
                {
                    "% PM":         "{:+.2f}%",
                    "RVOL":         "{:.2f}",
                    "$ Volume (M)": "{:,.1f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
            height=560,
        )

with tab_sectors:
    st.subheader("Stage 2 · Sector Momentum Score")
    st.caption("Composite z-score across sectors. Higher = stronger group.")
    df = _sectors_df(result)
    if df.empty:
        st.info("No sector had enough qualifying movers to score.")
    else:
        left, right = st.columns([2, 3])
        with left:
            st.bar_chart(df.set_index("Sector")["Score"])
        with right:
            st.dataframe(
                df.style.map(_style_pct, subset=["Median % PM", "Sector ETF %"]).format(
                    {
                        "Score":        "{:+.2f}",
                        "Median % PM":  "{:+.2f}%",
                        "Sector ETF %": "{:+.2f}%",
                        "Median RVOL":  "{:.2f}",
                        "$ Vol (M)":    "{:,.1f}",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )

with tab_breadth:
    st.subheader("Stage 3 · Internal Sector Breadth")
    st.caption("A sector must pass ≥ 3 of 5 checks to advance to Stage 4.")
    if not result.breadth_metrics:
        st.info("No sectors reached Stage 3.")
    for sector, bm in result.breadth_metrics.items():
        status = "🟢 PASS" if bm.passed else "🔴 FAIL"
        with st.container(border=True):
            st.markdown(f"### {sector} — {status}  ·  {bm.checks_passed}/5 checks")
            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("% Up",           f"{bm.pct_up:.0f}%")
            k2.metric("A/D Ratio",      f"{bm.advance_decline_ratio:.1f}")
            k3.metric("% > Prior High", f"{bm.pct_above_prior_high:.0f}%")
            k4.metric("% RVOL > 2",     f"{bm.pct_rvol_above_2:.0f}%")
            k5.metric("Diffusion",      f"{bm.diffusion:+.2f}")

with tab_leaders:
    st.subheader("Stage 4 · Leaders per Surviving Sector")
    if not result.leaders_by_sector:
        st.info("No sectors passed breadth, so no leaders were ranked.")
    for sector, leaders in result.leaders_by_sector.items():
        st.markdown(f"### {sector}")
        df = _leaders_df(leaders)
        if df.empty:
            st.caption("No leaders survived extension filter.")
            continue
        st.dataframe(
            df.style.map(_style_pct, subset=["% PM", "Ext % (20d MA)"]).format(
                {
                    "Score":          "{:.2f}",
                    "% PM":           "{:+.2f}%",
                    "RVOL":           "{:.2f}",
                    "Float Rotation": "{:.3f}",
                    "Ext % (20d MA)": "{:+.1f}%",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
