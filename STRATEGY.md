# Premarket Sector-Momentum Scan Strategy

Trade flow: **News/Theme → Sector Strength → Leading Stocks → Entry Setup**.

The idea is to stop staring at random gappers and instead let the *strongest theme
of the day* pick the sector, the *strongest sector* pick the stocks, and the
*strongest stock inside that sector* pick the trade — then only pull the trigger
when the tape confirms after the open.

The scan runs in six ordered stages. Each stage narrows the universe and only
survivors pass to the next stage.

---

## Stage 1 — Premarket Theme Scanner (04:00–08:00 ET)

**Goal:** find *what* the market cares about this morning before the bell.

Pull every US-listed common stock and ETF that has traded in premarket and rank
them by:

| Filter                          | Default threshold                     |
| ------------------------------- | ------------------------------------- |
| Absolute premarket % change     | `abs(pct_change) >= 2.0%`             |
| Premarket dollar volume         | `pm_shares * vwap >= $1,000,000`      |
| Price                           | `>= $2`  (avoid penny noise)          |
| Float                           | `>= 5M`  (avoid thin illiquid names)  |

Every surviving ticker is tagged with:

1. Its GICS **sector** (from `config/sectors.yaml`).
2. Its **theme** tag(s) — AI, semis, EV, biotech, cannabis, solar, uranium,
   crypto-proxy, china-tech, defense, obesity-drugs, etc.
3. Its **catalyst** (earnings, guidance, upgrade, M&A, FDA, macro headline). A
   catalyst is *optional* but boosts the score.

Output of Stage 1 is a `list[TickerMove]` sorted by dollar-volume-weighted
momentum, plus a `theme_bucket` groupby that we hand to Stage 2.

---

## Stage 2 — Sector Momentum Score

For every sector (and theme) that had ≥ 3 qualifying movers in Stage 1 we compute
a single scalar score:

```
SectorScore =
      0.35 * z(median_pct_change_top10)
    + 0.20 * z(sector_ETF_pct_change)          # XLK, XLF, SMH, ARKK, TAN, XBI...
    + 0.20 * z(median_RVOL_top10)
    + 0.15 * z(count_up_more_than_3pct)
    + 0.10 * z(dollar_volume_top10)
```

`z(·)` is a cross-sector z-score so the score is comparable across sectors on
the same morning. We rank sectors and keep the top 3 (configurable) as
**strong sectors of the day**. Everything below the median is dropped.

Sector ETF map lives in `config/sectors.yaml`:

```
Technology       → XLK   (theme: SMH for semis, IGV for software)
Financials       → XLF
Healthcare       → XLV   (theme: XBI for biotech, IHI for devices)
Energy           → XLE
Industrials      → XLI
ConsumerDisc     → XLY
ConsumerStap     → XLP
Utilities        → XLU
Materials        → XLB
RealEstate       → XLRE
CommServices     → XLC
```

---

## Stage 3 — Internal Sector Breadth

Sector-level % change alone can be misleading — one megacap can pull XLK green
while everything else is red. Breadth confirms the move is *broad*.

For each strong sector, compute:

| Metric                    | Confirming when                       |
| ------------------------- | ------------------------------------- |
| `% members up in PM`      | `>= 60%`                              |
| Advance/decline ratio     | `>= 2.0`                              |
| `% above prior-day high`  | `>= 30%`                              |
| `% RVOL > 2`              | `>= 40%`                              |
| McClellan-style diffusion | `mean(sign(pct_change)) >= +0.4`      |

A sector must pass **at least 3 of the 5** breadth checks to advance. If a
theme is one-stock-heavy (e.g. NVDA carrying "AI") the breadth check fails and
we deliberately don't trade that theme — we'd just be trading NVDA.

---

## Stage 4 — Leadership Scan (pick the horses)

Inside each surviving sector, rank the members and keep the top 3 leaders by a
composite score:

```
LeaderScore =
      0.30 * pct_change_pm
    + 0.25 * rvol
    + 0.20 * (1 if pm_high > prior_day_high else 0)   # clean break
    + 0.15 * (1 if has_catalyst else 0)
    + 0.10 * float_rotation                            # pm_vol / float
```

We prefer leaders that are:

- **Making new premarket highs** into 08:00–09:30 (holding gains, not fading).
- On a **fresh catalyst** (earnings beat, upgrade, contract, FDA, guidance).
- **Not extended** > ~15% above the 20-day MA (avoid chasing exhausted moves —
  those are better as fades, not longs).

The output is a short **watchlist** — usually 6–12 tickers total across 2–3
sectors — that we actually stare at from 09:25 onward.

---

## Stage 5 — Entry Confirmation (post-open, 09:30–10:00 ET)

We do **not** buy in premarket. We wait for the open and let the auction print
a real price, then require **all** of these to be true before entry:

| Signal                    | Rule                                                    |
| ------------------------- | ------------------------------------------------------- |
| **VWAP**                  | Price above session VWAP, VWAP sloping up               |
| **Opening Range**         | Break above the first 5-min (or 15-min) OR high         |
| **Premarket High**        | Reclaim / break above PM high on volume                 |
| **Relative Volume**       | Cumulative RVOL ≥ 2.0 within first 15 min               |
| **9 EMA > 20 EMA (5-min)**| Fast > slow, both sloping up, price above the 9         |

An entry is a 5-min close above the trigger level with all five conditions
green. Stop goes below the last 5-min swing low or the OR low, whichever is
tighter. Size so that stop = 0.5–1.0 R of the account.

Add-on rule: if price makes a higher-low against VWAP inside the first 30 min
and the sector is still leading (Stage 6), we can add to the runner.

---

## Stage 6 — Relative Strength vs Sector

Even a perfect setup can fail if the underlying sector rolls over. We track
**RS vs sector ETF** live and use it as the trailing-truth of the trade.

```
RS_ratio(t)   = (stock_price(t) / stock_price(open))
              / (sector_etf(t)  / sector_etf(open))

RS_score      = (RS_ratio - 1) * 100          # in "percent outperformance"
```

Rules:

- **Enter only if `RS_score >= +0.5`** at trigger time (stock is outperforming
  its sector at that instant).
- **Trail:** if `RS_score` crosses back below 0 and stays below for two 5-min
  bars, tighten the stop to breakeven. If it turns negative *and* price loses
  VWAP, exit.
- **Rotate:** the leader with the highest live RS gets the next add; laggards
  in the same sector get cut.

This is what stops us from bag-holding a "leader" that has quietly become the
laggard of a fading group.

---

## Defaults & knobs

All thresholds above live in `config/settings.yaml` and can be tuned per
regime (trend day vs chop, high-VIX vs low-VIX). The `pipeline.run()` entry
point returns each stage's output so you can inspect *why* a name did or did
not make the cut.

## What this strategy is not

- Not a fade / short-squeeze scanner. Every rule is long-biased-continuation.
  For fades, invert Stage 5 (below VWAP, failed OR, RS_score < 0) and require
  Stage 2 sector *weakness*.
- Not a low-float parabolic scanner. The float and dollar-volume filters
  explicitly avoid pump-and-dump names. If you want those, drop the float
  filter and add a `pct_change_pm >= 20%` gate.
- Not backtested in this repo. The scanner is a live-decision-support tool;
  historical bar data + a paper-trading loop are the next step.
