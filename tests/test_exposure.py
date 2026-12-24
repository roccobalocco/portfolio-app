"""Look-through with invented compositions: no network."""
import io
import json
from pathlib import Path

import openpyxl
import pytest
from test_import import POS, cl, position, send, xlsx  # noqa: F401

from app import countries, db, exposure

H = ["", "Name", "ISIN", "Country", "Currency", "Exchange", "Type of Security", "Rating", "Primary Listing",
     "Industry Classification", "Weighting"]


def dws(*rows):
    wb = openpyxl.Workbook()
    wb.active.title = "2026-12-22"
    for r in [[], ["Although information..."], [], H] + [[i, n, isin, c, cur, "-", t, "-", "-", s, w] for i, (n, isin, c, cur, t, s, w) in enumerate(rows)]:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


EQ = "Equities"
EM = dws(("Tai", "T1", "Taiwan", "TWD", EQ, "Information Technology", .3), ("Cin", "C1", "China", "HKD", EQ, "Financials", .2),
         ("Sede svizzera", "S1", "Switzerland", "HKD", EQ, "Health Care", .1), ("Bra", "B1", "Brazil", "BRL", EQ, "Energy", .15),
         ("Mes", "M1", "Mexico", "MXN", EQ, "Energy", .05), ("Sud", "Z1", "South Africa", "ZAR", EQ, "Materials", .1),
         ("Dollari", "_CURRENCYUSD", "United States", "USD", "Cash", "unknown", .1), ("Fut", "F", "Germany", "EUR", "Future", "unknown", "N/A"))
WORLD = dws(*[(f"Usa{i}", f"U{i}", "United States", "USD", EQ, "Information Technology", .16) for i in range(5)], ("Olanda", "N1", "Netherlands", "EUR", EQ, "Energy", .2))
EUROPE = dws(("Olanda", "N1", "Netherlands", "EUR", EQ, "unknown", .5), *[(f"Ita{i}", f"I{i}", "Italy", "EUR", EQ, "unknown", .125) for i in range(4)])


@pytest.fixture
def files(monkeypatch):
    f = {exposure.EMERGING: EM, exposure.WORLD: WORLD, "IE0000000026": EUROPE}
    monkeypatch.setattr(exposure, "_download", lambda i: (exposure.parse(f[i]), "2026-12-22"))
    exposure._failed.clear()
    with db.cache() as c:
        c.execute("DELETE FROM compositions")
    return f


def names(d):
    return {countries.COUNTRIES[k]["name"]: round(v, 4) for k, v in d.items()}


def get(cl):
    return {a["name"]: a for a in cl.get("/api/exposure").json()["assets"]}


def test_methods_and_regional_indices(cl, files):
    send(cl, xlsx(POS, position(1, 100, "Pinco MSCI EM Asia Swap ETF", "IE0000000034"),
                  position(1, 100, "Pinco MSCI EM Latin America ETF", "IE0000000042"),
                  position(1, 100, "Pinco MSCI Emerging ex China Swap ETF", "IE0000000059"),
                  position(1, 100, "Xtrackers MSCI Europe ETF", "IE0000000026"),
                  position(1, 100, "Pinco Misterioso ETF", "IE0000000067")))
    a = get(cl)
    asia = a["Pinco MSCI EM Asia Swap ETF"]
    assert asia["method"] == "index" and names(asia["countries"]) == {"Taiwan": .5, "Cina": .5}
    latam = a["Pinco MSCI EM Latin America ETF"]
    assert latam["method"] == "estimate" and names(latam["countries"]) == {"Brasile": .75, "Messico": .25}
    assert names(a["Pinco MSCI Emerging ex China Swap ETF"]["countries"]) == {"Taiwan": .5, "Brasile": .25, "Messico": .0833, "Sudafrica": .1667}
    eu = a["Xtrackers MSCI Europe ETF"]
    assert eu["method"] == "real" and names(eu["countries"]) == {"Paesi Bassi": .5, "Italia": .5}
    assert eu["sectors"]["Energia"] == pytest.approx(.5)  # sector recovered from the other file
    assert a["Pinco Misterioso ETF"]["method"] == "missing" and names(a["Pinco Misterioso ETF"]["countries"]) == {"Non classificato": 1}
    assert all(sum(x["countries"].values()) == pytest.approx(1) for x in a.values())


def test_gold_crypto_and_cash_have_no_country(cl, files):
    for name, instr, cls, isin in (("Pinco Physical Gold ETC", "Azione", "Azionario", "DE0000000016"), ("Pinco Bitcoin ETN", "Azione", "Azionario", "DE0000000024"),
                                   ("Conto", "Conto", "Liquidità", ""), ("Pinco Azionario Italia", "Fondo", "Azionario", "IT0000000015"), ("Pinco spa", "Azione", "Azionario", "IT0000000023")):
        aid = cl.post("/api/assets", json={"name": name, "instrument": instr, "asset_class": cls, "isin": isin, "price_source": "manual", "manual_price": 10}).json()["id"]
        cl.post("/api/transactions", json={"asset_id": aid, "date": "2026-02-02", "kind": "BUY", "quantity": 10, "price": 10})
    a = get(cl)
    for n, sector in (("Pinco Physical Gold ETC", "Materie prime"), ("Pinco Bitcoin ETN", "Criptovalute"), ("Conto", "Liquidità e monetario")):
        assert a[n]["method"] == "none" and a[n]["countries"] == a[n]["operations"] == {countries.NOWHERE: 1} and a[n]["sectors"] == {sector: 1}
    assert a["Pinco Azionario Italia"]["method"] == "missing" and a["Pinco Azionario Italia"]["countries"] == {"ND": 1}  # a fund, not an Italian company
    assert a["Pinco spa"]["countries"] == {"ITA": 1}
    assert cl.get("/api/exposure/overlap").json()["labels"] == []


def test_replication_can_be_set_by_hand(cl, files):
    send(cl, xlsx(POS, position(1, 100, "Pinco MSCI World ETF", "IE0000000075")))
    x = cl.get("/api/assets").json()[0]
    assert get(cl)[x["name"]]["method"] == "estimate"
    assert cl.put(f"/api/assets/{x['id']}", json={**x, "replication": "synthetic"}).status_code == 200
    assert get(cl)[x["name"]]["method"] == "index"


def test_uploaded_file_wins_and_companies_are_merged(cl, files):
    send(cl, xlsx(POS, position(1, 100, "Pinco MSCI World ETF", "IE0000000075"), position(1, 100, "Xtrackers MSCI Europe ETF", "IE0000000026")))
    aid = next(a["id"] for a in cl.get("/api/assets").json() if "World" in a["name"])
    csv = 'Fund Holdings as of,"21/Dec/2026"\n\nTicker,Name,Sector,Asset Class,Market Value,Weight (%),Location,Exchange,Market Currency\n' + \
        "".join(f'U{i},USA{i} INC,Information Technology,Equity,"1,000.00",12.5,United States,NASDAQ,USD\n' for i in range(6)) + \
        "N,OLANDA NV,Energy,Equity,1,25.00,Netherlands,Euronext,EUR\nEUR,EUR CASH,Cash and/or Derivatives,Cash,1,5.0,European Union,-,EUR\n"
    r = cl.post(f"/api/assets/{aid}/composition", files={"file": ("h.csv", csv.encode())})
    assert r.json() == {"count": 7}, r.text
    w = get(cl)["Pinco MSCI World ETF"]
    assert w["method"] == "upload" and names(w["countries"]) == {"Stati Uniti": .75, "Paesi Bassi": .25}
    h = cl.get("/api/exposure/holdings").json()
    top = h[0]
    assert top[0] == "Olanda" and top[4] == pytest.approx(120 * .75)  # half of one fund, a quarter of the other
    assert sum(x[4] for x in h) == pytest.approx(240)
    assert "compositions" in cl.get("/api/export").json()
    cl.delete(f"/api/assets/{aid}/composition")
    assert get(cl)["Pinco MSCI World ETF"]["method"] == "estimate"
    assert cl.post(f"/api/assets/{aid}/composition", files={"file": ("h.csv", b"ciao")}).status_code == 422


def test_bonds_and_download_failure(cl, files, monkeypatch):
    send(cl, xlsx(POS, position(1, 100, "Xtrackers MSCI Europe ETF", "IE0000000026")))
    cl.post("/api/assets", json={"name": "Titolo di Stato", "isin": "IT0000000007", "asset_class": "Obbligazionario", "instrument": "Obbligazione", "price_source": "fixed", "manual_price": 100, "price_mult": .01})
    aid = next(a["id"] for a in cl.get("/api/assets").json() if a["name"] == "Titolo di Stato")
    cl.post("/api/transactions", json={"asset_id": aid, "date": "2026-02-02", "kind": "BUY", "quantity": 1000, "price": 100})
    b = get(cl)["Titolo di Stato"]
    assert b["bond"] and names(b["countries"]) == {"Italia": 1}
    assert len(cl.get("/api/exposure/holdings?bonds=false").json()) + 1 == len(cl.get("/api/exposure/holdings").json())
    with db.cache() as c:
        c.execute("UPDATE compositions SET fetched_at=0")
    monkeypatch.setattr(exposure, "_download", lambda i: (_ for _ in ()).throw(OSError()))
    assert get(cl)["Xtrackers MSCI Europe ETF"]["method"] == "real"  # old copy still used


@pytest.fixture
def revenue(monkeypatch):
    table = {"U0": {"USA": .25, "CHN": .75}}
    monkeypatch.setattr(exposure, "_revenue", lambda: ({"USA": .5, "CHN": .3, "ITA": .2}, {"Tecnologia": .6}, table))
    exposure._estimate.cache_clear()
    yield
    exposure._estimate.cache_clear()


@pytest.mark.parametrize("row,bond,want", [
    (["Usa0", "U0", "USA", "Tecnologia"], False, {"USA": .25, "CHN": .75}),       # reported
    (["Usa1", "U1", "USA", "Tecnologia"], False, {"USA": .6, "CHN": .24, "ITA": .16}),  # median of the sector
    (["Ita", "I1", "ITA", "Finanza"], False, {"ITA": .75, "USA": .15625, "CHN": .09375}),
    (["Cin", "C1", "CHN", "Immobiliare"], False, {"CHN": .9, "USA": .1 * 5 / 7, "ITA": .1 * 2 / 7}),  # emerging: +.15, at most .9
    (["Olanda", "N1", "NLD", "Tecnologia"], False, {"NLD": .3, "USA": .35, "CHN": .21, "ITA": .14}),  # no GDP for the home country
    (["Boh", "", "ND", "Tecnologia"], False, {"ND": 1}),
    (["Usa0", "U0", "USA", "Tecnologia"], True, {"USA": 1})])
def test_operations_of_one_holding(revenue, row, bond, want):
    assert exposure.operations([*row, 1, "EUR"], bond) == pytest.approx(want)


def test_operations_of_the_portfolio(cl, files, revenue):
    send(cl, xlsx(POS, position(1, 100, "Pinco MSCI World ETF", "IE0000000075"), position(1, 100, "Pinco Misterioso ETF", "IE0000000067")))
    cl.post("/api/assets", json={"name": "Titolo di Stato", "isin": "IT0000000007", "asset_class": "Obbligazionario", "instrument": "Obbligazione", "price_source": "fixed", "manual_price": 100, "price_mult": .01})
    aid = next(a["id"] for a in cl.get("/api/assets").json() if a["name"] == "Titolo di Stato")
    cl.post("/api/transactions", json={"asset_id": aid, "date": "2026-02-02", "kind": "BUY", "quantity": 1000, "price": 100})
    a = get(cl)
    w = a["Pinco MSCI World ETF"]
    assert w["reported"] == pytest.approx(.16) and w["operations"]["USA"] == pytest.approx(.16 * .25 + .64 * .6 + .2 * .45 * .5)
    assert a["Titolo di Stato"]["operations"] == {"ITA": 1} and a["Titolo di Stato"]["reported"] == 0
    assert a["Pinco Misterioso ETF"]["operations"] == {"ND": 1}
    assert all(sum(x["operations"].values()) == pytest.approx(1) for x in a.values())


def test_revenue_file():
    gdp, us_home, table = exposure._revenue()
    d = json.loads((Path(exposure.__file__).parent / "revenue.json").read_text(encoding="utf-8"))
    assert sum(gdp.values()) == pytest.approx(1, abs=.001) and set(us_home) <= set(exposure.SECTORS)
    assert len(table) == sum(len(c["isin"]) for c in d["companies"])  # no ISIN in two companies
    assert all(sum(c["shares"].values()) == pytest.approx(1, abs=.005) and c["shares"].keys() <= countries.COUNTRIES.keys() for c in d["companies"])


def test_overlap_pairs(cl, files):
    send(cl, xlsx(POS, position(1, 300, "Pinco MSCI World ETF", "IE0000000075"), position(1, 200, "Altro MSCI World ETF", "IE0000000083"),
                  position(1, 100, "Xtrackers MSCI Europe ETF", "IE0000000026"), position(1, 50, "Pinco MSCI EM Asia Swap ETF", "IE0000000034")))
    o = cl.get("/api/exposure/overlap").json()
    found = [({o["names"][p["a"]].split()[0], o["names"][p["b"]].split()[0]}, round(p["share"], 4)) for p in o["pairs"]]
    assert found == [({"Altro", "Xtrackers"}, .2)]  # same index: one fund; nothing in common with Asia: left out
    assert [[o["names"][i].split()[0] for i in g] for g in o["same"]] == [["Altro", "Pinco"]]
    assert o["pairs"][0]["a"] < o["pairs"][0]["b"] and o["pairs"][0]["top"] == ["Olanda"]
    assert all(p["share"] == o["matrix"][p["a"]][p["b"]] for p in o["pairs"])


@pytest.mark.parametrize("n,label", [("iShares MSCI EM ex-China UCITS ETF", "MSCI Emerging Markets ex China"), ("iShares Core MSCI World UCITS ETF", "MSCI World"),
    ("X MSCI World Small Cap ETF", None), ("X MSCI World ex USA ETF", None), ("X MSCI Emerging Markets Latin America UCITS ETF", "MSCI EM Latin America"), ("X MSCI World Information Tech ETF", None), ("X MSCI EMU ETF", None)])
def test_index_from_name(n, label):
    i = exposure.index_of(n)
    assert (i and i[2]) == label


def test_funds_on_the_same_index_count_as_one(monkeypatch):
    def fund(i, value, rows):
        return {"id": i, "value": value, "symbol": f"F{i}", "name": f"Fondo {i}", "asset_class": "Azionario"}, {"method": "real", "rows": [[n, n, "FRA", "Industria", w, "EUR"] for n, w in rows]}
    same = [("a", .5), ("b", .5)]
    monkeypatch.setattr(exposure, "_load", lambda: [fund(1, 30, same), fund(2, 20, same), fund(3, 10, [("a", .4), ("c", .6)])])
    o = exposure.overlap()
    assert o["same"] == [[0, 1]] and [(p["a"], p["b"]) for p in o["pairs"]] == [(0, 2)]
