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
