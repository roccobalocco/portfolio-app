"""Known answers for the calculations: every expected number is worked out by hand, never copied from the app."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest
from test_import import cl  # noqa: F401

from app import analytics, insights, prices

DAYS = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=6)


def held(cl, monkeypatch, closes, trades):
    """One security with these last closes; trades: (day, kind, quantity, price)."""
    px = pd.DataFrame({"AAA.MI": np.array(closes, float)}, index=DAYS[-len(closes):])
    monkeypatch.setattr(prices, "closes", lambda s, **k: px.reindex(columns=list(s)))
    monkeypatch.setattr(prices, "quotes", lambda s, *a, **k: {})
    aid = cl.post("/api/assets", json={"name": "Prova", "symbol": "AAA.MI", "price_source": "yahoo"}).json()["id"]
    for i, kind, q, p in trades:
        assert cl.post("/api/transactions", json={"asset_id": aid, "date": str(px.index[i].date()), "kind": kind, "quantity": q, "price": p}).status_code == 200
    return cl.get("/api/performance").json()


@pytest.mark.parametrize("closes, trades, right", [
    ([100, 110, 110], [(0, "BUY", 10, 100)], .10),
    ([100, 99, 99], [(0, "BUY", 10, 100), (1, "SELL", 10, 99)], -.01),   # was -100%
    ([100, 101, 101], [(0, "BUY", 10, 100), (1, "SELL", 10, 101)], .01),
    ([100, 101, 101], [(0, "BUY", 10, 100), (1, "SELL", 9, 101)], .01),
    ([100, 98, 98], [(0, "BUY", 10, 100), (1, "SELL", 2, 98)], -.02),
    ([100, 99, 50, 55], [(0, "BUY", 10, 100), (1, "SELL", 10, 99), (2, "BUY", 10, 50)], .99 * 1.1 - 1),
])
def test_twr_does_not_depend_on_sales(cl, monkeypatch, closes, trades, right):
    r = held(cl, monkeypatch, closes, trades)
    assert r["kpi"]["twr"] == pytest.approx(right) and r["series"]["twr"][-1] == pytest.approx(right, abs=1e-6)
    assert np.prod([1 + m["return"] for m in r["monthly"]]) - 1 == pytest.approx(right, abs=1e-5)


def test_drawdown_counts_a_fall_on_the_first_day(cl, monkeypatch):
    assert held(cl, monkeypatch, [95, 95, 95], [(0, "BUY", 10, 100)])["kpi"]["max_drawdown"] == pytest.approx(-.05)


@pytest.mark.parametrize("closes, price, right", [([100, 99, 99], 99, -.01), ([100, 120, 120], 120, .2)])
def test_return_of_a_security_sold_on_the_first_day_of_the_period(cl, monkeypatch, closes, price, right):
    held(cl, monkeypatch, closes, [(0, "BUY", 10, 100), (1, "SELL", 10, price)])
    day = str(DAYS[-2].date())
    a = cl.get("/api/performance", params={"start": day, "end": day}).json()["per_asset"][0]
    assert a["return"] == pytest.approx(right) and a["contribution"] == pytest.approx(right)


def test_scenario_of_a_year_is_that_year(monkeypatch):
    d = pd.bdate_range("2022-12-01", "2024-01-31")
    x = pd.DataFrame({"A1": np.arange(100., 100 + len(d))}, index=d)
    monkeypatch.setattr(prices, "closes", lambda s, **k: x.reindex(columns=list(s)))
    r = analytics.backtest([{"name": "P", "components": [{"chain": ["A1"], "weight": 1}]}], rolls=False)["results"][0]
    assert next(s["return"] for s in r["scenarios"] if s["name"] == "Anno 2023") == pytest.approx(next(y["return"] for y in r["yearly"] if y["year"] == 2023))


def test_backtest_starts_the_same_day_when_a_market_is_closed(monkeypatch):
    d = pd.bdate_range("2025-01-01", "2025-03-31")
    x = pd.DataFrame({"A1": np.linspace(100, 160, len(d)), "B1": np.linspace(50, 60, len(d))}, index=d)
    start = d[20]
    x.loc[start, "A1"] = np.nan  # closed: the last price, of the day before, still holds
    monkeypatch.setattr(prices, "closes", lambda s, **k: x.reindex(columns=list(s)))
    right_a, right_b = x.A1.iloc[-1] / x.A1.iloc[19], x.B1.iloc[-1] / x.B1.iloc[20]
    for w in ({"A1": 1}, {"A1": .5, "B1": .5}):
        r = analytics.backtest([{"name": "P", "components": [{"chain": [s], "weight": v} for s, v in w.items()]},
                                {"name": "B", "components": [{"chain": ["B1"], "weight": 1}], "is_benchmark": True}],
                               start=str(start.date()), raw=True, rolls=False)
        assert r["start"] == str(start.date())
        got = [s["index"][-1] / s["index"][0] for s in r["results"]]
        assert got == pytest.approx([w["A1"] * right_a + w.get("B1", 0) * right_b, right_b], abs=1e-4)


def test_backtest_leaves_out_what_has_no_price_in_the_period(monkeypatch):
    d = pd.bdate_range("2022-01-03", "2025-06-30")
    x = pd.DataFrame({"A1": 100.0, "B1": np.linspace(50, 90, len(d))}, index=d)
    x.loc["2022-06-01":, "A1"] = np.nan  # delisted
    monkeypatch.setattr(prices, "closes", lambda s, **k: x.reindex(columns=list(s)))
    r = analytics.backtest([{"name": "P", "components": [{"chain": [s], "weight": .5} for s in ("A1", "B1")]},
                            {"name": "B", "components": [{"chain": ["B1"], "weight": 1}], "is_benchmark": True}], start="2024-01-02", rolls=False)
    assert [s["name"] for s in r["results"]] == ["B"] and any("P" in w and "Periodo troppo breve" in w for w in r["warnings"])


def test_today_change_of_a_foreign_currency(monkeypatch):
    q = {"USA": {"last": 110, "prev": 100, "currency": "USD", "time": 0}, "FX": {"last": .99, "prev": .90, "currency": "EUR", "time": 0}}
    monkeypatch.setattr(prices, "_load_quotes", lambda s, *a: {k: q[k] for k in s})
    monkeypatch.setattr(prices, "_fx_symbol", lambda c: ("FX", 1) if c == "USD" else (None, 1))
    r = prices.quotes(["USA"])["USA"]
    assert 10 * (r["last_eur"] - r["prev_eur"]) == pytest.approx(189)


@pytest.mark.parametrize("bought, change, pct", [(0, 100, .1), (-1, 10, 110 / 109 - 1)])
def test_today_change_of_what_was_bought_today(cl, monkeypatch, bought, change, pct):
    held(cl, monkeypatch, [100, 100, 110], [(bought, "BUY", 10, 109)])
    now = int(DAYS[-1].timestamp())
    monkeypatch.setattr(prices, "quotes", lambda s, *a, **k: {"AAA.MI": {"last_eur": 110, "prev_eur": 100, "time": now}})
    p = cl.get("/api/portfolio").json()
    assert p["totals"]["day_change"] == pytest.approx(change) and p["positions"][0]["day_change_pct"] == pytest.approx(pct)


def test_a_bond_without_trades_today_keeps_the_day_of_its_price(monkeypatch):  # midnight in Italy is the day before in UTC
    monkeypatch.setattr(prices, "_bit_series", lambda isin, sample, *a: [] if sample == "1mm" else [("2026-12-22", 99.0), ("2026-12-23", 99.5)])
    assert dt.datetime.fromtimestamp(prices._bit_quote("IT0001")["time"], dt.timezone.utc).date().isoformat() == "2026-12-23"


def test_a_payment_that_moves_is_expected_once(cl, monkeypatch):
    held(cl, monkeypatch, [100, 100, 100], [(0, "BUY", 100, 100)])
    day = lambda n: (dt.date.today() - dt.timedelta(days=n)).isoformat()
    monkeypatch.setattr(prices, "distributions", lambda s: [(day(n), .01) for n in (364, 275, 185, 95, 5)])  # 5 in a year, but quarterly
    assert cl.get("/api/income").json()["gross"] == pytest.approx(400)


def test_irr_of_short_strong_moves():
    for end in (110, 95, 80):
        r = insights.irr([("2026-01-01", -100), ("2026-01-11", end)])
        assert (1 + r) ** (10 / 365) == pytest.approx(end / 100)
