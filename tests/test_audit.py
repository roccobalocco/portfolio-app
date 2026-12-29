"""Wrong amounts that gave no sign: imports, exchange rates, sales and what the pages say of them. Invented data, no network."""
import datetime as dt

import pandas as pd
import pytest
from test_import import HEAD, POS, cl, order, position, send, txs, xlsx  # noqa: F401

from app import analytics, db, insights, prices, readers

SHARE, BOND = "IT0000000018", "IT0000000026"  # both start as government bonds do


@pytest.fixture(autouse=True)
def no_lists(monkeypatch):
    monkeypatch.setattr(prices, "bond_list", lambda: [{"isin": BOND, "desc": "BTP 3%", "maturity": "2031-06-15", "price": 99.0, "kind": "Fisso"}])
    monkeypatch.setattr(prices, "resolve", lambda q, strict=False: [])


def row(isin, instrument, q=100, avg=13.0, px=14.0, **other):
    r = position(q, avg, "Prova " + isin[-2:], isin, px)
    r[2], r[4] = "", instrument
    for i, v in other.items():
        r[POS.index(i)] = v
    return r


def orders(cl, *rows, head="Titolo;ISIN;Segno;Quantità;Prezzo;Data", ok=True, **form):
    r = cl.post("/api/import", files=[("files", ("o.csv", "\n".join([head, *rows]).encode()))], data={"date": "2026-12-21", "opening": "2026-01-01", "preview": "false", **form})
    assert (r.status_code == 200) == ok, r.text
    return r.json()


def total(cl):
    return cl.get("/api/portfolio").json()["totals"]


# ------------------------------------------------------------------ bonds and shares
@pytest.mark.parametrize("instrument, isin, mult", [
    ("Azione", SHARE, 1), ("Azioni", SHARE, 1), ("ETF Obbligazionario", "IE0000000018", 1), ("Fondo obbligazionario", SHARE, 1),
    ("Obbligazione", SHARE, .01), ("Titoli di Stato", BOND, .01), ("", BOND, .01), ("", SHARE, .01), ("ETF", "IE0000000018", 1)])
def test_only_bonds_are_quoted_in_percent(cl, instrument, isin, mult):
    send(cl, xlsx(POS, row(isin, instrument)))
    assert cl.get("/api/assets").json()[0]["price_mult"] == mult


def test_a_share_without_its_kind_is_found_by_its_quote(cl, monkeypatch):
    monkeypatch.setattr(prices, "resolve", lambda q, strict=False: [{"symbol": "PROVA.MI"}])
    send(cl, xlsx(POS, row(SHARE, "")))
    a = cl.get("/api/assets").json()[0]
    assert a["price_mult"] == 1 and a["symbol"] == "PROVA.MI" and total(cl)["cost"] == pytest.approx(1300)


@pytest.mark.parametrize("name, isin", [("Stato 2031", BOND), ("Stato lontano", SHARE), ("BTP 15/06/2031", "")])
def test_a_bond_created_by_its_order(cl, name, isin):
    orders(cl, f"{name};{isin};Acquisto;10000;99,5;15/12/2026", mapping=f'{{"{name}":"new"}}')
    a = cl.get("/api/assets").json()[0]
    assert (a["price_mult"], a["asset_class"], a["instrument"], a["symbol"]) == (.01, "Obbligazionario", "Obbligazione", "BIT:" + BOND if isin == BOND else "")
    assert total(cl)["cost"] == pytest.approx(9950)


# ------------------------------------------------------------------ statements
def test_two_rows_of_one_security_are_added(cl):
    r = send(cl, xlsx(POS, position(10, 100), position(5, 130)))
    assert total(cl)["cost"] == pytest.approx(1650) and txs(cl)[0][2] == 15 and "sommati" in str(r["actions"])


def test_the_same_row_twice_counts_once(cl):
    r = send(cl, xlsx(POS, position(10, 100), position(10, 100)))
    assert txs(cl)[0][2] == 10 and "una volta" in str(r["actions"])


# ------------------------------------------------------------------ currencies
def dollars(monkeypatch, rate=.5):
    def fetch(s, start):
        if s.endswith("=X"):
            return ([(s, "2026-12-14", rate, rate), (s, "2026-12-21", rate, rate)] if rate else []), "EUR"
        return [(s, "2026-12-14", 1000.0, 1000.0)], "GBp"
    monkeypatch.setattr(prices, "_fetch_one", fetch)
    prices._hist_failed.clear()
    with db.cache() as c:
        c.execute("DELETE FROM price_cache")
        c.execute("DELETE FROM cache_meta")


def test_without_the_exchange_rate_there_is_no_price(cl, monkeypatch):
    dollars(monkeypatch, None)
    assert prices.closes(["LONDRA.L"], adjusted=False)["LONDRA.L"].isna().all()
    assert "GBPEUR=X" in prices._hist_failed  # asked again in a minute, not in three hours
    monkeypatch.setattr(prices, "_quote_one", lambda s: None if s.endswith("=X") else {"symbol": s, "last": 1000.0, "prev": 1000.0, "currency": "GBp", "time": 0})
    assert prices.quotes(["LONDRA.L"])["LONDRA.L"].get("last_eur") is None
    dollars(monkeypatch)
    assert prices.closes(["LONDRA.L"], adjusted=False)["LONDRA.L"].dropna().tolist() == [5.0]


def test_orders_in_another_currency(cl, monkeypatch):
    head, r = "Titolo;ISIN;Segno;Quantità;Prezzo;Data;Valuta", "Fondo;;Acquisto;10;100;18/12/2026;"
    dollars(monkeypatch)
    out = orders(cl, r + "USD", head=head, mapping='{"Fondo":"new"}')["orders"][0]
    assert out["price"] == 50 and "USD" in out["why"] and total(cl)["cost"] == 500
    assert orders(cl, r + "USD", head=head)["orders"][0]["state"] == "dup"
    assert orders(cl, "Fondo;;Acquisto;1;100;18/12/2026;18/12/2026", head=head)["orders"][0]["price"] == 100  # the value date has the same name
    dollars(monkeypatch, None)
    assert orders(cl, "Fondo;;Acquisto;2;100;18/12/2026;USD", head=head)["orders"][0]["state"] == "skip"


def test_statement_in_another_currency(cl, monkeypatch):
    dollars(monkeypatch)
    r = row("US0000000018", "Azione", 10, 100, 100.5, Valuta="USD", **{"Valore di carico": ""})
    assert "USD" in str(send(cl, xlsx(POS, r))["actions"])
    assert total(cl)["cost"] == pytest.approx(500) and total(cl)["value"] == pytest.approx(502.5)


@pytest.mark.parametrize("title", ["Commissioni (EUR)", "Commissioni (€)", "Spese", "Commissioni e spese", "Comm.", "Fee"])
def test_names_of_the_fees(title):
    rows = readers.text_rows(f"Titolo;Segno;Quantità;Prezzo;Data;{title}\nFondo;Acquisto;1;10;18/12/2026;2,5")
    assert readers.extract(rows)[0][0]["fees"] == 2.5


# ------------------------------------------------------------------ orders
@pytest.mark.parametrize("status, column, used", [
    ("Annullato", "Quantità", False), ("Revocato", "Quantità", False), ("Inserito", "Quantità", False), ("Non eseguito", "Quantità", False),
    ("Eseguito", "Quantità", True), ("Parzialmente eseguito", "Quantità", True), ("Parz. eseguito", "Quantità", True), ("", "Quantità", True), ("-", "Quantità", True),
    ("Revocato", "Q.tà eseguita", True)])  # part of it was executed before
def test_status_of_an_order(status, column, used):
    rows = readers.text_rows(f"Titolo;Stato;Segno;{column};Prezzo;Data\nFondo;{status};Acquisto;5;10;18/12/2026")
    assert ("skip" not in readers.extract(rows)[0][0]) == used


def test_one_order_in_files_with_more_or_less_of_its_time(cl):
    m = '{"Fondo":"new"}'
    states = lambda *times, **k: [o["state"] for o in orders(cl, *(f"Fondo;;Acquisto;2;110;15/12/2026 {t}".strip() for t in times), **k)["orders"]]
    assert states("09:23:31", mapping=m) == ["new"]
    assert states("09:23") == ["dup"] and states("") == ["dup"] and states("09:23:31") == ["dup"]
    assert states("11:00:00") == ["new"]             # another time is another order
    assert states("", "") == ["dup", "dup"]          # the two of that day
    assert states("", "", "") == ["dup", "dup", "new"]
    assert len(txs(cl)) == 3


def test_an_id_written_by_others_does_not_stop_the_import(cl):
    orders(cl, "Fondo;;Acquisto;2;110;15/12/2026", mapping='{"Fondo":"new"}')
    data = cl.get("/api/export").json()
    data["transactions"][0]["ext_id"] = "mio"
    assert cl.post("/api/restore", json=data).status_code == 200
    assert orders(cl, "Fondo;;Acquisto;3;110;15/12/2026")["orders"][0]["state"] == "new"


def test_identical_orders_of_one_day_stay_two(cl):
    r = "Fondo;;Acquisto;2;110;15/12/2026"
    assert [o["state"] for o in orders(cl, r, r, mapping='{"Fondo":"new"}')["orders"]] == ["new", "new"]
    assert [o["state"] for o in orders(cl, r, r, r)["orders"]] == ["dup", "dup", "new"]


# ------------------------------------------------------------------ sales
def test_a_sale_written_before_the_purchase_of_the_same_day(cl):
    orders(cl, "Fondo;;Vendita;10;101;15/12/2026", "Fondo;;Acquisto;10;100;15/12/2026", mapping='{"Fondo":"new"}')
    p = cl.get("/api/portfolio").json()["positions"][0]
    assert p["qty"] == 0 and p["realized"] == pytest.approx(10)


def test_selling_all_and_buying_again_keeps_its_order(cl):
    orders(cl, "Fondo;;Acquisto;10;100;14/12/2026", "Fondo;;Vendita;10;110;15/12/2026", "Fondo;;Acquisto;10;120;15/12/2026", mapping='{"Fondo":"new"}')
    p = cl.get("/api/portfolio").json()["positions"][0]
    assert (p["qty"], p["cost"], p["realized"]) == (10, pytest.approx(1200), pytest.approx(100))


@pytest.mark.parametrize("held, avg", [(0, 0), (10, 100), (3, 100)])
def test_opening_balance_with_sale_and_purchase_in_one_day(cl, held, avg):
    a = cl.post("/api/assets", json={"name": "Fondo Alfa", "isin": "IE0000000018", "price_source": "manual", "manual_price": 100}).json()["id"]
    if held:
        send(cl, xlsx(POS, position(held, avg)))
    else:
        db_row = xlsx(POS, position(1, 100), position(-1, 100))  # nothing left at the end
        send(cl, db_row)
    send(cl, xlsx(HEAD, order(side="Vendita", q=5, p=101, t="15/12/2026"), order(q=5, p=100, t="15/12/2026")))
    p = next(x for x in cl.get("/api/portfolio").json()["positions"] if x["id"] == a)
    assert p["qty"] == pytest.approx(held) and p["cost"] == pytest.approx(held * avg)


def test_more_sold_than_held(cl, monkeypatch):
    a = cl.post("/api/assets", json={"name": "Fondo", "price_source": "fixed", "manual_price": 100}).json()["id"]
    day = lambda n: str((pd.Timestamp.today().normalize() - pd.offsets.BDay(n)).date())
    tx = lambda n, kind, q: cl.post("/api/transactions", json={"asset_id": a, "date": day(n), "kind": kind, "quantity": q, "price": 100})
    assert tx(9, "BUY", 10).status_code == 200
    assert tx(8, "SELL", 15).status_code == 400 and len(txs(cl)) == 1  # refused, and nothing is left behind
    sold = tx(8, "SELL", 10).json()
    assert cl.put(f"/api/transactions/{sold['id']}", json={**sold, "quantity": 11}).status_code == 400
    d = lambda n: dt.date.fromisoformat(day(n)).strftime("%d/%m/%Y")
    r = orders(cl, f"Fondo;;Vendita;5;100;{d(7)}", f"Fondo;;Acquisto;10;100;{d(6)}")
    assert "manca un acquisto" in str(r["actions"])
    k = cl.get("/api/performance").json()["kpi"]
    assert total(cl)["value"] == k["end_value"] == 1000 and k["twr"] == pytest.approx(0)


# ------------------------------------------------------------------ what the pages say
def test_an_old_manual_price_did_not_move_today(cl):
    a = cl.post("/api/assets", json={"name": "Fondo", "price_source": "manual", "manual_price": 100}).json()["id"]
    cl.post("/api/transactions", json={"asset_id": a, "date": "2026-01-05", "kind": "BUY", "quantity": 10, "price": 100})
    for day, p in (("2026-01-05", 100), ("2026-06-01", 120)):
        cl.post(f"/api/assets/{a}/price", json={"date": day, "price": p})
    assert total(cl)["day_change"] == 0 and total(cl)["value"] == 1200
    cl.post(f"/api/assets/{a}/price", json={"date": analytics.today(), "price": 125})
    assert total(cl)["day_change"] == pytest.approx(50)


def test_a_bond_called_etf_still_pays(cl):
    y = dt.date.today().year
    a = cl.post("/api/assets", json={"name": "Stato", "isin": BOND, "asset_class": "Obbligazionario", "instrument": "ETF", "price_source": "fixed", "manual_price": 100,
                                     "price_mult": .01, "coupon": "3"}).json()["id"]
    cl.post("/api/transactions", json={"asset_id": a, "date": f"{y}-01-05", "kind": "BUY", "quantity": 10000, "price": 100})
    assert [e["gross"] for e in cl.get("/api/income?months=12").json()["events"]] == [150, 150]


# ------------------------------------------------------------------ files, tickers and orders that come back
def test_a_ticker_without_its_market_is_not_searched_in_milan(monkeypatch):
    known = {"G.MI", "G", "ETF1.MI", "ETF1.DE"}
    monkeypatch.setattr(prices, "_load_quote", lambda s, force=False: {"symbol": s, "currency": "EUR" if "." in s else "USD"} if s in known else None)
    monkeypatch.setattr(prices, "resolve", lambda q, strict=False: [{"symbol": "G"}] if q == "BMG3922B1072" else [])
    from app import importer
    assert importer.guess_symbol("BMG3922B1072", "G", "NYSE") == importer.guess_symbol("BMG3922B1072", "G") == "G"
    assert importer.guess_symbol("IE0000000018", "ETF1", "AFF") == "ETF1.MI" and importer.guess_symbol("IE0000000018", "ETF1", "XETRA") == "ETF1.DE"
    assert importer.guess_symbol("IE0000000018", "ETF1.MI") == "ETF1.MI" and importer.guess_symbol("IE0000000018", "ETF1") == ""


def test_a_wrong_size_written_in_the_excel_loses_nothing():
    import io
    import zipfile
    data, out = xlsx(HEAD, *(order(q=i) for i in range(1, 6))), io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as a, zipfile.ZipFile(out, "w") as b:
        for n in a.namelist():
            x = a.read(n)
            if n.endswith("sheet1.xml"):
                assert b'<dimension ref="A1:I6"' in x
                x = x.replace(b'<dimension ref="A1:I6"', b'<dimension ref="A1:I3"')
            b.writestr(n, x)
    assert [o["qty"] for o in readers.read_file("a.xlsx", out.getvalue())[0]] == [1, 2, 3, 4, 5]


def test_a_long_pdf_is_refused_whole(monkeypatch):
    import contextlib
    from types import SimpleNamespace

    import pdfplumber
    monkeypatch.setattr(pdfplumber, "open", lambda f: contextlib.nullcontext(SimpleNamespace(pages=[None] * 61)))
    with pytest.raises(readers.ReadError, match="60 pagine"):
        readers.read_file("a.pdf", b"%PDF")


def test_an_order_executed_in_part_and_then_whole(cl):
    m, part, whole = '{"Fondo":"new"}', "Fondo;;Acquisto;50;110;15/12/2026 09:23:31", "Fondo;;Acquisto;100;110,5;15/12/2026 09:23:31"
    state = lambda *r, **k: [(o["state"], o["why"]) for o in orders(cl, *r, **k)["orders"]]
    state(part, mapping=m)
    assert "completa" in state(whole)[0][1] and [(t[2], t[3]) for t in txs(cl)] == [(100, 110.5)]
    assert [s for s, _ in state(part) + state(whole)] == ["dup", "dup"] and len(txs(cl)) == 1


def test_two_orders_of_one_moment_in_one_file_are_two(cl):
    a, b = "Fondo;;Acquisto;50;110;15/12/2026 09:23:31", "Fondo;;Acquisto;100;110;15/12/2026 09:23:31"
    assert [o["state"] for o in orders(cl, a, b, mapping='{"Fondo":"new"}')["orders"]] == ["new", "new"]
    assert [o["state"] for o in orders(cl, a, b)["orders"]] == ["dup", "dup"] and len(txs(cl)) == 2


def test_a_part_corrected_by_hand_is_not_overwritten(cl):
    orders(cl, "Fondo;;Acquisto;50;110;15/12/2026 09:23:31", mapping='{"Fondo":"new"}')
    t = cl.get("/api/transactions").json()[0]
    cl.put(f"/api/transactions/{t['id']}", json={**t, "quantity": 60})
    orders(cl, "Fondo;;Acquisto;100;110;15/12/2026 09:23:31")
    assert sorted(x[2] for x in txs(cl)) == [60, 100]


# ------------------------------------------------------------------ plan, labels, months
def test_the_plan_counts_what_has_target_zero():
    p = lambda r, v: {"region": r, "value": v, "last": 10, "qty": v / 10, "price_mult": 1, "name": r, "symbol": r}
    r = insights.buy_plan([p("A", 500), p("B", 500), p("C", 1000), p("Fuori", 999)], {"A": 50, "B": 50, "C": 0}, 100)
    o = {x["region"]: x for x in r["orders"]}
    assert set(o) == {"A", "B"} and o["A"]["before"] == .25 and o["A"]["after"] == pytest.approx(550 / 2100) and r["full"] is None


@pytest.mark.parametrize("cash, qty, left", [(537, 0, 537), (2537, 2000, 537)])
def test_government_bonds_are_bought_by_the_thousand(cash, qty, left):
    b = {"region": "Italia", "value": 5000, "last": 100, "qty": 5000, "price_mult": .01, "name": "Stato", "symbol": "BIT:X"}
    r = insights.buy_plan([b], {"Italia": 100}, cash)
    assert (r["orders"][0]["qty"], r["left"]) == (qty, left)


def test_two_securities_with_one_name_stay_two(cl):
    for _ in range(3):
        a = cl.post("/api/assets", json={"name": "Uguale", "price_source": "fixed", "manual_price": 100}).json()["id"]
        cl.post("/api/transactions", json={"asset_id": a, "date": "2026-01-05", "kind": "BUY", "quantity": 1, "price": 100})
    assert [c["label"] for c in cl.get("/api/components").json()] == ["Uguale", "Uguale (2)", "Uguale (3)"]


def test_the_current_month_is_not_a_whole_one(monkeypatch):
    days = pd.bdate_range("2024-10-31", "2026-12-02")
    growth = pd.Series(1.1 ** ((days - days[0]).days / 365.25), index=days)
    monkeypatch.setattr(analytics, "backtest", lambda *a, **k: {"series": growth, "start": "2024-10-31", "history": {}})
    r = analytics.montecarlo([], years=1, n=10, seed=1)
    assert r["hist_cagr"] == pytest.approx(.1, abs=.001) and r["history_months"] == 25
