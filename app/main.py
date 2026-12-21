"""FastAPI server: JSON API + static single-page frontend. Run: python -m uvicorn app.main:app"""
import datetime as dt
import json
import os
import re
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import analytics, db, importer, prices

db.init()
app = FastAPI(title="Portafoglio")
STATIC = os.path.join(db.BASE_DIR, "static")

ASSET_FIELDS = ["isin", "name", "symbol", "proxy_symbol", "asset_class", "area", "region", "instrument",
                "currency", "price_source", "price_mult", "manual_price", "accrued", "notes"]


class Asset(BaseModel):
    isin: Optional[str] = ""
    name: str
    symbol: Optional[str] = ""
    proxy_symbol: Optional[str] = ""
    asset_class: Optional[str] = "Azionario"
    area: Optional[str] = "Sviluppati"
    region: Optional[str] = ""
    instrument: Optional[str] = "ETF"
    currency: Optional[str] = "EUR"
    price_source: Optional[str] = "yahoo"
    price_mult: Optional[float] = 1.0
    manual_price: Optional[float] = None
    accrued: Optional[float] = 0.0
    notes: Optional[str] = ""


class Tx(BaseModel):
    asset_id: int
    date: str
    kind: str
    quantity: float = 0
    price: float = 0
    fees: float = 0
    note: Optional[str] = ""


class ManualPrice(BaseModel):
    date: str
    price: float
    accrued: Optional[float] = None


class ImportReq(BaseModel):
    text: str
    date: Optional[str] = None
    preview: bool = True


class Component(BaseModel):
    chain: list[str]
    weight: float
    label: Optional[str] = None


class Portfolio(BaseModel):
    name: str
    components: list[Component]
    is_benchmark: bool = False


class BacktestReq(BaseModel):
    portfolios: list[Portfolio]
    start: Optional[str] = None
    end: Optional[str] = None
    rebalance: str = "none"
    rf: float = 0.02


class MCReq(BaseModel):
    components: Optional[list[Component]] = None
    years: float = 10
    initial: Optional[float] = None
    monthly: float = 0
    n: int = 5000
    method: str = "bootstrap"
    exp_return: Optional[float] = None
    exp_vol: Optional[float] = None
    inflation: float = 0.0
    start: Optional[str] = None
    rebalance: str = "Y"


def _clean(obj):
    """Make NaN/inf JSON-safe."""
    return json.loads(json.dumps(obj, default=str).replace("NaN", "null").replace("Infinity", "null"))


# ------------------------------------------------------------------ assets
@app.get("/api/assets")
def list_assets():
    return analytics.assets()


@app.post("/api/assets")
def create_asset(a: Asset):
    d = a.model_dump()
    aid = db.execute(f"INSERT INTO assets({','.join(ASSET_FIELDS)}) VALUES ({','.join('?' * len(ASSET_FIELDS))})",
                     tuple(d[k] for k in ASSET_FIELDS))
    return db.one("SELECT * FROM assets WHERE id=?", (aid,))


@app.put("/api/assets/{aid}")
def update_asset(aid: int, a: Asset):
    d = a.model_dump()
    db.execute(f"UPDATE assets SET {','.join(k + '=?' for k in ASSET_FIELDS)} WHERE id=?",
               tuple(d[k] for k in ASSET_FIELDS) + (aid,))
    return db.one("SELECT * FROM assets WHERE id=?", (aid,))


@app.delete("/api/assets/{aid}")
def delete_asset(aid: int):
    db.execute("DELETE FROM assets WHERE id=?", (aid,))
    return {"ok": True}


@app.post("/api/assets/{aid}/price")
def set_manual_price(aid: int, p: ManualPrice):
    db.execute("INSERT OR REPLACE INTO manual_prices(asset_id,date,price) VALUES (?,?,?)", (aid, p.date, p.price))
    latest = db.one("SELECT price FROM manual_prices WHERE asset_id=? ORDER BY date DESC LIMIT 1", (aid,))
    db.execute("UPDATE assets SET manual_price=? WHERE id=?", (latest["price"], aid))
    if p.accrued is not None:
        db.execute("UPDATE assets SET accrued=? WHERE id=?", (p.accrued, aid))
    return {"ok": True}


@app.get("/api/assets/{aid}/prices")
def manual_prices(aid: int):
    return db.rows("SELECT * FROM manual_prices WHERE asset_id=? ORDER BY date", (aid,))


@app.delete("/api/assets/{aid}/prices/{date}")
def delete_manual_price(aid: int, date: str):
    db.execute("DELETE FROM manual_prices WHERE asset_id=? AND date=?", (aid, date))
    return {"ok": True}


@app.get("/api/resolve")
def resolve(q: str, price: Optional[float] = None):
    out = []
    q = q.strip().upper()
    if re.match(r"^[A-Z]{2}[A-Z0-9]{9}\d$", q):
        for b in prices.bond_candidates(q, price):
            out.append({"symbol": "BIT:" + b["isin"], "last": b["price"], "currency": "EUR",
                        "desc": b["desc"] + " (Borsa Italiana)", "bond": True})
    return out + prices.resolve(q)


# ------------------------------------------------------------------ transactions
@app.get("/api/transactions")
def list_tx():
    return db.rows("SELECT t.*, a.name AS asset_name, a.symbol FROM transactions t JOIN assets a ON a.id=t.asset_id "
                   "ORDER BY t.date DESC, t.id DESC")


def _check_tx(t: Tx):
    if t.kind not in ("BUY", "SELL", "DIV"):
        raise HTTPException(400, "kind deve essere BUY, SELL o DIV")
    try:
        dt.date.fromisoformat(t.date)
    except ValueError:
        raise HTTPException(400, "data non valida (AAAA-MM-GG)")


@app.post("/api/transactions")
def create_tx(t: Tx):
    _check_tx(t)
    tid = db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note) VALUES (?,?,?,?,?,?,?)",
                     (t.asset_id, t.date, t.kind, t.quantity, t.price, t.fees, t.note))
    return db.one("SELECT * FROM transactions WHERE id=?", (tid,))


@app.put("/api/transactions/{tid}")
def update_tx(tid: int, t: Tx):
    _check_tx(t)
    db.execute("UPDATE transactions SET asset_id=?,date=?,kind=?,quantity=?,price=?,fees=?,note=? WHERE id=?",
               (t.asset_id, t.date, t.kind, t.quantity, t.price, t.fees, t.note, tid))
    return db.one("SELECT * FROM transactions WHERE id=?", (tid,))


@app.delete("/api/transactions/{tid}")
def delete_tx(tid: int):
    db.execute("DELETE FROM transactions WHERE id=?", (tid,))
    return {"ok": True}


# ------------------------------------------------------------------ import / export
@app.post("/api/import")
def import_statement(r: ImportReq):
    return importer.reconcile(r.text, r.date or analytics.today(), preview=r.preview)


@app.get("/api/export")
def export():
    data = {k: db.rows(f"SELECT * FROM {k}") for k in ("assets", "transactions", "manual_prices", "snapshots")}
    return JSONResponse(data, headers={"Content-Disposition": "attachment; filename=portafoglio-backup.json"})


@app.post("/api/restore")
def restore(data: dict):
    with db.conn() as c:
        for k in ("manual_prices", "transactions", "snapshots", "assets"):
            c.execute(f"DELETE FROM {k}")
        for k in ("assets", "transactions", "manual_prices", "snapshots"):
            for row in data.get(k, []):
                cols = list(row)
                c.execute(f"INSERT INTO {k}({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                          tuple(row[x] for x in cols))
    return {"ok": True}


@app.get("/api/transactions.csv", response_class=PlainTextResponse)
def tx_csv():
    rows = list_tx()
    lines = ["data;titolo;isin;tipo;quantita;prezzo;commissioni;note"]
    for r in rows:
        a = db.one("SELECT isin FROM assets WHERE id=?", (r["asset_id"],)) or {}
        lines.append(";".join(str(x).replace(";", ",") for x in
                              (r["date"], r["asset_name"], a.get("isin", ""), r["kind"], r["quantity"], r["price"],
                               r["fees"], r["note"] or "")))
    return PlainTextResponse("\n".join(lines), headers={"Content-Disposition": "attachment; filename=movimenti.csv"})


# ------------------------------------------------------------------ analytics
@app.get("/api/portfolio")
def get_portfolio(force: bool = False):
    return _clean(analytics.portfolio(force=force))


@app.get("/api/performance")
def get_performance(start: Optional[str] = None, end: Optional[str] = None, benchmark: Optional[str] = None):
    return _clean(analytics.performance(start, end, benchmark))


@app.get("/api/benchmarks")
def benchmarks():
    return analytics.BENCHMARKS


@app.get("/api/components")
def components():
    return _clean(analytics.current_components())


@app.post("/api/backtest")
def run_backtest(r: BacktestReq):
    ports = [{"name": p.name, "is_benchmark": p.is_benchmark, "components": [c.model_dump() for c in p.components]}
             for p in r.portfolios]
    return _clean(analytics.backtest(ports, r.start, r.end, r.rebalance, r.rf))


@app.get("/api/correlation")
def get_correlation(start: Optional[str] = None):
    return _clean(analytics.correlation(analytics.current_components(), start))


@app.post("/api/montecarlo")
def run_mc(r: MCReq):
    comps = [c.model_dump() for c in r.components] if r.components else analytics.current_components()
    initial = r.initial
    if initial is None:
        initial = analytics.portfolio()["totals"]["value"] or 10000
    return _clean(analytics.montecarlo(comps, r.years, initial, r.monthly, min(r.n, 20000), r.method,
                                       r.exp_return, r.exp_vol, r.inflation, start=r.start, rebalance=r.rebalance))


@app.post("/api/refresh")
def refresh():
    syms = set()
    for a in analytics.assets():
        syms.update(analytics.full_chain(a))
    for b in analytics.BENCHMARKS:
        for c in b["components"]:
            syms.update(c["chain"])
    prices.ensure_history(list(syms), force=True)
    return get_portfolio(force=True)


# ------------------------------------------------------------------ frontend
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))
