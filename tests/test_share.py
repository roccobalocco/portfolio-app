"""The portfolio shared as CSV, with invented data and no network."""
import csv
import io
import json

import pytest
from fastapi.testclient import TestClient
from test_cloud import env, h  # noqa: F401
from test_import import cl  # noqa: F401

from app import lang, main, prices, share

CODES = ["ISIN", "Simbolo", "Classe", "Area", "Regione", "Strumento"]
PRICES = {"AAA.MI": 137.31, "BBB.MI": 58.77, "CCC.MI": 23.19}


@pytest.fixture
def mine(cl, monkeypatch):
    """Three ETFs (one never quoted), a bond at 100, a sold position, a tiny one, private notes and settings."""
    monkeypatch.setattr(prices, "quotes", lambda s, force=False: {x: {"last_eur": PRICES[x], "prev_eur": PRICES[x], "time": 0} for x in s if x in PRICES})
    monkeypatch.setattr(prices, "bond_list", lambda: [])

    def add(name, qty, price, isin="", symbol="", sold=False, **kw):
        a = cl.post("/api/assets", json={"name": name, "isin": isin, "symbol": symbol, "region": "Europa", "notes": "NOTA-PRIVATA", "accrued": 77.77, **kw}).json()["id"]
        for kind in ["BUY"] + ["SELL"] * sold:
            assert cl.post("/api/transactions", json={"asset_id": a, "date": "2026-03-17", "kind": kind, "quantity": qty, "price": price, "note": "NOTA-PRIVATA"}).status_code == 200
    add("Fondo Alfa", 41, 111.13, "IE0000000018", "AAA.MI")
    add("Fondo Beta", 67, 49.51, "IE0000000026", "BBB.MI")
    add("Fondo Senza Prezzo", 13, 211.17, "IE0000000034", "ZZZ.MI")
    add("Stato", 5000, 97.43, "IT0000000001", "BIT:IT0000000001", price_source="fixed", price_mult=.01, manual_price=100, asset_class="Obbligazionario", area="Obbligazioni")
    add("Venduto", 19, 31.37, "IE0000000042", "CCC.MI", sold=True)
    add("Briciola", 1, 20.03, "", "CCC.MI")
    cl.put("/api/strategies", json=[{"name": "Segreta", "targets": {"Europa": 100}}])
    return cl


def parsed(r):
    """The cells as a program reads them from the file; they must be the ones of the preview."""
    text = r["csv"]
    assert text[0] == "\ufeff" and text.endswith("\r\n")
    rows = list(csv.reader(io.StringIO(text[1:]), delimiter=";"))
    assert rows == r["rows"]
    return rows


def test_composition_is_the_default_and_has_no_amounts(mine):
    res = mine.get("/api/share")
    r = res.json()
    head, *rows = parsed(r)
    assert head == ["Titolo", "Peso %", *CODES, "Avviso"] and r["name"] == "composizione-portafoglio.csv"
    got = {x[0]: x for x in rows}
    assert set(got) == {"Fondo Alfa", "Fondo Beta", "Fondo Senza Prezzo", "Stato", "Briciola"}
    assert got["Fondo Alfa"][2:8] == ["IE0000000018", "AAA.MI", "Azionario", "Sviluppati", "Europa", "ETF"]
    assert sum(int(x[1]) for x in rows) == 100                                     # int() fails on any decimal
    assert "prezzo mancante" in got["Fondo Senza Prezzo"][8] and "inferiore a 1%" in got["Briciola"][8] and got["Briciola"][1] == "0"
    assert not got["Fondo Alfa"][8] and not got["Stato"][8]
    # apart from codes and names, the only numbers in the whole answer are the weights
    for x in rows:
        assert not any(c.isdigit() for i in (0, 4, 5, 6, 7) for c in x[i])
    p = mine.get("/api/portfolio").json()
    secrets = [v for q in p["positions"] for k in ("qty", "avg_price", "cost", "last", "value", "pnl", "accrued") if (v := q[k]) and v > 100] + [p["totals"]["value"]]
    for v in secrets:
        for s in (f"{v:.2f}", f"{v:.0f}", f"{v:.2f}".replace(".", ",")):
            assert s not in {c for x in rows for c in x} and (s == "100" or s not in res.text), s
    for s in ("NOTA-PRIVATA", "Segreta", "2026", "Quantit", "Valore", "Costo", "€", "Venduto"):
        assert s not in res.text, s


def test_with_amounts_only_when_asked(mine):
    r = mine.get("/api/share?amounts=true").json()
    head, *rows = parsed(r)
    assert head == ["Titolo", "Peso %", "Quantità", "Valore €", "Costo €", *CODES, "Avviso"] and r["name"] == "portafoglio-con-importi.csv"
    got = {x[0]: x for x in rows}
    assert got["Fondo Alfa"][2:5] == ["41", "5629,71", "4556,33"]
    assert got["Stato"][2:5] == ["5000", "5000,00", "4871,50"]                    # bond at 100, in % of the nominal value
    assert got["Fondo Senza Prezzo"][3] == got["Fondo Senza Prezzo"][4] == "2745,21" and "prezzo mancante" in got["Fondo Senza Prezzo"][11]
    assert sum(round(float(x[1].replace(",", ".")) * 100) for x in rows) == 10000
    assert "NOTA-PRIVATA" not in json.dumps(r) and "2026" not in json.dumps(r) and "77,77" not in r["csv"]


def test_empty_portfolio(cl):
    assert len(parsed(cl.get("/api/share").json())) == 1


@pytest.mark.parametrize("values,digits", [([1, 1, 1], 0), ([1, 1, 1], 2), ([5], 0), ([1] * 7 + [300], 0), ([.1] * 150, 0), ([33.335, 33.335, 33.33], 2), ([29, 57, 14], 0)])
def test_weights_add_up_to_100(values, digits):
    w = share._shares(values, digits)
    assert round(sum(w) * 10 ** digits) == 100 * 10 ** digits and all(abs(a - v / sum(values) * 100) < 10 ** -digits for a, v in zip(w, values))
    assert share._shares([0, 0], digits) == [0, 0]


@pytest.mark.parametrize("bad", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1+1", "\r=1", " =HYPERLINK(\"x\";\"y\")", "＝1+1", "a\n=1"])
def test_formulas_are_only_text(mine, bad):
    a = mine.get("/api/assets").json()[0]
    assert mine.put(f"/api/assets/{a['id']}", json={**a, "name": bad, "region": bad, "isin": bad, "symbol": bad, "instrument": bad}).status_code == 200
    r = mine.get("/api/share").json()
    for row in parsed(r)[1:]:
        for c in row:
            assert not c.startswith((*share.FORMULA, "\t", "\r", "\n")) and "\n" not in c and "\r" not in c


@pytest.mark.parametrize("bad", ["x;=1+1;y", "u,=2+2,v", "x; +1", "x,\t-1", 'x;"=1+1"', "x,＝1", "x;=1,@y", 'a"b;=1'])
@pytest.mark.parametrize("code", ["it", "en"])
def test_formulas_are_only_text_with_the_other_separator(mine, bad, code):
    a = mine.get("/api/assets").json()[0]
    assert mine.put(f"/api/assets/{a['id']}", json={**a, "name": bad, "region": bad, "isin": bad, "symbol": bad, "instrument": bad}).status_code == 200
    text = mine.get("/api/share", headers={"Accept-Language": code}).json()["csv"][1:]
    for sep in ";,":
        cells = [c for row in csv.reader(io.StringIO(text), delimiter=sep) for c in row] + [c for line in text.splitlines() for c in line.split(sep)]
        assert not [c for c in cells if c.strip(' "\ufeff').startswith(share.FORMULA)]


def test_known_labels_in_the_language_of_the_reader(mine):
    a = mine.get("/api/assets").json()[0]
    mine.put(f"/api/assets/{a['id']}", json={**a, "name": "Europa", "region": "Europa", "instrument": "Azione"})
    b = mine.get("/api/assets").json()[1]
    mine.put(f"/api/assets/{b['id']}", json={**b, "region": "La mia regione"})
    for code in lang.LANGS:
        rows = {x[2]: x for x in mine.get("/api/share", headers={"Accept-Language": code}).json()["rows"][1:]}
        shown = lambda x: lang.WORDS.get(code, {}).get(x, x)
        assert rows[a["isin"]][0] == "Europa" and rows[a["isin"]][4:8] == [shown(x) for x in ("Azionario", "Sviluppati", "Europa", "Azione")]
        assert rows[b["isin"]][6] == "La mia regione"


@pytest.mark.parametrize("amounts", ["false", "true"])
def test_recipient_cannot_import_it(mine, amounts):
    text = mine.get("/api/share?amounts=" + amounts).json()["csv"]
    before = mine.get("/api/export").json()
    for data in (text.encode(), text[1:].encode("cp1252")):                          # as downloaded, or saved again by Excel
        for preview in ("true", "false"):
            r = mine.post("/api/import", files={"files": ("a.csv", data)}, data={"preview": preview})
            assert r.status_code == 400 and "portafoglio condiviso" in r.json()["detail"]
    r = mine.post("/api/import", data={"text": text[1:].replace(";", "\t"), "preview": "false"})  # pasted from Excel
    assert r.status_code == 400 and "portafoglio condiviso" in r.json()["detail"]
    assert mine.get("/api/export").json() == before


@pytest.fixture
def four(monkeypatch):
    """The real words once they are there, or these."""
    head = {"de": "Wertpapier;Gewicht %;Menge;Wert €;Kosten €;ISIN;Symbol;Klasse;Gebiet;Region;Instrument;Hinweis",
            "en": "Name;Weight %;Quantity;Value €;Cost €;ISIN;Symbol;Class;Area;Region;Instrument;Note",
            "es": "Título;Peso %;Cantidad;Valor €;Coste €;ISIN;Símbolo;Clase;Área;Región;Instrumento;Aviso"}
    moves = {"de": "Datum;Wertpapier;ISIN;Typ;Menge;Kurs;Gebühren;Notiz", "en": "date;security;isin;type;quantity;price;fees;note", "es": "fecha;título;isin;tipo;cantidad;precio;comisiones;nota"}
    words = {k: {"Titolo;Peso %;Quantità;Valore €;Costo €;ISIN;Simbolo;Classe;Area;Regione;Strumento;Avviso": v,
                 "data;titolo;isin;tipo;quantita;prezzo;commissioni;note": moves[k], **lang.WORDS.get(k, {})} for k, v in head.items()}
    monkeypatch.setattr(lang, "LANGS", ("it", *words))
    monkeypatch.setattr(lang, "WORDS", words)
    return words


@pytest.mark.parametrize("code,sep,dot", [("it", ";", ","), ("de", ";", ","), ("en", ",", "."), ("es", ";", ",")])
def test_shared_in_each_language(mine, four, code, sep, dot):
    a = mine.get("/api/assets").json()[0]
    mine.put(f"/api/assets/{a['id']}", json={**a, "name": "Uno, due; tre"})
    for amounts in ("false", "true"):
        r = mine.get("/api/share?amounts=" + amounts, headers={"Accept-Language": code}).json()
        rows = list(csv.reader(io.StringIO(r["csv"][1:]), delimiter=sep))
        assert rows == r["rows"] and rows[0][0] == {"it": "Titolo", "de": "Wertpapier", "en": "Name", "es": "Título"}[code] and "ISIN" in rows[0]
        assert {"Uno, due; tre", "Fondo Beta"} <= {x[0] for x in rows}
        for reader in four | {"it": {}}:  # refused by the import in any language
            for data in (r["csv"].encode(), r["csv"][1:].encode("cp1252")):
                got = mine.post("/api/import", files={"files": ("a.csv", data)}, data={"preview": "false"}, headers={"Accept-Language": reader})
                assert got.status_code == 400 and got.json()["detail"] == main.lang.each(lambda: share.T("{0}: è un portafoglio condiviso, non un file del broker: nessuna modifica", "a.csv"))[main.lang.LANGS.index(reader)]
    assert next(x for x in rows if x[0] == "Fondo Beta")[3] == f"3937{dot}59"


@pytest.mark.parametrize("code", ["it", "de", "en", "es"])
def test_exported_transactions_are_read_again(mine, four, code):
    a = mine.get("/api/assets").json()[0]
    mine.put(f"/api/assets/{a['id']}", json={**a, "name": "Uno,  due; \"tre\""})
    for q, p, fee in ((3, 1.125, 2.5), (1.5, 1234.5, 0)):
        mine.post("/api/transactions", json={"asset_id": a["id"], "date": "2026-04-01", "kind": "BUY", "quantity": q, "price": p, "fees": fee})
    text = mine.get("/api/transactions.csv", headers={"Accept-Language": code}).text
    if code == "it":
        assert text.startswith("data;titolo;isin;tipo;quantita;prezzo;commissioni;note\n2026-04-01;") and "Fondo Beta;IE0000000026;BUY;67.0;49.51;0.0;NOTA-PRIVATA" in text
    r = mine.post("/api/import", files={"files": ("m.csv", text.encode())}, data={"preview": "true"}, headers={"Accept-Language": code}).json()
    assert r["files"][0]["error"] is None and len(r["orders"]) == len(mine.get("/api/transactions").json())
    assert not [o for o in r["orders"] if o["state"] != "dup"]  # the same numbers, dates and securities


def test_local_mode_only_from_this_computer(cl):
    for kw in ({"headers": {"Origin": "https://evil.example"}}, {"headers": {"Host": "evil.example"}}):
        assert cl.get("/api/share", **kw).status_code == 403


def test_online_each_user_shares_only_their_own(env):
    cl, docs = env
    a = cl.post("/api/assets", json={"name": "Mio", "price_source": "fixed", "manual_price": 100}, headers=h()).json()["id"]
    cl.post("/api/transactions", json={"asset_id": a, "date": "2026-01-05", "kind": "BUY", "quantity": 2, "price": 90}, headers=h())
    writes = len(docs["writes"])
    r = cl.get("/api/share?amounts=true", headers=h())
    assert [x[0] for x in r.json()["rows"][1:]] == ["Mio"] and "example.com" not in r.text
    assert int(r.headers["X-Quota-Used"]) > 0 and r.headers["Cache-Control"] == "no-store"
    assert len(cl.get("/api/share?amounts=true", headers=h("u2")).json()["rows"]) == 1
    assert cl.get("/api/share").status_code == 401
    assert len(docs["writes"]) == writes
