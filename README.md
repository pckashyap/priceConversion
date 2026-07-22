# priceConversion — Premarket Sector-Momentum Scanner

A staged premarket scanner that follows the flow

> **News / Theme → Sector Strength → Leading Stocks → Entry Setup**

to build a *small*, *confirmed* watchlist every morning instead of chasing a
scrollable list of gappers.

See [`STRATEGY.md`](./STRATEGY.md) for the trading logic. This README covers the
package layout and how to run it.

## Install

```bash
pip install -r requirements.txt
```

`yfinance` is optional and only needed for the reference data provider. Plug
in Polygon / IBKR / Alpaca / Databento by implementing `DataProvider`.

## Run

### Web dashboard (FastAPI + single-file HTML)

```bash
uvicorn webapp.server:app --reload
```

Opens at <http://localhost:8000>. Dark-themed dashboard with:

- Header controls: data-provider dropdown (Mock / yfinance), premarket-only
  toggle, **Run Scan** button.
- Metric cards for Movers / Ranked Sectors / Passing Breadth / Confirmed Setups.
- Tabs for each stage (Setups · Movers · Sector Momentum · Breadth · Leaders).
- Sortable tables (click any column header), color-coded % and RS cells,
  toast notifications, empty states.

The server exposes a JSON API too:

```bash
curl 'http://localhost:8000/api/scan?provider=mock&premarket_only=false'
```

### Streamlit dashboard (alternative)

```bash
streamlit run ui/streamlit_app.py
```

Opens at <http://localhost:8501>. Same six stages, laid out as Streamlit tabs
and metric cards.

### CLI

```bash
# full pipeline, uses config/settings.yaml + config/sectors.yaml
python -m premarket_scan.cli scan

# just stages 1–4 (before the open)
python -m premarket_scan.cli scan --premarket-only

# print the strategy config actually being used
python -m premarket_scan.cli config
```

Programmatic use:

```python
from premarket_scan.pipeline import Pipeline
from premarket_scan.data.yfinance_provider import YFinanceProvider

pipe = Pipeline(provider=YFinanceProvider())
result = pipe.run()

for setup in result.confirmed_setups:
    print(setup.ticker, setup.sector, setup.rs_score, setup.trigger_price)
```

## Layout

```
premarket_scan/
  indicators.py          # VWAP, EMA, RVOL, opening range, ATR
  data/
    provider.py          # DataProvider ABC + dataclasses (Bar, Quote, ...)
    yfinance_provider.py # reference impl (optional dep)
  theme_scanner.py       # Stage 1
  sector_momentum.py     # Stage 2
  breadth.py             # Stage 3
  leadership.py          # Stage 4
  confirmation.py        # Stage 5
  relative_strength.py   # Stage 6
  pipeline.py            # orchestrator (Result dataclass)
  cli.py                 # `python -m premarket_scan.cli`
webapp/
  server.py              # FastAPI: `uvicorn webapp.server:app --reload`
  static/index.html      # single-file dashboard (HTML + CSS + vanilla JS)
ui/
  streamlit_app.py       # Streamlit alt: `streamlit run ui/streamlit_app.py`
config/
  sectors.yaml           # sector → tickers + ETF map, theme baskets
  settings.yaml          # thresholds for every stage
examples/
  mock_run.py            # deterministic no-network demo of the pipeline
tests/                   # pure-logic tests (no network)
```

## Tests

```bash
pytest -q
```
