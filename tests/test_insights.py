"""Planning and new backtest measures, with invented data and no network."""
import datetime as dt
import sqlite3

import numpy as np
import pandas as pd
import pytest
from test_exposure import files  # noqa: F401
from test_import import POS, cl, order, HEAD, position, send, xlsx  # noqa: F401

from app import analytics, db, insights, main, prices


def test_irr():
    assert insights.irr([("2020-01-01", -100), ("2021-12-31", 121)]) == pytest.approx(.1, abs=1e-4)
    assert insights.irr([("2020-01-01", -100), ("2020-12-31", -100), ("2021-12-31", 231)]) == pytest.approx(.1, abs=1e-3)
    assert insights.irr([("2020-01-01", 100)]) is None


def test_performance_irr_and_contribution(cl):
    send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order()))
    r = cl.get("/api/performance?start=2026-01-01").json()
    a, k = r["per_asset"][0], r["kpi"]
    assert k["irr_period"] > 0 and a["contribution"] == pytest.approx(a["return"])   # one holding: it is the whole
    assert a["return"] < a["gain"] / a["start_value"]                                # the new money counts too


def test_tax_and_costs(cl):
    send(cl, xlsx(POS, position(10, 100), position(10, 150, "Fondo Beta", "IE0000000026")))
    a = next(x for x in cl.get("/api/assets").json() if x["name"] == "Fondo Alfa")
    assert cl.put(f"/api/assets/{a['id']}", json={**a, "ter": .2}).status_code == 200
    t = cl.get("/api/portfolio").json()["totals"]
    assert t["tax"] == pytest.approx(200 * .26)                                      # the loss on Beta does not help
    assert t["net"] == pytest.approx(2400 - 52) and t["ter_cost"] == pytest.approx(2.4) and t["ter_missing"] == 1
    assert cl.put(f"/api/assets/{a['id']}", json={**a, "coupon": "tanto"}).status_code == 400
    assert insights.tax_rate({"asset_class": "Obbligazionario", "region": "", "isin": "IT0001"}) == .125


def test_coupons(cl, monkeypatch):
    y = dt.date.today().year
    monkeypatch.setattr(prices, "bond_info", lambda i: {"maturity": f"{y + 2}-06-15"})
    a = {"name": "Stato", "isin": "IT0000000001", "symbol": "BIT:IT0000000001", "asset_class": "Obbligazionario", "instrument": "Obbligazione",
         "price_source": "fixed", "price_mult": .01, "manual_price": 100, "coupon": f"2 fino al 15/06/{y + 1}; 4", "coupon_freq": 4}
    aid = cl.post("/api/assets", json=a).json()["id"]
    cl.post("/api/transactions", json={"asset_id": aid, "date": f"{y}-01-05", "kind": "BUY", "quantity": 1000, "price": 100})
    r = cl.get("/api/income?months=36").json()
    e = {x["date"]: x for x in r["events"] if x["kind"] == "cedola"}
    assert e[f"{y + 1}-06-15"]["gross"] == 5 and e[f"{y + 1}-09-15"]["gross"] == 10 and e[f"{y + 1}-09-15"]["net"] == 8.75
    assert r["events"][-1]["kind"] in ("cedola", "rimborso") and sum(x["kind"] == "rimborso" for x in r["events"]) == 1
    assert max(e) == f"{y + 2}-06-15" and r["gross"] == sum(x["gross"] for x in e.values())
    cl.put(f"/api/assets/{aid}", json={**a, "coupon": ""})
    assert cl.get("/api/income").json()["missing"][0]["name"] == "Stato"


def test_buy_plan():
    p = lambda r, v, px, n="": {"region": r, "value": v, "last": px, "qty": v / px, "price_mult": 1, "name": n or r, "symbol": n or r}
    pos = [p("A", 500, 10), p("B", 300, 7), p("C", 200, 50), p("Fuori", 999, 1)]
    r = insights.buy_plan(pos, {"A": 40, "B": 40, "C": 20}, 250)
    o = {x["region"]: x for x in r["orders"]}
    assert o["A"]["qty"] == 0 and all(x["qty"] == int(x["qty"]) >= 0 for x in r["orders"]) and "Fuori" not in o
    assert r["left"] >= 0 and sum(x["amount"] for x in r["orders"]) + r["left"] == pytest.approx(250)
    assert r["full"] == pytest.approx(250) and o["B"]["after"] == pytest.approx(.4, abs=.02)
    assert [x["region"] for x in insights.buy_plan(pos, {"A": 40, "B": 40, "C": 20}, 250, 100)["orders"] if x["qty"]] == ["B"]
    assert insights.buy_plan(pos, {"Z": 100}, 50)["empty"] == ["Z"]


def test_overlap(cl, files):
    send(cl, xlsx(POS, position(2, 100, "Xtrackers MSCI Europe ETF", "IE0000000026"), position(1, 100, "Pinco MSCI World ETF", "IE0000000075")))
    m = cl.get("/api/exposure/overlap").json()["matrix"]
    assert m[0][0] == pytest.approx(1) and m[0][1] == m[1][0] == pytest.approx(.2)   # only "Olanda": min(.5, .2)


def test_band_rebalancing():
    d = pd.bdate_range("2020-01-01", periods=4)
    df = pd.DataFrame({"a": [100, 102, 130, 130], "b": [100, 100, 100, 100]}, index=d, dtype=float)
    w = np.array([.5, .5])
    s, n = analytics._index_from(df, w, "B", .05, 0)
    assert n == 1 and s.iloc[-1] == pytest.approx(1.15)
    assert analytics._index_from(df, w, "B", 0, 0)[1] == 0 and analytics._index_from(df, w, "B", 0, .01)[1] == 1


def test_wealth_metrics_and_spending():
    d = pd.bdate_range("2000-01-03", "2020-12-31")
    s = pd.Series(1.05 ** ((d - d[0]).days / 365.25), index=d)
    v, k = analytics.wealth(s, 1000, 100)
    assert k["invested"] == 1000 + 100 * 251 and k["irr"] == pytest.approx(.05, abs=1e-3)
    assert analytics.wealth(s, 1000, 0, .05)[1]["final"] == pytest.approx(1000, rel=1e-3)      # growth equal to inflation
    r = analytics.rolling(s)["10"]
    assert r["swr_median"] == pytest.approx(1 / sum(1.05 ** -t for t in range(10)), abs=1e-3)  # annuity paid in advance
    assert analytics.rolling(s, inflation=.05)["10"]["swr_min"] == pytest.approx(.1, abs=1e-3)
    m = analytics.metrics(pd.Series([100, 80, 100, 120.], index=pd.to_datetime(["2020-01-01", "2020-01-11", "2020-01-21", "2020-01-31"])))
    assert m["ulcer"] == pytest.approx(.1) and m["underwater"] == 20


def test_risk_shares(monkeypatch):
    d = pd.bdate_range("2015-01-01", "2020-12-31")
    x = np.random.default_rng(1).normal(0, .01, (len(d), 2))
    df = pd.DataFrame({"A1": 100 * np.exp(np.cumsum(x[:, 0] * 3)), "B1": 100 * np.exp(np.cumsum(x[:, 1]))}, index=d)
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: df[[s for s in syms if s in df]])
    r = analytics.correlation([{"chain": ["A1"], "weight": .5, "label": "A"}, {"chain": ["B1"], "weight": .5, "label": "B"}])
    assert sum(r["risk"]) == pytest.approx(1, abs=1e-4) and r["risk"][0] > .8


def test_due_payments(cl, monkeypatch):
    t = dt.date.today()
    day = lambda n: (t - dt.timedelta(days=n)).isoformat()
    monkeypatch.setattr(prices, "distributions", lambda s: [(day(200), .02), (day(100), .02), (day(20), .02)])
    monkeypatch.setattr(prices, "closes", lambda s, adjusted=True, eur=True: pd.DataFrame({s[0]: 50.0}, index=pd.date_range(day(400), day(0))))
    a = cl.post("/api/assets", json={"name": "Fondo", "symbol": "FND.MI", "price_source": "yahoo"}).json()["id"]
    tx = lambda **k: cl.post("/api/transactions", json={"asset_id": a, "quantity": 0, "price": 0, **k}).json()
    tx(date=day(150), kind="BUY", quantity=10, price=50)
    tx(date=day(20), kind="BUY", quantity=5, price=50)            # bought on the ex-date: no right to that payment
    due = lambda: cl.get("/api/income/due").json()
    d = due()["items"]
    assert [x["key"] for x in d] == [day(100), day(20)]           # nothing was held 200 days ago
    assert d[1]["gross"] == 10 and d[1]["net"] == 7.4
    pay = {"asset_id": a, "key": day(20), "date": day(5), "net": 7.1}
    assert cl.post("/api/income/confirm", json=[{**pay, "date": day(-1)}]).status_code == 400
    assert cl.post("/api/income/confirm", json=[{**pay, "net": 0}]).status_code == 422
    # all or nothing: the second of the two is a duplicate
    assert cl.post("/api/income/confirm", json=[pay, pay]).status_code == 409 and len(due()["items"]) == 2
    assert cl.post("/api/income/confirm", json=[pay]).json() == {"added": 1}
    p = cl.get("/api/portfolio").json()
    assert p["totals"]["income"] == 7.1 and p["positions"][0]["qty"] == 15   # only the money, no purchase
    assert [x["key"] for x in due()["items"]] == [day(100)]
    cl.post("/api/income/skip", json={"asset_id": a, "key": day(100)})
    assert due() == {"items": [], "skipped": 1}
    cl.delete("/api/income/skip")
    assert len(due()["items"]) == 1
    tx(date=day(90), kind="DIV", price=7)                         # written by hand
    assert due()["items"] == []


def test_daily_backup(cl, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "p.db"))
    db.backup()
    assert not (tmp_path / "backup").exists()                     # nothing to copy yet
    db.init()
    (tmp_path / "backup").mkdir()
    for i in range(1, 13):
        (tmp_path / "backup" / f"portfolio-2020-01-{i:02d}.db").write_text("x")
    (tmp_path / "backup" / "mia-copia.db").write_text("x")
    with db.session(db.open_local()) as s:
        s.conn.execute("INSERT INTO settings VALUES ('k','v')")
    db.backup()
    names = sorted(f.name for f in (tmp_path / "backup").iterdir())
    today = f"portfolio-{dt.date.today()}.db"
    assert len(names) == 11 and "mia-copia.db" in names and names[-1] == today and "portfolio-2020-01-03.db" not in names
    c = sqlite3.connect(tmp_path / "backup" / today)
    assert c.execute("SELECT value FROM settings WHERE key='k'").fetchone()[0] == "v"
    c.close()
    (tmp_path / "p.db").write_bytes(b"rotto" * 1000)
    (tmp_path / "backup" / today).unlink()
    with pytest.raises(sqlite3.DatabaseError):
        db.backup()
    assert len(list((tmp_path / "backup").glob("portfolio-2020*.db"))) == 9 and not (tmp_path / "backup" / today).exists()


def test_rolling_growth_over_every_start():
    d = pd.bdate_range("2000-01-03", "2020-12-31")
    s = pd.Series(1.05 ** ((d - d[0]).days / 365.25), index=d)
    r = analytics.rolling(s, initial=1000)["10"]
    assert r["n"] == (d <= "2010-12-31").sum()                       # one start on each trading day that leaves 10 years
    assert len(r["growth"]["mean"]) == 121 and r["growth"]["mean"][0] == 1000
    assert r["growth"]["mean"][-1] == pytest.approx(1000 * 1.05 ** 10, rel=1e-3)
    # half of the starts double at once, half stay flat: the mean and the typical case are not the same thing
    x = pd.Series(np.where(d < "2010-01-01", 1.0, 2.0), index=d)
    g = analytics.rolling(x, initial=100)["10"]
    k = g["n"]
    up = sum(analytics.month_steps(d)[:k, 120] >= (d < "2010-01-01").sum())
    assert g["growth"]["mean"][-1] == pytest.approx(100 * (1 + (up - (d[:k] >= "2010-01-01").sum()) / k), abs=.01)
    m = analytics.rolling(pd.Series(1.0, index=d), initial=100, monthly=10)["1"]["growth"]
    assert m["mean"][-1] == m["p10"][-1] == pytest.approx(220)       # 100 + 12 deposits, as in `wealth`
    assert analytics.rolling(s[:300]) == {}


def test_personal_pages_follow_the_backup(cl):
    assert cl.get("/api/settings").json()["pages"] == []
    data = cl.get("/api/export").json()
    data["settings"].append({"key": "pages", "value": '[{"id": "prova", "title": "Prova", "cards": []}]'})
    assert cl.post("/api/restore", json=data).status_code == 200
    assert cl.get("/api/settings").json()["pages"][0]["id"] == "prova"


@pytest.mark.parametrize("key, value", [("pages", "{rotto"), ("pages", '[{"id": "x"}]'), ("strategies", "{rotto")])
def test_damaged_backup_is_refused_and_changes_nothing(cl, key, value):
    data = cl.get("/api/export").json()
    before = cl.get("/api/settings").json()
    data["settings"] = [{"key": key, "value": value}]
    assert cl.post("/api/restore", json=data).status_code == 400
    assert cl.get("/api/settings").json() == before


def test_requests_have_a_size_limit(cl):
    assert cl.post("/api/restore", content=b"x" * (main.MAX_BODY + 1)).status_code == 413
    assert cl.post("/api/restore", content=iter([b"{}"])).status_code == 413  # no declared size
    assert cl.post("/api/montecarlo", json={"years": 1e6}).status_code == 422
