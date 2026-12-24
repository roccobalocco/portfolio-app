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
    assert a["start"] == "2000-01-03" and [x["proxy"] for x in a["proxies"]] == ["EIMI.MI", "VEIEX"] and {x["similarity"] for x in a["proxies"]} == {1}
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
    flat = {"series": pd.Series(1.0, index=days), "start": "2010-01-01", "history": {}}
    monkeypatch.setattr(analytics, "backtest", lambda *a, **k: flat)
    run = lambda infl: analytics.montecarlo([], years=10, initial=1000, monthly=10, n=50, inflation=infl, seed=1)
    a, b = run(0), run(.03)
    assert a["invested"][-1] == 2200 and a["prob_loss"] == 0
    falling = {"series": pd.Series(np.linspace(1, .5, len(days)), index=days), "start": "2010-01-01", "history": {}}
    monkeypatch.setattr(analytics, "backtest", lambda *a, **k: falling)
    falls = [analytics.montecarlo([], years=10, initial=1000, monthly=m, n=50, seed=1)["worst_path_dd"] for m in (0, 500)]
    assert falls[0] == falls[1] < -.5  # deposits do not hide the fall
    assert b["invested"][-1] < 2200 and b["prob_loss"] == 1  # no return with 3% inflation: purchasing power is lost


def test_repeated_first_quotes_are_not_history():
    days = pd.bdate_range("2009-09-01", periods=400)
    old = pd.Series(BASE.values[:400], index=days)
    new = old.copy()
    new.iloc[:60] = old.iloc[60] * 1.4  # the same quote for months, then the real ones
    s = analytics.spliced(["NEW", "OLD"], pd.DataFrame({"NEW": new, "OLD": old}))
    assert s.iloc[-1] / s.iloc[0] == pytest.approx(old.iloc[-1] / old.iloc[0])


# ------------------------------------------------------------------ substitutes
def noisy(s, share, seed=2):
    """Moves like s, with `share` as much noise on top."""
    return pd.Series(100 * np.exp(np.cumsum(np.log(s).diff().fillna(0) + np.random.default_rng(seed).normal(0, .01 * share, len(s)))), index=s.index)


def test_similarity_sees_direction_and_size():
    r = BASE.pct_change().fillna(0)
    named = lambda s, n: s.rename(n)
    like = lambda s, n: analytics.similarity(named(BASE, "A"), named(s, n))
    assert like(BASE * 3, "same") == 1
    assert like((1 + 2 * r).cumprod(), "double") == pytest.approx(.8, abs=.02)  # a correlation would say 100%
    assert like((1 - r).cumprod(), "opposite") < -.9
    assert like(noisy(BASE, .3), "near") > .9 > like(noisy(BASE, 1), "far")
    assert like(BASE.iloc[-200:], "new") is None  # less than a year
    broken = BASE.copy()
    broken.iloc[3000:3003] *= 1.45
    assert like(broken, "false jump") > .98


def series():
    return pd.DataFrame({"NEW": BASE["2015":], "GOOD": noisy(BASE, .3), "FAR": noisy(BASE, 2), "SHORT": BASE["2020-06":]})


@pytest.mark.parametrize("chain, start, used, refused", [
    (["NEW", "GOOD"], "2000-01-03", ["GOOD"], []),
    (["NEW", "FAR", "GOOD"], "2000-01-03", ["GOOD"], ["FAR"]),   # each one is compared with the real instrument
    (["NEW", "+FAR"], "2015-01-01", [], ["FAR"]),               # also when the person wrote it
    (["SHORT", "GOOD"], "2020-06-01", [], ["GOOD"]),             # not measurable: an automatic one is not used
    (["SHORT", "+GOOD"], "2000-01-03", ["GOOD"], []),            # the person's choice is
    (["+FAR"], "2000-01-03", ["FAR"], []),
    (["NONE", "GOOD"], None, [], ["GOOD"]), ([], None, [], [])])
def test_only_similar_substitutes_are_used(chain, start, used, refused):
    notes = {}
    s = analytics.spliced(chain, series(), notes)
    assert (s is None and start is None) or str(s.index[0].date()) == start
    assert [x[0] for x in notes["used"]] == used and [x[0] for x in notes["refused"]] == refused


def test_one_missing_history_stops_that_portfolio_only(monkeypatch):
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: series().reindex(columns=syms))
    part = lambda label, *chain: {"chain": list(chain), "weight": 1, "label": label}
    mine = lambda: {"name": "Attuale", "components": [part("Fondo", "GOOD"), part("Quadro")]}
    bench = lambda: {"name": "B", "is_benchmark": True, "components": [part("B", "FAR")]}
    r = analytics.backtest([mine(), bench()])
    assert "Analisi non possibile per Attuale. «Quadro» non ha" in r["error"] and "«Quadro»" in r["error"] and "results" not in r
    r = analytics.backtest([mine(), {"name": "Prova", "components": [part("Fondo", "NEW")]}, bench()])
    assert [x["name"] for x in r["results"]] == ["Prova", "B"] and "«Quadro»" in r["warnings"][0]
    assert r["limit"] == {"date": "2015-01-01", "label": "Fondo"}
    gone = analytics.backtest([{"name": "Attuale", "components": [part("Fondo", "GONE.MI")]}])
    assert "Yahoo non ha dato prezzi per GONE.MI" in gone["error"]
    assert "«Quadro»" in analytics.montecarlo(mine()["components"], n=10)["error"]
    assert "«Quadro»" in analytics.correlation(mine()["components"])["error"]


def test_only_the_own_prices_when_the_person_asks(monkeypatch):
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: series().reindex(columns=syms))
    part = lambda *chain: {"chain": list(chain), "weight": 1, "label": chain[0]}
    mine = lambda *chain: [{"name": "Attuale", "components": [part(*chain)]}, {"name": "B", "is_benchmark": True, "components": [part("NEW", "GOOD")]}]
    run = lambda own, *chain: analytics.backtest(mine(*chain), own_only=own)
    assert run(False, "NEW", "GOOD")["start"] < "2001" and run(True, "NEW", "GOOD")["start"] == "2015-01-01"
    r = run(True, "NEW", "+GOOD", "FAR")
    assert r["proxies"] == r["refused"] == [] and r["own_only"] and len(r["results"]) == 2  # the benchmark keeps its long history
    assert "«+GOOD» non ha uno storico dei prezzi. In «Anni senza dati»" in run(True, "+GOOD")["error"]


def test_the_least_similar_comes_first(monkeypatch):
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: series().assign(MID=noisy(BASE, .6)).reindex(columns=syms))
    parts = [{"chain": c, "weight": 1, "label": c[0]} for c in (["NEW", "GOOD"], ["NEW", "MID"], ["+FAR"])]
    parts[1]["label"] = "MEDIO"
    r = analytics.backtest([{"name": "Attuale", "components": parts}])
    assert [x["proxy"] for x in r["proxies"]] == ["FAR", "MID", "GOOD"] and r["proxies"][0]["similarity"] is None


A = {"name": "Fondo", "symbol": "X.MI", "asset_class": "Azionario", "region": "", "area": "Sviluppati"}


@pytest.mark.parametrize("a, kind, substitutes", [
    ({"name": "Pinco Physical Gold ETC"}, "materie", ["GC=F"]), ({"name": "Pinco Physical Gold ETC", "region": "Mondo"}, "materie", ["GC=F"]),
    ({"name": "Argento", "asset_class": "Materie prime"}, "materie", ["SI=F"]), ({"name": "Pinco Broad Commodities", "asset_class": "Materie prime"}, "materie", []),
    ({"name": "Gold and Silver Basket", "asset_class": "Materie prime"}, "materie", []), ({"name": "Pinco Bitcoin ETN A", "instrument": "Azione"}, "cripto", ["BTC-EUR"]),
    ({"name": "Solana", "symbol": "SOL-EUR"}, "cripto", []), ({"name": "Pinco Overnight", "asset_class": "Monetario", "region": "Monetario"}, "liquidita", []),
    ({"name": "Pinco Gold Miners ETF", "region": "Mondo"}, None, ["IWDA.AS"]), ({"name": "Pinco Crypto and Blockchain Innovators"}, None, []),
    ({"name": "Pinco Gold", "instrument": "Azione"}, None, []), ({}, None, []), ({"area": "Emergenti"}, None, ["EIMI.MI"]),
    ({"asset_class": "Obbligazionario"}, None, []), ({"asset_class": "Obbligazionario", "region": "Governativo Eurozona"}, None, ["XGLE.DE"])])
def test_substitutes_are_recognised_or_missing(a, kind, substitutes):
    a = {**A, **a}
    assert analytics.nature(a) == kind and analytics.auto_proxies(a) == substitutes


def test_chain_tells_who_chose_the_substitute():
    a = {**A, "region": "Mondo", "price_source": "yahoo", "proxy_symbol": "IWDA.AS, B"}
    assert analytics.full_chain(a) == ["X.MI", "+IWDA.AS", "+B"]
    assert analytics.full_chain({**a, "price_source": "manual", "symbol": ""}) == ["+IWDA.AS", "+B"]
    assert analytics.extend(["X", "+VWCE.DE"]) == ["X", "+VWCE.DE", "IWDA.AS", "SYN:WORLD"]
