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
    assert set(r) == {"1", "3", "5", "10", "15", "20"} and r["20"]["n"] < 15
    assert r["10"]["median"] == pytest.approx(.1, abs=1e-3) and r["10"]["beats"] == 1 and r["10"]["loss"] == 0


def test_backtest_uses_old_proxy_and_metrics_ignore_thinning(monkeypatch):
    df = pd.DataFrame({"NEW": BASE["2015":] / 7, "EIMI.MI": BASE["2010":], "VEIEX": BASE * 3})
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: df[[s for s in syms if s in df]])
    p = lambda: [{"name": "A", "components": [{"chain": ["NEW", "EIMI.MI"], "weight": 1, "label": "Nuovo"}]}]
    a, b = analytics.backtest(p()), analytics.backtest(p(), raw=True)
    assert a["start"] == "2000-01-03" and [x["proxy"] for x in a["proxies"]] == ["EIMI.MI", "VEIEX"]
    x, y = a["results"][0], b["results"][0]
    assert x["metrics"] == y["metrics"] and len(x["dates"]) < len(y["dates"]) / 4
    assert x["metrics"]["total"] == pytest.approx(BASE.iloc[-1] / BASE.iloc[0] - 1, abs=1e-5)


def test_bond_index_from_yields():
    flat = pd.Series(5.0, index=pd.date_range("2000-01-01", periods=25, freq="MS"))
    s = prices._bond_index(flat, 7)
    assert s.iloc[-1] / s.iloc[0] == pytest.approx((1 + .05 / 12) ** 24, rel=1e-3)
    up = flat.copy()
    up.iloc[12:] = 6.0
    assert prices._bond_index(up, 7).iloc[-1] < s.iloc[-1]
