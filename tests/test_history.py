"""Long history: splicing, false jumps and rolling windows. Invented prices, no network."""
import numpy as np
import pandas as pd
import pytest

from app import analytics, prices

DAYS = pd.bdate_range("2000-01-03", "2020-12-31")
BASE = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(.0002, .01, len(DAYS)))), index=DAYS)


def test_false_jumps_are_removed_and_real_ones_kept():
    s = BASE.copy()
    s.iloc[1000:1003] *= 1.45                 # goes back after three days
    s.iloc[:500] *= 1.4                       # wrong level for a long time
    out, n = analytics.repaired(s, BASE * 2)
    assert n == 3 and np.allclose(out / BASE, (out / BASE).iloc[-1])
    crash = BASE.copy()
    crash.iloc[2000:] *= .85                  # the reference falls too
    out, n = analytics.repaired(crash, crash * 2)
    assert n == 0 and out.equals(crash)


@pytest.mark.parametrize("lag", [0, 1])
def test_real_rebound_after_a_fall_is_kept(lag):
    def path(first):
        s = BASE.copy()
        s.iloc[first:] *= .87                 # falls, then rebounds: almost no move over the whole week
        s.iloc[first + 2:] *= 1.16
        return s
    s = path(2000 + lag)                      # European ETFs follow the US reference one day later
    out, n = analytics.repaired(s, path(2000) * 2)
    assert n == 0 and out.equals(s)


def test_chain_is_extended_once():
    assert analytics.extend(["VWCE.DE"]) == ["VWCE.DE", "IWDA.AS", "SYN:WORLD"]
    assert analytics.extend(["X", "AAXJ", "PRASX"]) == ["X", "AAXJ", "PRASX"]


def test_rolling_windows():
    s = pd.Series(1.1 ** ((DAYS - DAYS[0]).days / 365.25), index=DAYS)
    r = analytics.rolling(s, s ** .5)
    assert set(r) == {"1", "3", "5", "10", "15", "20"} and r["20"]["n"] == (DAYS + pd.DateOffset(years=20) <= DAYS[-1]).sum()
    assert r["10"]["median"] == pytest.approx(.1, abs=1e-3) and r["10"]["beats"] == 1 and r["10"]["loss"] == 0


def test_backtest_uses_old_proxy_and_metrics_ignore_thinning(monkeypatch):
    df = pd.DataFrame({"NEW": BASE["2015":] / 7, "EIMI.MI": BASE["2010":], "VEIEX": BASE * 3})
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: df[[s for s in syms if s in df]])
    p = lambda: [{"name": "A", "components": [{"chain": ["NEW", "EIMI.MI"], "weight": 1, "label": "Nuovo"}]}]
    a, b = analytics.backtest(p()), analytics.backtest(p(), raw=True)
    assert a["start"] == "2000-01-03" and [x["proxy"] for x in a["proxies"]] == ["EIMI.MI", "VEIEX"]
    x, y = a["results"][0], b["results"][0]
    assert x["metrics"] == y["metrics"] and len(a["dates"]) == len(x["wealth"]) == len(x["index"]) < len(y["dates"]) / 4
    assert "dates" not in x and a["dates"][0] == y["dates"][0] and a["dates"][-1] == y["dates"][-1]
    for h, r in y["rolling"].items():  # the page takes the first days of the shared list
        assert a["rolling_dates"][:len(x["rolling"][h]["cagr"])] == r["dates"] and x["rolling"][h]["median"] == r["median"]
    short = analytics.backtest(p(), rolls=False)
    assert short["results"][0]["rolling"] == {} and short["results"][0]["metrics"] == x["metrics"]
    assert x["metrics"]["total"] == pytest.approx(BASE.iloc[-1] / BASE.iloc[0] - 1, abs=1e-5)


def test_bond_index_from_yields():
    flat = pd.Series(5.0, index=pd.date_range("2000-01-01", periods=25, freq="MS"))
    s = prices._bond_index(flat, 7)
    assert s.iloc[-1] / s.iloc[0] == pytest.approx((1 + .05 / 12) ** 24, rel=1e-3)
    up = flat.copy()
    up.iloc[12:] = 6.0
    assert prices._bond_index(up, 7).iloc[-1] < s.iloc[-1]


@pytest.mark.parametrize("market, last, prev", [(122.5, 122.5, 121), (None, 121, 118), (float("nan"), 121, 118)])
def test_quote_without_the_last_close(monkeypatch, market, last, prev):
    class Ticker:
        def __init__(self, s): self.history_metadata = {"regularMarketPrice": market, "currency": "EUR"}
        def history(self, **k): return pd.DataFrame({"Close": [118, 121, np.nan]}, index=pd.date_range("2026-12-21", periods=3, tz="Europe/Rome"))
    monkeypatch.setattr(prices.yf, "Ticker", Ticker)
    q = prices._quote_one("X.MI")
    assert (q["last"], q["prev"]) == (last, prev)


def test_montecarlo_compares_results_and_deposits_in_the_same_euros(monkeypatch):
    days = pd.bdate_range("2010-01-01", "2015-12-31")
    flat = {"series": pd.Series(1.0, index=days), "start": "2010-01-01"}
    monkeypatch.setattr(analytics, "backtest", lambda *a, **k: flat)
    run = lambda infl: analytics.montecarlo([], years=10, initial=1000, monthly=10, n=50, inflation=infl, seed=1)
    a, b = run(0), run(.03)
    assert a["invested"][-1] == 2200 and a["prob_loss"] == 0
    falling = {"series": pd.Series(np.linspace(1, .5, len(days)), index=days), "start": "2010-01-01"}
    monkeypatch.setattr(analytics, "backtest", lambda *a, **k: falling)
    falls = [analytics.montecarlo([], years=10, initial=1000, monthly=m, n=50, seed=1)["worst_path_dd"] for m in (0, 500)]
    assert falls[0] == falls[1] < -.5  # deposits do not hide the fall
    assert b["invested"][-1] < 2200 and b["prob_loss"] == 1  # no return with 3% inflation: purchasing power is lost


def test_repeated_first_quotes_are_not_history():
    days = pd.bdate_range("2009-09-01", periods=100)
    old = pd.Series(np.linspace(100, 150, 100), index=days)
    new = old.copy()
    new.iloc[:60] = 140.0  # the same quote for months, then the real ones
    s = analytics.spliced(["NEW", "OLD"], pd.DataFrame({"NEW": new, "OLD": old}))
    assert s.iloc[-1] / s.iloc[0] == pytest.approx(1.5)
