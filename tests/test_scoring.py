from premarket_scan import breadth, leadership, sector_momentum, theme_scanner
from premarket_scan.data.provider import TickerSnapshot


def _snap(t, pct, vol=1_000_000, price=100.0, prior_high=None, catalyst=None):
    prior = price / (1 + pct / 100)
    return TickerSnapshot(
        ticker=t,
        prior_close=prior,
        prior_high=prior_high if prior_high is not None else prior * 1.01,
        prior_low=prior * 0.99,
        pm_high=price * 1.001,
        pm_low=prior * 0.99,
        pm_last=price,
        pm_volume=vol,
        pm_vwap=price * 0.999,
        avg_daily_volume_20=5_000_000,
        float_shares=100_000_000,
        ma20_daily=prior * 0.97,
        catalyst=catalyst,
    )


SECTOR_MEMBERS = {
    "Technology": ["AAPL", "MSFT", "NVDA", "AMD", "AVGO"],
    "Energy":     ["XOM", "CVX", "COP", "EOG"],
}
THEME_MEMBERS = {"AI": ["NVDA", "AMD", "SMCI"]}


def test_theme_scanner_filters_and_tags():
    snaps = [
        _snap("NVDA", 5.0, vol=3_000_000, price=500),
        _snap("AMD",  4.0, vol=2_000_000, price=200),
        _snap("AAPL", 0.5, vol=500_000, price=200),        # too small a move
        _snap("MSFT", 3.0, vol=100, price=200),            # $ vol too low
        _snap("XOM",  -3.0, vol=2_000_000, price=100),
    ]
    movers = theme_scanner.scan(
        snaps, SECTOR_MEMBERS, THEME_MEMBERS,
        min_abs_pct_change=2.0,
        min_pm_dollar_volume=1_000_000,
        min_price=2.0,
        min_float=None,
    )
    tickers = [m.ticker for m in movers]
    assert set(tickers) == {"NVDA", "AMD", "XOM"}

    nvda = next(m for m in movers if m.ticker == "NVDA")
    assert nvda.sector == "Technology"
    assert "AI" in nvda.themes


def test_sector_momentum_ranks_tech_over_energy():
    snaps = [
        _snap("NVDA", 6.0, vol=5_000_000, price=500),
        _snap("AMD",  5.5, vol=4_000_000, price=200),
        _snap("AVGO", 4.5, vol=3_000_000, price=1200),
        _snap("XOM",  1.5, vol=2_000_000, price=100),
        _snap("CVX",  1.0, vol=2_000_000, price=100),
        _snap("COP",  0.8, vol=2_000_000, price=100),
    ]
    movers = theme_scanner.scan(
        snaps, SECTOR_MEMBERS, THEME_MEMBERS,
        min_abs_pct_change=0.5,
        min_pm_dollar_volume=1_000_000,
        min_price=2.0,
        min_float=None,
    )
    etf_pct = {"Technology": 3.5, "Energy": 0.8}
    scored = sector_momentum.score(movers, etf_pct, min_qualifying_movers=3, keep_top_n_sectors=5)
    assert scored[0].sector == "Technology"
    assert scored[0].score > scored[-1].score


def test_breadth_pass_and_fail():
    strong = [_snap(f"T{i}", 4.0, vol=2_000_000, price=50) for i in range(8)]
    strong += [_snap("T8", -1.0, vol=500_000, price=50)]
    bm = breadth.compute("Technology", strong)
    assert bm.passed

    weak = [_snap("T1", 4.0, vol=2_000_000, price=50)]
    weak += [_snap(f"T{i}", -0.5, vol=500_000, price=50) for i in range(2, 8)]
    bm2 = breadth.compute("Technology", weak)
    assert not bm2.passed


def test_leadership_prefers_higher_score_and_catalyst():
    movers = [
        theme_scanner.TickerMove(
            snapshot=_snap("NVDA", 6.0, vol=5_000_000, price=500, catalyst="earnings"),
            sector="Technology",
            themes=["AI"],
        ),
        theme_scanner.TickerMove(
            snapshot=_snap("AMD", 5.0, vol=4_000_000, price=200),
            sector="Technology",
        ),
        theme_scanner.TickerMove(
            snapshot=_snap("AVGO", 1.0, vol=3_000_000, price=1200),
            sector="Technology",
        ),
    ]
    ranked = leadership.rank(
        {"Technology": movers},
        top_n_leaders=2,
        max_extension_pct=None,
    )
    top = [l.ticker for l in ranked["Technology"]]
    assert top[0] == "NVDA"
