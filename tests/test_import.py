"""Import and opening balance, with invented data and no network."""
import io
import json
import re

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import db, exposure, lang, main, prices, readers

HEAD = ["Titolo", "Stato", "Segno", "Q.tà immessa", "Q.tà eseguita", "P.zo immesso", "P.zo medio", "Mercato", "Data e ora"]
POS = ["Titolo", "ISIN", "Simbolo", "Mercato", "Strumento", "Valuta", "Quantità", "P.zo medio di carico",
       "Cambio di carico", "Valore di carico", "P.zo di mercato", "Cambio di mercato", "Valore di mercato €", "Var%",
       "Var €", "Var in valuta", "Rateo"]


def order(name="Fondo Alfa", side="Acquisto", q=2, p=110.0, t="15/12/2026 09:23:31", st="Eseguito"):
    return [name, st, side, q, q if st == "Eseguito" else 0, "MKT", p, "AFF", t]


def position(q, avg, name="Fondo Alfa", isin="IE0000000018", px=120.0):
    return [name, isin, "ALFA.MI", "AFF", "ETF", "EUR", q, avg, 1, q * avg, px, 1, q * px, 0, 0, 0, 0]


def xlsx(*rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


@pytest.fixture
def cl(monkeypatch):
    monkeypatch.setattr(prices, "_quote_one", lambda s: {"symbol": s, "last": 120.0, "prev": 119.0, "currency": "EUR", "time": 0})
    monkeypatch.setattr(prices, "_fetch_one", lambda s, st: ([(s, "2025-12-31", 100.0, 100.0), (s, "2026-12-14", 120.0, 120.0)], "EUR"))
    prices._quotes.clear()
    c = db.open_local()
    db.load(c, {})
    c.commit()
    c.close()
    return TestClient(main.app, base_url="http://127.0.0.1")


def send(cl, *files, ok=True, **form):
    r = cl.post("/api/import", files=[("files", (f"f{i}.xlsx", f)) for i, f in enumerate(files)],
                data={"date": "2026-12-21", "opening": "2026-01-01", "preview": "false", **form})
    assert (r.status_code == 200) == ok, r.text
    return r.json()


def txs(cl):
    return sorted((t["date"], t["kind"], t["quantity"], round(t["price"], 4), t["source"]) for t in cl.get("/api/transactions").json())


def test_opening_is_statement_minus_orders(cl):
    send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order()))
    # 10 @ 100 - 2 @ 110 = 8 @ 97.5
    assert txs(cl) == [("2026-01-01", "BUY", 8, 97.5, "opening"), ("2026-12-15", "BUY", 2, 110, "")]
    p = cl.get("/api/portfolio").json()["totals"]
    assert p["cost"] == pytest.approx(1000) and p["value"] == pytest.approx(1200)


def test_same_result_in_any_order_and_no_duplicates(cl):
    send(cl, xlsx(POS, position(10, 100)))
    send(cl, xlsx(HEAD, order()))
    a = txs(cl)
    again = send(cl, xlsx(HEAD, order(), order(t="01/11/2026 10:00:00", q=3, p=90)))
    assert [o["state"] for o in again["orders"]] == ["new", "dup"]
    assert a[0][2] == 8 and txs(cl)[0][:4] == ("2026-01-01", "BUY", 5, 102)
    assert cl.get("/api/portfolio").json()["totals"]["cost"] == pytest.approx(1000)


def test_identical_orders_in_one_file_are_both_kept(cl):
    send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order(), order()))
    assert len(txs(cl)) == 3 and txs(cl)[0][2] == 6


def test_preview_changes_nothing(cl):
    r = send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order()), preview="true")
    assert r["orders"][0]["state"] == "new" and r["derived"]
    assert txs(cl) == [] and cl.get("/api/assets").json() == []


def test_sale_goes_back_into_opening(cl):
    send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order(side="Vendita", q=5, p=130)))
    assert txs(cl)[0] == ("2026-01-01", "BUY", 15, 100, "opening")
    assert cl.get("/api/portfolio").json()["totals"]["realized"] == pytest.approx(150)


def test_later_statement_adds_adjustment_that_orders_replace(cl):
    send(cl, xlsx(POS, position(10, 100)))
    send(cl, xlsx(POS, position(12, 102)), date="2027-01-20")
    assert txs(cl)[-1] == ("2027-01-20", "BUY", 2, 112, "adjust")
    send(cl, xlsx(HEAD, order(t="10/01/2027 10:00:00", p=112)))
    assert [t[4] for t in txs(cl)] == ["opening", ""]


def test_not_executed_unknown_and_before_start(cl):
    r = send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order(st="Revocato"), order(name="Fondo Beta"), order(t="10/12/2025 09:00:00")))
    assert sorted(o["state"] for o in r["orders"]) == ["skip", "skip", "unmatched"]
    r = send(cl, xlsx(HEAD, order(name="Fondo Beta")), mapping='{"Fondo Beta":"new"}')
    assert r["orders"][0]["state"] == "new"


def test_impossible_history_is_refused_whole(cl):
    send(cl, xlsx(POS, position(1, 100)))
    r = send(cl, xlsx(HEAD, order(q=5)), ok=False)
    assert "Fondo Alfa" in r["detail"]
    assert txs(cl) == [("2026-01-01", "BUY", 1, 100, "opening")]


def test_manual_entry_shrinks_opening_and_edit_detaches(cl):
    send(cl, xlsx(POS, position(10, 100)))
    aid = cl.get("/api/assets").json()[0]["id"]
    body = {"asset_id": aid, "date": "2026-12-15", "kind": "BUY", "quantity": 2, "price": 110}
    assert cl.post("/api/transactions", json=body).status_code == 200
    assert txs(cl)[0][2] == 8
    assert send(cl, xlsx(HEAD, order()))["orders"][0]["state"] == "dup"
    o = next(t for t in cl.get("/api/transactions").json() if t["source"] == "opening")
    cl.put(f"/api/transactions/{o['id']}", json={**body, "date": "2026-02-01", "quantity": 20})
    assert txs(cl) == [("2026-02-01", "BUY", 20, 110, ""), ("2026-12-15", "BUY", 2, 110, "")]
    assert cl.post("/api/transactions", json={**body, "quantity": 0}).status_code == 400


def test_return_starts_from_market_value(cl):
    send(cl, xlsx(POS, position(10, 50)))
    k = cl.get("/api/performance?start=2026-01-01").json()
    assert k["kpi"]["start_value"] == pytest.approx(1000)       # 10 x 100, not the 500 paid
    assert k["kpi"]["gain"] == pytest.approx(200) and k["kpi"]["twr"] == pytest.approx(0.2)
    assert k["kpi"]["flows"] == pytest.approx(0) and k["series"]["invested"][0] == 500
    assert k["yearly"][0]["gain"] == pytest.approx(200)


def test_without_live_quote_uses_last_close_not_cost(cl, monkeypatch):
    send(cl, xlsx(POS, position(10, 50)))
    monkeypatch.setattr(prices, "_quote_one", lambda s: None)
    prices._quotes.clear()
    assert cl.get("/api/portfolio").json()["totals"]["value"] == pytest.approx(1200)


def test_fixed_price_ignores_market_and_statements(cl):
    send(cl, xlsx(POS, position(10, 100)))
    a = cl.get("/api/assets").json()[0]
    assert cl.put(f"/api/assets/{a['id']}", json={**a, "price_source": "fixed"}).status_code == 400
    assert cl.put(f"/api/assets/{a['id']}", json={**a, "price_source": "fixed", "manual_price": 100}).status_code == 200
    send(cl, xlsx(POS, position(10, 100, px=80)))
    t = cl.get("/api/portfolio").json()["totals"]
    assert t["value"] == 1000 and t["day_change"] == 0
    k = cl.get("/api/performance?start=2026-01-01").json()["kpi"]
    assert k["end_value"] == 1000 and k["twr"] == pytest.approx(0)


def test_strategies(cl):
    a = {"name": "Mia", "targets": {"Nord": 60, "Sud": 40}}
    assert cl.put("/api/strategies", json=[{**a, "targets": {"Nord": 60, "Sud": 30}}]).status_code == 400
    assert cl.put("/api/strategies", json=[a, {**a, "name": "mia "}]).status_code == 400
    assert cl.put("/api/strategies", json=[{**a, "name": "Attuale"}]).status_code == 400
    two = [a, {**a, "name": "Mia (copia)"}]
    assert cl.put("/api/strategies", json=two).json() == two
    assert cl.get("/api/settings").json()["strategies"] == two
    not_owned = {**a, "proxies": {"Nord": ["AAA.MI", "BBB"], "Tolta": ["CCC"]}}  # ETFs only to compare: no asset, no transaction
    assert cl.put("/api/strategies", json=[not_owned]).json() == [{**a, "proxies": {"Nord": ["AAA.MI", "BBB"]}}]
    assert cl.get("/api/assets").json() == []
    assert cl.put("/api/strategies", json=[{**a, "proxies": {"Nord": ["../x"]}}]).status_code == 400


def test_old_targets_become_a_strategy(cl):
    c = db.open_local()
    c.execute("INSERT INTO settings(key,value) VALUES ('targets','{\"Nord\": 100}')")
    c.commit()
    c.close()
    assert cl.get("/api/settings").json()["strategies"] == [{"name": "Desiderata", "targets": {"Nord": 100}}]


def test_backup_round_trip(cl):
    send(cl, xlsx(POS, position(10, 100)), xlsx(HEAD, order()))
    a, b = txs(cl), cl.get("/api/export").json()
    b["assets"][0]["x) --"] = 1  # unknown columns are ignored
    assert cl.post("/api/restore", json=b).status_code == 200 and txs(cl) == a
    assert cl.post("/api/restore", json={"foo": 1}).status_code == 400


def test_local_mode_only_from_this_computer(cl):
    assert cl.get("/api/assets", headers={"host": "example.onrender.com"}).status_code == 403
    assert cl.post("/api/import", headers={"origin": "https://evil.example"}).status_code == 403


@pytest.mark.parametrize("s,v", [("1.234,56", 1234.56), ("1,234.56", 1234.56), ("119,32", 119.32), ("119.32", 119.32), ("1.000", 1000), ("0.125", .125), (5.0, 5), ("MKT", None),
                                 ("1 234,56", 1234.56), ("1\u00a0234.56", 1234.56), ("1'234.56", 1234.56), ("1’234’567", 1234567), ("€ 1.234.567,8", 1234567.8), ("-12,5 %", -12.5), ("−3", -3), ("1234.567", 1234.567),
                                 ("1 234,567", 1234.567), ("1.5e-05", 1.5e-05), ("12,500", 12.5), ("0", 0), ("12,5x", None), ("1.23,4", None), ("10 20", None), ("1,2,3", None), ("nan", None), ("", None), (None, None)])
def test_numbers(s, v):
    assert readers.num(s) == v


# ------------------------------------------------------------------ "." and "," in the same kind of file
CSV = "Titolo;Segno;Quantità;Prezzo;Commissioni;Data"
ROW = "Fondo Alfa;Acquisto;{};{};{};15/12/2026"


def lines(*rows, head=CSV):
    return "\n".join([head, *(ROW.format(*r) for r in rows)]).encode()


@pytest.mark.parametrize("other,want", [("1,234.56", 12500), ("119,32", 12.5), ("7.5", 12500), ("0,125", 12.5), ("1.234.567", 12.5)])
def test_the_other_numbers_say_which_is_the_decimal(other, want):
    for f in (lines(("1", "12,500", ""), ("1", other, "")), lines(("1", other, ""), ("1", "12,500", "")),
              xlsx(["Titolo", "Segno", "Quantità", "Prezzo", "Commissioni", "Data"], ["Fondo Alfa", "Acquisto", 1, "12,500", 0, "15/12/2026"], ["Fondo Alfa", "Acquisto", 1, other, 0, "15/12/2026"])):
        o = readers.read_file("a", f)[0]
        assert want in {x["price"] for x in o} and not [x for x in o if "warn" in x or "skip" in x]


def test_only_another_column_says_which_is_the_decimal(cl):
    """Imported, but it says how it was read. Following the advice changes the other numbers of that column too, and they are right."""
    for other, sign, qty, wrong, fixed in (("119,32", ",", [1125, 1234], "1.1250", [1.125, 1.234]), ("119.32", ".", [1.125, 1.234], "1125,00", [1125, 1234])):
        o = readers.read_file("a", lines(("1.125", other, ""), ("1.234", other, "")))[0]
        assert [x["qty"] for x in o] == qty and "skip" not in o[0] and "skip" not in o[1]
        used = "1125,00" if sign == "," else "1.1250"
        assert o[0]["warn"] == f'a, riga 2, colonna "Quantità": "1.125" letto come {used}, perché gli altri numeri del file usano "{sign}" per i decimali. Se non è giusto, scrivi {wrong} nel file e caricalo di nuovo'
        o = readers.read_file("a", lines((wrong, other, ""), ("1.234", other, "")))[0]
        assert [x["qty"] for x in o] == fixed and not [x for x in o if "warn" in x or "skip" in x]
    send(cl, xlsx(POS, position(9000, 100)))
    o = send(cl, lines(("1.125", "119,32", "")), preview="true")["orders"][0]
    assert o["state"] == "new" and "letto come 1125,00" in o["why"]


@pytest.mark.parametrize("code", lang.LANGS)
@pytest.mark.parametrize("first,second,values", [("1.125", "1.234", [1.125, 1.234]), ("1,125", "1,234", [1125, 1234])])
def test_following_the_advice_is_right_for_the_other_rows(code, first, second, values):
    token = lang.current.set(code)
    try:
        warn = readers.read_file("a", lines(("1", first, ""), ("1", second, "")))[0][0]["warn"]
        advice = max(re.findall(r"1[.,]?125[.,]?0+", warn), key=warn.rfind)  # the last number is the one to write
        assert warn.count(advice) == 2
        o = readers.read_file("a", lines(("1", advice, ""), ("1", second, "")))[0]
        assert [x["price"] for x in o] == values and not [x for x in o if "warn" in x or "skip" in x]
        used = min(re.findall(r"1[.,]?125[.,]?0+", warn), key=warn.find)  # writing what was read confirms it
        o = readers.read_file("a", lines(("1", used, ""), ("1", second, "")))[0]
        assert [round(x["price"], 3) for x in o] == [1125, 1234] if values[0] < 2 else [1.125, 1.234] and not [x for x in o if "warn" in x]
    finally:
        lang.current.reset(token)


@pytest.mark.parametrize("extra", ["Totale;;10.30;;;", "Totale;;;10.30;;", "Fondo Beta;Acquisto;0;10.30;;15/12/2026", "Fondo Beta;Acquisto;1x;10.30;;15/12/2026"])
def test_only_real_orders_say_which_is_the_decimal(extra):
    o = readers.read_file("a", lines(("12,500", "7", "")) + f"\n{extra}".encode())[0]
    assert o[0]["qty"] == 12.5 and "può essere 12,5 o 12500.00" in o[0]["warn"]


def test_rows_before_the_header_say_nothing_about_decimals():
    before = b"Fondo Alfa;IE0000000018;A;AFF;ETF;EUR;10.30;10.30;1;1;1\n"
    o = readers.read_file("a", before + lines(("1", "12,500", "")))[0]
    assert o[0]["price"] == 12.5 and "può essere" in o[0]["warn"]


@pytest.mark.parametrize("text,used,read,shown", [("12,500", 12.5, "12,5", "12500.00"), ("1.234", 1234, "1234,00", "1.2340")])
def test_ambiguous_number_alone_gives_both_readings(cl, text, used, read, shown):
    send(cl, xlsx(POS, position(9000, 1000)))
    r = send(cl, lines(("1", text, "")), preview="true", date="2027-01-01")
    o = r["orders"][0]
    assert o["state"] == "new" and o["price"] == used
    assert o["why"] == f'f0.xlsx, riga 2, colonna "Prezzo": "{text}" può essere {read} o {shown}. Ho letto {read}: se non è giusto, scrivi {shown} nel file e caricalo di nuovo'
    assert readers.num(shown) != used and len(readers.readings(shown)) == 1  # the advice is not ambiguous in its turn


def test_impossible_history_names_the_doubtful_numbers(cl):
    send(cl, xlsx(POS, position(10, 100)))
    r = send(cl, lines(("1", "1.234", "")), ok=False)
    assert "non tornano" in r["detail"] and '"1.234" può essere 1234,00 o 1.2340' in r["detail"]


def test_impossible_history_names_the_rows_left_out(cl):
    send(cl, xlsx(POS, position(10, 100)))
    r = send(cl, lines(("12,5x", "110,5", ""), ("", "110,5", ""), ("0", "110,5", ""), ("50", "110,5", "")), ok=False)
    assert "non tornano" in r["detail"] and 'riga 2, colonna "Quantità": "12,5x" non è un numero' in r["detail"] and 'riga 3, colonna "Quantità": manca il valore' in r["detail"]
    assert "non eseguito" not in r["detail"] and "riga 4" not in r["detail"]
    r = send(cl, lines(*[("12,5x", "110,5", "")] * 30, ("50", "110,5", "")), ok=False)
    assert r["detail"].count("non è un numero") == 10 and r["detail"].endswith("Altre righe da controllare: 20")


def test_numbers_that_contradict_each_other_are_not_guessed(cl):
    send(cl, xlsx(POS, position(9000, 1000)))
    r = send(cl, lines(("1", "1.234,56", ""), ("1", "119.32", ""), ("1", "12,500", ""), ("1.234", "5", "")))
    assert [(o["state"], o["price"]) for o in r["orders"][:2]] == [("new", 1234.56), ("new", 119.32)]     # these have one reading only
    assert [o["state"] for o in r["orders"][2:]] == ["skip"] * 2 and len(cl.get("/api/transactions").json()) == 3
    assert r["orders"][2]["why"] == 'f0.xlsx, riga 4, colonna "Prezzo": "12,500" può essere 12,5 o 12500.00, e gli altri numeri del file usano sia il punto sia la virgola per i decimali. Scrivi 12,5 oppure 12500.00'
    assert 'riga 5, colonna "Quantità": "1.234" può essere 1234,00 o 1.2340' in r["orders"][3]["why"]


@pytest.mark.parametrize("make", ["csv", "xlsx"])
@pytest.mark.parametrize("col", [2, 3, 4])
def test_unreadable_number_in_an_order(cl, make, col):
    """After an empty line: the row is the one that Excel shows."""
    head, good, bad = CSV.split(";"), ["Fondo Alfa", "Acquisto", 2, 110.5, 1, "15/12/2026"], ["Fondo Alfa", "Acquisto", 3, 111.5, 1, "16/12/2026"]
    bad[col] = "12,5x"
    rows = [["Conto"], [], head, good, [], bad]
    f = xlsx(*rows) if make == "xlsx" else "\n".join(";".join(str(c).replace(".", ",") if isinstance(c, float) else str(c) for c in r) for r in rows).encode()
    send(cl, xlsx(POS, position(10, 100)))
    for preview in ("true", "false"):
        r = send(cl, f, preview=preview)
        assert [o["state"] for o in r["orders"]] == ["new", "skip"]
        assert r["orders"][1]["why"] == f'f0.xlsx, riga 6, colonna "{head[col]}": "12,5x" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56'
    assert [t[2] for t in txs(cl)] == [8, 2]


@pytest.mark.parametrize("col", ["Quantità", "P.zo medio di carico", "Valore di carico", "P.zo di mercato", "Rateo"])
def test_unreadable_number_in_a_statement(cl, col):
    bad = position(5, 50, name="Fondo Beta", isin="IE0000000026")
    bad[POS.index(col)] = "12,5x"
    for rows in ([POS, position(10, 100), bad], [POS, bad]):
        r = send(cl, xlsx(*rows))
        assert r["positions"] == len(rows) - 2
        want = f'f0.xlsx, riga {len(rows)}, colonna "{col}": "12,5x" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56'
        assert [a["action"] for a in r["actions"] if a["isin"] == "IE0000000026"] == [want]
        assert "Fondo Beta" not in cl.get("/api/assets").text


def test_ambiguous_number_in_a_statement(cl):
    r = send(cl, xlsx(POS, [*position(10, 100)[:7], "12,500", 1, "", 120, 1, 1200, 0, 0, 0, 0]))
    assert any('riga 2, colonna "P.zo medio di carico": "12,500" può essere 12,5 o 12500.00' in a["action"] for a in r["actions"])
    assert r["positions"] == 1 and txs(cl)[0][3] == 12.5


def test_a_weight_that_the_issuer_does_not_have_is_skipped():  # Xtrackers writes N/A for shares that cannot be traded
    rows = "".join(f"Firm {i},US000000000{i},United States,10\n" for i in range(6))
    data = ("Name,ISIN,Country,Weight\n" + rows + "VK IPJSC,US5603172082,Russian Federation,N/A\n").encode()
    assert len(exposure.parse(data)) == len(exposure.parse(data, "mine.csv")) == 6
    broken = data.replace(b"N/A", b"1x")
    assert len(exposure.parse(broken)) == 6  # downloaded: one odd cell must not take away the whole fund
    with pytest.raises(readers.ReadError, match="1x"):  # uploaded: the person can correct it
        exposure.parse(broken, "mine.csv")


def test_weights_of_a_composition():
    """A weight cannot be over 100, so "5,123" needs no doubt. Dots and commas both work."""
    head, names = "Nome;Paese;Peso", [("A", "Italia", 5.123), ("B", "Francia", 4.5), ("C", "Spagna", 3), ("D", "Italia", 2), ("E", "Italia", 1)]
    for dot in ".,":
        rows = "\n".join([head, *(f"{n};{c};{w}".replace(".", dot) for n, c, w in names), "Contanti;;-"]).encode()
        assert [x[4] for x in exposure.parse(rows)] == pytest.approx([w / 15.623 for *_, w in names])
    with pytest.raises(readers.ReadError) as e:
        exposure.parse(rows.replace(b"4,5", b"4,5x"), "peso.csv")
    assert str(e.value) == 'peso.csv, riga 3, colonna "Peso": "4,5x" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56'


def test_empty_cells_and_footers_are_fine():
    o = readers.read_file("a.csv", lines(("2", "110,5", ""), ("2", "110,5", "-")) + "\nTotale;;4;abc;;\n;;;;;\n".encode())[0]
    assert [(x["fees"], x.get("skip")) for x in o] == [(0, None), (0, None)]
    o = readers.read_file("a.xlsx", xlsx(HEAD, [*order(st="Revocato")[:6], "MKT", "AFF", "15/12/2026"]))[0]
    assert o[0]["skip"] == "non eseguito (Revocato)"


def test_not_available_is_empty_only_where_a_value_is_optional():
    for none in ("N/A", "n.d.", "#N/D", "NaN"):
        o = readers.read_file("a.csv", lines(("2", "110,5", none)))[0][0]
        assert o["fees"] == 0 and "skip" not in o, none
        head = "Titolo;ISIN;Quantità;Prezzo medio di carico;Valore di carico;Prezzo di mercato;Rateo\n"
        p = readers.read_file("a.csv", f"{head}Mondo;IE0000000018;10;100,5;{none};{none};{none}".encode())[1][0]
        assert (p["qty"], p["avg_price"], p["cost_value"], p["price"], p["accrued"]) == (10, 100.5, None, None, 0) and "skip" not in p, none
        for q, price in ((none, "110,5"), ("2", none)):
            assert "non è un numero" in readers.read_file("a.csv", lines((q, price, "")))[0][0]["skip"]
    assert "non è un numero" in readers.read_file("a.csv", lines(("2", "110,5", "5x")))[0][0]["skip"]


def test_dates_with_the_month_first_are_refused_and_never_swapped():
    head = "Date,Security,Type,Quantity,Price\n"
    read = lambda *days: [x.get("skip") for x in readers.read_file("a.csv", (head + "\n".join(f"{d},Alpha,Buy,3,12.5" for d in days)).encode())[0]]
    assert all("mese prima del giorno" in s for s in read("05/12/2026", "05/13/2026"))   # the second says how the first is written
    assert read("05/12/2026", "13/05/2026") == [None, None] and read("05/12/2026") == [None]
    assert [bool(s) for s in read("05/12/2026", "13/05/2026", "05/13/2026")] == [False, False, True]


def test_unreadable_row_says_where_and_what():
    o = readers.read_file("a.csv", lines(("2", "", "")) + "\nFondo Alfa;Boh;1;2;;15/12/2026\nFondo Alfa;Acquisto;1;2;;ieri".encode())[0]
    assert [x["skip"] for x in o] == [f"a.csv, riga {n}: riga non leggibile. Controlla {c}" for n, c in ((2, "Prezzo"), (3, "Segno"), (4, "Data"))]


def test_no_row_disappears():
    rows = ["Fondo Alfa;;12,5x;110;;", "Fondo Alfa;Boh;1;2;;ieri", ";Acquisto;1;2;;15/12/2026", ";Acquisto;1x;2;;15/12/2026", "Fondo Alfa;Acquisto;;2;;15/12/2026"]
    o = readers.read_file("a.csv", lines() + "\n".join(["", *rows, "Totale;;12,5x;440;;", "Subtotale;;3;440;;", "Dati in euro;;;;;", ";;;;;15/12/2026", ";;4;440;;"]).encode())[0]
    assert [x["skip"] for x in o] == ['a.csv, riga 2, colonna "Quantità": "12,5x" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56', "a.csv, riga 3: riga non leggibile. Controlla Segno, Data",
                                      'a.csv, riga 4, colonna "Titolo": manca il valore', 'a.csv, riga 5, colonna "Quantità": "1x" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56',
                                      'a.csv, riga 6, colonna "Quantità": manca il valore']


def test_no_position_disappears(cl):
    send(cl, xlsx(POS, position(10, 100), position(5, 50, name="Fondo Beta", isin="IE0000000026"), position(5, 50, name="Fondo Gamma", isin="IE0000000034"), position(1, 9, name="Fondo Delta", isin="IE0000000042")))
    empty, no_price = position(5, 50, name="Fondo Beta", isin="IE0000000026"), position(5, 50, name="Fondo Gamma", isin="IE0000000034")
    empty[6], no_price[7] = "", "-"
    total = ["Totale", "", "", "", "", "", 20, "", "", 1500]
    r = send(cl, xlsx(POS, position(10, 100, isin="IE000000018"), empty, no_price, total, []), date="2026-12-22")
    assert r["positions"] == 0 and [(a["name"], a["action"]) for a in r["actions"]] == [
        ("Fondo Alfa", 'f0.xlsx, riga 2, colonna "ISIN": "IE000000018" non è un codice ISIN: servono 2 lettere, 9 lettere o cifre e una cifra finale'),
        ("Fondo Beta", 'f0.xlsx, riga 3, colonna "Quantità": manca il valore'), ("Fondo Gamma", 'f0.xlsx, riga 4, colonna "P.zo medio di carico": manca il valore'),
        ("Fondo Delta", "non presente nell'estratto: nessuna modifica, se l'hai venduto registra la vendita")]
    r = send(cl, xlsx(POS, position(10, 100, isin="IE000000018", name="FND ALFA")), date="2026-12-22")  # whose row it is, nobody can say
    assert len(r["actions"]) == 1 and "non è un codice ISIN" in r["actions"][0]["action"]


def test_position_with_two_errors(cl):
    send(cl, xlsx(POS, position(10, 100, name="Mondo"), position(5, 50, name="Beta", isin="IE0000000026")))
    head, good = "Titolo;ISIN;Quantità;Prezzo medio di carico;Prezzo di mercato", "Beta;IE0000000026;5;50,5;60"
    number = "non è un numero. Scrivi per esempio 1234,56 oppure 1234.56"
    r = send(cl, f"{head}\nMondo;IE000000001X;12x;5x;6\n{good}".encode(), date="2026-12-22")
    assert r["positions"] == 1 and [(a["name"], a["action"]) for a in r["actions"]] == [("Mondo", ". ".join((
        'f0.xlsx, riga 2, colonna "ISIN": "IE000000001X" non è un codice ISIN: servono 2 lettere, 9 lettere o cifre e una cifra finale',
        f'f0.xlsx, riga 2, colonna "Quantità": "12x" {number}', f'f0.xlsx, riga 2, colonna "Prezzo medio di carico": "5x" {number}')))]
    for row, parts in (("Mondo;IE000000001X;;;6", ["non è un codice ISIN", "Quantità\": manca", "carico\": manca"]), ("Mondo;;10;;6", ["ISIN\": manca", "carico\": manca"]),
                       ("Mondo;;;5x;6", ["ISIN\": manca", "Quantità\": manca", '"5x" non è un numero'])):
        r = send(cl, f"{head}\n{row}\n{good}".encode(), date="2026-12-22", preview="true")
        assert len(r["actions"]) == 1 and [x for x in parts if x not in r["actions"][0]["action"]] == [], row


def test_totals_and_notes_stay_silent(cl):
    send(cl, xlsx(POS, position(10, 100, name="Mondo"), position(5, 50, name="Beta", isin="IE0000000026")))
    foot = ["Totale;;15;;1.260,00", "Totale portafoglio;;;1.500,5;1.260", "TOTALE GENERALE;;15;105,5;66", "Controvalore totale;;15;;1.260", "Controvalore;;15;;1.260", ";;15;;1.260", "Azioni;;;;1.260", "Azioni;;15;;",
            "Liquidità;;;;250,75", "Dati al 15/12/2026;;;;", "Prezzi in EUR;;EUR;EUR;EUR", ";;;;"]
    f = "\n".join(["Titolo;ISIN;Quantità;Prezzo medio di carico;Prezzo di mercato", "Mondo;IE0000000018;10;100,5;120", *foot]).encode()
    r = send(cl, f, date="2026-12-22")
    assert r["positions"] == 1 and [(a["name"], a["action"][:12]) for a in r["actions"]] == [("Beta", "non presente")]
    foot = ["Totale;;15;105,5;;", "Totale ordini eseguiti;;2;1.260,5;2;", "Commissioni totali;;2;12,5;;", "Controvalore;;2;1.260,5;;", ";;2;1.260,5;;", "Azioni;;15;;;", "Ordini al 15/12/2026;;;;;"]
    assert len(readers.read_file("a.csv", lines(("2", "110,5", "")) + ("\n" + "\n".join(foot)).encode())[0]) == 1


def test_order_without_side_and_date():
    o = readers.read_file("a.csv", lines(("2", "110,5", "")) + b"\nAlfa;;10;5;;\nVanguard Total World;;10;5;;")[0]
    assert [x.get("skip") for x in o] == [None, "a.csv, riga 3: riga non leggibile. Controlla Segno, Data", "a.csv, riga 4: riga non leggibile. Controlla Segno, Data"]


def test_a_fund_called_total_is_not_a_footer():
    p = readers.read_file("a", xlsx(POS, position(2, 5, name="Total Return Fund", isin="IE000000018"), position(2, 5, name="Totale", isin="3 titoli"), position(2, 5, name="Conto", isin="")))[1]
    assert [x["name"] for x in p] == ["Total Return Fund", "Conto"] and 'colonna "ISIN": manca il valore' in p[1]["skip"]


def test_pasted_positions_without_a_header():
    row = lambda **k: "\t".join(map(str, position(10, 100, **k)))
    p = readers.read_file("x", (row() + "\n" + row(isin="IE000000026", name="Fondo Beta")).encode())[1]
    assert "skip" not in p[0] and "non è un codice ISIN" in p[1]["skip"]
    t = readers.read_file("x", b"Fund;Code;Units;Paid;a;b;c;d\nFondo Alfa;IE0000000018;2;110.5;x;y;;")[2]  # unknown columns: the user must still be asked
    assert t["error"]


PDF_ORDERS = ["Fondo Alfa Eseguito Acquisto 2 2 MKT 110,5 AFF 15/12/2026 09:23:31", "Fondo Beta Eseguito Acquisto 2 2 MKT 11O,5 AFF 15/12/2026", "Fondo Gamma Eseguito Vendita 2 - MKT 110,5 AFF 15/12/2026", "Fondo Delta Eseguito Vendita 1.125 1.125 MKT 7 AFF 15/12/2026", "Pagina 1 di 1"]
PDF_POSITIONS = ["Fondo Alfa IE0000000018 A.MI AFF ETF EUR 10 100,5 1 1005 120 1 1200 0 0 0 0", "Fondo Beta IE0000000026 B.MI AFF ETF EUR 1O 100,5 1 1005 120 1 1200 0 0 0 0",
                 "Fondo Gamma IE0000000034 C.MI AFF ETF EUR - 100,5 1 1005 120 1 1200 0 0 0 0", "Fondo Delta IE000000042 D.MI AFF ETF EUR 10 100,5 1 1005 120 1 1200 0 0 0 0", "Totale EUR 3.000"]


@pytest.fixture
def read(monkeypatch):
    """A PDF with these lines and no table."""
    import pdfplumber
    page = lambda text: type("P", (), {"extract_tables": lambda s: [], "extract_text": lambda s: "\n".join(text), "extract_words": lambda s, **k: words, "close": lambda s: None})()
    words = []

    def read(text, *cells):
        words[:] = [{"text": c, "x0": x, "top": y * 10} for y, r in enumerate(cells) for x, c in enumerate(r)]
        doc = type("D", (), {"pages": [page(text)], "__enter__": lambda s: s, "__exit__": lambda s, *a: None})
        monkeypatch.setattr(pdfplumber, "open", lambda f: doc())
        return readers.read_file("a.pdf", b"%PDF")
    return read


def test_pdf_position_with_few_values(read):
    good = PDF_POSITIONS[0]
    p = read([good, "Fondo Beta IE0000000026 B.MI AFF ETF EUR 10 100,5", "Fondo Gamma IE0000000034 10 100,5", "Fondo Delta IE000000042 D.MI AFF ETF EUR 10 100,5",
              "Dividendo Fondo Alfa IE0000000018 EUR 12,50", "Vedi il KID di IE0000000059 sul sito", "Totale EUR 3.000"])[1]
    assert [x["name"][6:] for x in p] == ["Alfa", "Beta", "Gamma", "Delta"] and "skip" not in p[0]
    assert p[1]["skip"] == 'a.pdf, riga 3, colonna "Quantità": "IE0000000026 B.MI AFF ETF EUR 10 100,5" non è un numero. Carica l\'Excel o il CSV al posto del PDF'
    assert "riga 4" in p[2]["skip"] and "non è un codice ISIN" in p[3]["skip"]
    _, p, t = read(["Fund Code Units", "Fondo Alfa IE0000000018 10 100,5"], ["Fund", "Code", "Units", "Paid"], ["Fondo Alfa", "IE0000000018", "10", "100,5"])
    assert not p and t["error"] and t["names"] == ["Fund", "Code", "Units", "Paid"]  # another layout: the user is still asked for the columns


@pytest.mark.parametrize("text,qty,price", [
    ("Eseguito Acquisto 1 500 LIM 110,5 AFF 15/12/2026", None, None), ("Eseguito Acquisto 12 500 LIM 110,5 AFF 15/12/2026 09:23:31", None, None), ("Eseguito Acquisto 200 100 LIM 110,5 AFF 15/12/2026", None, None),
    ("Eseguito Acquisto 1 500 1 500 LIM 110,5 AFF 15/12/2026", None, None), ("Eseguito Acquisto 2 2 1 500,5 AFF 15/12/2026", None, None), ("Eseguito Acquisto 2 2 LIM 1 500,5 AFF 15/12/2026", None, None),
    ("Parzialmente Eseguito Acquisto 1 500 LIM 110,5 AFF 15/12/2026", None, None), ("Eseguito Acquisto 2 2 LIM 110,5 AFF 15/1x/2026", None, None),
    ("Eseguito Acquisto 2 LIM 110,5 AFF 15/12/2026", 2, 110.5), ("Eseguito Acquisto 500 LIM 110,5 AFF 15/12/2026 09:23", 500, 110.5), ("Eseguito Vendita 500 500 LIM 110,5 AFF 15/12/2026", 500, 110.5),
    ("Eseguito Vendita 2 2 110 110,5 AFF 15/12/2026", 2, 110.5), ("Parzialmente eseguito Vendita 200 100 109,9 110,5 AFF 15/12/2026", 100, 110.5), ("Eseguito Acquisto 1.500 1.500,0 LIM 110,5 AFF 15/12/2026", 1500, 110.5)])
def test_pdf_order_with_spaces_or_columns_missing(read, text, qty, price):
    x, = read(["Fondo Alfa " + text, "Pagina 1 di 1"])[0]
    if qty:
        assert (x["qty"], x["price"], x.get("skip")) == (qty, price, None)
    else:
        assert x["name"] == "Fondo Alfa" and x["skip"].startswith("a.pdf, riga 2") and x["skip"].endswith("Carica l'Excel o il CSV al posto del PDF")


def test_pdf_rows_do_not_disappear(read):
    o, p, _ = read(PDF_ORDERS)
    assert not p and [x["name"][6:] for x in o] == ["Alfa", "Beta", "Gamma", "Delta"] and "skip" not in o[0] and "skip" not in o[3]
    assert o[1]["skip"].endswith('"11O,5" non è un numero. Carica l\'Excel o il CSV al posto del PDF') and "manca il valore" in o[2]["skip"]
    assert o[3]["warn"].endswith("letto come 1125,00, perché gli altri numeri del file usano \",\" per i decimali. Se non è giusto, carica l'Excel o il CSV al posto del PDF")
    o, p, _ = read(PDF_POSITIONS)
    assert not o and [x["name"][6:] for x in p] == ["Alfa", "Beta", "Gamma", "Delta"] and (p[0]["qty"], p[0]["avg_price"], p[0]["price"]) == (10, 100.5, 120)
    assert '"1O" non è un numero. Carica' in p[1]["skip"] and "manca il valore" in p[2]["skip"] and "non è un codice ISIN" in p[3]["skip"]
    assert "manca il valore" in read(PDF_POSITIONS[2:3])[1][0]["skip"]
    assert read([PDF_ORDERS[0].replace("110,5", "1.125")])[0][0]["warn"].endswith("può essere 1125,00 o 1.1250. Ho letto 1125,00: se non è giusto, carica l'Excel o il CSV al posto del PDF")
    two = read([PDF_ORDERS[0], PDF_ORDERS[0].replace("110,5", "110.5"), PDF_ORDERS[3]])[0]
    assert two[2]["skip"].endswith("usano sia il punto sia la virgola per i decimali. Carica l'Excel o il CSV al posto del PDF")


def test_headers_in_the_other_languages():
    for head in ("Security;ISIN;Quantity;Average purchase price", "Wertpapier;ISIN;Menge;Durchschnittlicher Kaufkurs", "Título;ISIN;Cantidad;Precio medio de compra"):
        assert readers.read_file("a.csv", f"{head}\nFondo Alfa;IE0000000018;2;110,5".encode())[1][0]["avg_price"] == 110.5
    o = readers.read_file("a.csv", b"Security;Type;Side;Quantity;Price;Date\nFondo Alfa;Limit;Sell;2;110,5;15/12/2026")[0]
    assert o[0]["kind"] == "SELL" and "skip" not in o[0]


def test_second_sheet_and_columns_without_a_name():
    wb = openpyxl.Workbook()
    wb.active.append(["Fondo", "note"])
    wb.create_sheet("Ordini").append(CSV.split(";"))
    wb["Ordini"].append(["Fondo Alfa", "Acquisto", "12,5x", 3, 0, "15/12/2026"])
    b = io.BytesIO()
    wb.save(b)
    assert readers.read_file("a.xlsx", b.getvalue())[0][0]["skip"].startswith('a.xlsx (Ordini), riga 2, colonna "Quantità": "12,5x"')
    o = readers.read_file("a", OTHER.replace(b"2,110.5", b"2,11O.5"), {"kind": "orders", "head": -1, "cols": COLS})[0]
    assert o[0]["skip"].startswith('a, riga 3, colonna "Prezzo": "11O.5" non è un numero')


def test_excel_errors_are_not_numbers(monkeypatch):
    import xlrd
    cell = lambda t, v: type("C", (), {"ctype": t, "value": v})
    rows = [[cell(1, c) for c in CSV.split(";")], [cell(1, "Fondo Alfa"), cell(1, "Acquisto"), cell(2, 3.0), cell(xlrd.XL_CELL_ERROR, 42), cell(2, 0.0), cell(1, "15/12/2026")]]
    sheet = type("S", (), {"nrows": 2, "name": "Foglio1", "row": lambda self, i: rows[i]})()
    monkeypatch.setattr(xlrd, "open_workbook", lambda file_contents: type("W", (), {"datemode": 0, "sheets": lambda self: [sheet]})())
    assert '"#N/A" non è un numero' in readers.read_file("a.xls", b"\xd0\xcf\x11\xe0")[0][0]["skip"]


@pytest.mark.parametrize("code", ["it", "en"])
def test_both_readings_in_the_language_of_the_reader(code):
    token = lang.current.set(code)
    try:
        assert readers.read_file("a", lines(("1", "12,500", "")))[0][0]["price"] == 12.5
        warn = readers.read_file("a", lines(("1", "12,500", "")))[0][0]["warn"].split("12,500")[1]
        assert "12,5 " in warn and "12500.00" in warn  # the sign is the one of the reading, not the one of the language
    finally:
        lang.current.reset(token)


def test_pasted_and_csv():
    o, *_ = readers.read_file("a.csv", ";".join(HEAD).encode("cp1252") + b"\nFondo Alfa;Eseguito;Acquisto;2;2;MKT;110,5;AFF;15/12/2026 09:23:31")
    assert o[0]["price"] == 110.5 and o[0]["when"] == "2026-12-15T09:23:31"
    _, p, _ = readers.read_file("x", "\t".join(map(str, position(10, 100))).encode())
    assert p[0]["qty"] == 10 and p[0]["price"] == 120
    with pytest.raises(readers.ReadError):
        readers.read_file("x", b"ciao")


OTHER = b"Conto 1,,,,\nTrade day,Security,Units,Unit cost,Note\n2026-12-15,Fondo Alfa,2,110.5,x\n2026-12-16,Fondo Alfa,-1,\"1,120.5\",y\n"
COLS = {"when": 0, "name": 1, "qty": 2, "price": 3}


def test_user_assigns_unknown_columns(cl):
    send(cl, xlsx(POS, position(10, 100)))
    r = send(cl, OTHER, preview="true")
    t = r["files"][0]
    assert t["error"] and t["head"] == 1 and t["names"][3] == "Unit cost" and not r["orders"]
    assert send(cl, OTHER, ok=False)["detail"]                      # nothing is imported without the columns
    cols = lambda **k: json.dumps([{"kind": "orders", "head": 1, **k}])
    r = send(cl, OTHER, preview="true", columns=cols(cols={"when": 0, "name": 1}))
    assert "Quantit" in r["files"][0]["error"] and "Prezzo" in r["files"][0]["error"]
    r = send(cl, OTHER, columns=cols(cols=COLS))
    assert [(o["kind"], o["qty"], o["price"]) for o in r["orders"]] == [("BUY", 2, 110.5), ("SELL", 1, 1120.5)]
    assert send(cl, OTHER, ok=False, columns=cols(cols={"qty": -1}))["detail"] == "colonne non valide"


def test_user_changes_recognised_columns():
    f = xlsx(HEAD, order(q=2, p=110), HEAD, order(q=3, p=111))      # header repeated, as on PDF pages
    auto = readers.read_file("a", f)[2]
    assert auto["cols"]["qty"] == 4 and not auto["error"]
    o, _, t = readers.read_file("a", f, {"kind": "orders", "head": 0, "cols": {**auto["cols"], "price": 3}})
    assert [x["price"] for x in o] == [2, 3] and t["cols"]["price"] == 3
    assert readers.read_file("a", f, {"kind": "orders", "head": 99, "cols": None})[2]["error"]


@pytest.mark.parametrize("s,v", [("2026-12-15", "2026-12-15"), ("2026-12-15T09:23:31Z", "2026-12-15T09:23:31"),
                                 ("15/12/2026", "2026-12-15"), ("Totale", None)])
def test_dates(s, v):
    assert readers.when(s) == v


def test_small_file_with_a_huge_grid_is_refused(cl):
    import openpyxl
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    for i in range(1, 101):
        wb.active[f"{get_column_letter(16384)}{i}"] = 1
    b = io.BytesIO()
    wb.save(b)
    assert len(b.getvalue()) < 20_000
    for read in (lambda: readers.read_file("a.xlsx", b.getvalue()), lambda: exposure.parse(b.getvalue())):
        with pytest.raises(readers.ReadError, match="troppo grande"):
            read()
