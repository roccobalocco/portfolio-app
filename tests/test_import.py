"""Import and opening balance, with invented data and no network."""
import io
import json

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import db, exposure, main, prices, readers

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
    for f in (lines(("1", "12,500", ""), ("1", other, "")), lines(("1", other, ""), ("1", "12,500", "")), lines(("12,500", other, "")),
              xlsx(["Titolo", "Segno", "Quantità", "Prezzo", "Commissioni", "Data"], ["Fondo Alfa", "Acquisto", 1, "12,500", 0, "15/12/2026"], ["Fondo Alfa", "Acquisto", 1, other, 0, "15/12/2026"])):
        o = readers.read_file("a", f)[0]
        assert want in {x[k] for x in o for k in ("qty", "price")} and not [x for x in o if "warn" in x or "skip" in x]


@pytest.mark.parametrize("text,used,read,shown", [("12,500", 12.5, "12,5", "12500"), ("1.234", 1234, "1234", "1,2340")])
def test_ambiguous_number_alone_gives_both_readings(cl, text, used, read, shown):
    send(cl, xlsx(POS, position(9000, 1000)))
    r = send(cl, lines(("1", text, "")), preview="true", date="2027-01-01")
    o = r["orders"][0]
    assert o["state"] == "new" and o["price"] == used
    assert o["why"] == f'f0.xlsx, riga 2, colonna "Prezzo": "{text}" può essere {read} o {shown}. Ho letto {read}: se non è giusto, scrivi {shown} nel file e caricalo di nuovo'
    assert readers.num(shown) != used and len(readers.readings(shown)) == 1 or shown.isdigit()  # the advice is not ambiguous in its turn


def test_impossible_history_names_the_doubtful_numbers(cl):
    send(cl, xlsx(POS, position(10, 100)))
    r = send(cl, lines(("1", "1.234", "")), ok=False)
    assert "non tornano" in r["detail"] and '"1.234" può essere 1234 o 1,2340' in r["detail"]


def test_numbers_that_contradict_each_other_are_not_guessed(cl):
    send(cl, xlsx(POS, position(9000, 1000)))
    r = send(cl, lines(("1", "1.234,56", ""), ("1", "119.32", ""), ("1", "12,500", ""), ("1.234", "5", "")))
    assert [(o["state"], o["price"]) for o in r["orders"][:2]] == [("new", 1234.56), ("new", 119.32)]     # these have one reading only
    assert [o["state"] for o in r["orders"][2:]] == ["skip"] * 2 and len(cl.get("/api/transactions").json()) == 3
    assert r["orders"][2]["why"] == 'f0.xlsx, riga 4, colonna "Prezzo": "12,500" può essere 12,5 o 12500, e gli altri numeri del file usano sia il punto sia la virgola per i decimali. Scrivi 12,5 oppure 12500'
    assert 'riga 5, colonna "Quantità": "1.234" può essere 1234 o 1,2340' in r["orders"][3]["why"]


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
    assert any('riga 2, colonna "P.zo medio di carico": "12,500" può essere 12,5 o 12500' in a["action"] for a in r["actions"])
    assert r["positions"] == 1 and txs(cl)[0][3] == 12.5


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


def test_unreadable_row_says_where_and_what():
    o = readers.read_file("a.csv", lines(("2", "", "")) + "\nFondo Alfa;Boh;1;2;;15/12/2026\nFondo Alfa;Acquisto;1;2;;ieri".encode())[0]
    assert [x["skip"] for x in o] == [f"a.csv, riga {n}: riga non leggibile. Controlla {c}" for n, c in ((2, "Prezzo"), (3, "Segno"), (4, "Data"))]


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
    from app import lang
    token = lang.current.set(code)
    try:
        assert readers.read_file("a", lines(("1", "12,500", "")))[0][0]["price"] == 12.5
        assert ("12.5" if code == "en" else "12,5") in readers.read_file("a", lines(("1", "12,500", "")))[0][0]["warn"].split("12,500")[1]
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
