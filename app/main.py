"""FastAPI server: JSON API + static single-page frontend. Run: python -m uvicorn app.main:app

Local mode (default): data in data/portfolio.db, no login, answers only to this computer.
Cloud mode (FIREBASE_PROJECT_ID set): Firebase login required, data encrypted in the user's Firestore documents.
In cloud mode people may also enter as guests, without an account: their data stays in their browser (guest.py)."""
import contextlib
import datetime as dt
import hashlib
import html
import json
import logging
import os
import re
import sqlite3
import threading
import time
from typing import Annotated, Literal, Optional

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, NonNegativeInt, TypeAdapter, ValidationError
from starlette.formparsers import MultiPartParser
from starlette.routing import Match
from starlette.staticfiles import NotModifiedResponse

from . import analytics, cloud, db, demo, exposure, frontier, guest, importer, insights, lang, ledger, prices, readers, share, vault
from .lang import T

cloud.check_config()
if cloud.enabled():
    vault.check_config()
    logging.getLogger("uvicorn.access").disabled = True  # addresses of the calls contain emails and ISINs
db.init(local=not cloud.enabled())
app = FastAPI(title="Portafoglio", docs_url=None, redoc_url=None, openapi_url=None)
STATIC = os.path.join(db.BASE_DIR, "static")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
MAX_UPLOAD = 5 * 1024 * 1024
MAX_BODY = 12 * 1024 * 1024  # a whole request: more than one file, or a backup
MultiPartParser.spool_max_size = MAX_BODY  # an uploaded file stays in memory: above 1 MB it would go to the disk

CSP = "; ".join([
    "default-src 'none'", "base-uri 'none'", "form-action 'self'", "frame-ancestors 'none'",
    "script-src 'self' https://cdn.plot.ly/plotly-cartesian-2.35.2.min.js https://cdn.plot.ly/plotly-geo-2.35.2.min.js "
    "https://www.gstatic.com/firebasejs/ https://apis.google.com",
    "style-src 'self' 'unsafe-inline'", "font-src 'self'",
    "img-src 'self' data: blob:",
    "connect-src 'self' https://cdn.plot.ly https://identitytoolkit.googleapis.com https://securetoken.googleapis.com",
    f"frame-src https://{cloud.AUTH_DOMAIN}" if cloud.enabled() else "frame-src 'none'",
])


def _hostname(netloc):
    try:
        return urlsplit("//" + netloc).hostname
    except ValueError:
        return None


app.add_middleware(guest.Door, may=lambda scope: any(r.matches(scope)[0] is Match.FULL for r in api.routes))  # added first: it runs after guard


@app.middleware("http")
async def guard(request: Request, call_next):
    lang.current.set(lang.pick(request.headers.get("accept-language")))
    if not cloud.enabled():
        # without a login only this computer may enter: also blocks a deploy with missing settings
        # and other websites open in the same browser
        origin = request.headers.get("origin")
        if (_hostname(request.headers.get("host", "")) not in LOCAL_HOSTS
                or (origin and _hostname(urlsplit(origin).netloc) not in LOCAL_HOSTS)):
            return JSONResponse({"detail": T("Modalità locale: accesso solo da questo computer. Per l'uso online configura Firebase (vedi README).")}, 403)
    path, caller = request.url.path, None
    try:
        size = request.headers.get("content-length", "")
        if "transfer-encoding" in request.headers or (size and not (size.isdigit() and int(size) <= MAX_BODY)):  # browsers always declare the size
            raise HTTPException(413, T("Dati troppo grandi: massimo 12 MB per volta"))
        if cloud.enabled() and path != "/healthz":  # Render's health check must always pass
            addr = cloud.address(request.headers, request.client and request.client.host)
            if path == "/api/config":
                cloud.limit_address(addr)  # every visitor asks it once: with the limit for strangers an office could not open the page
            elif path == "/api/guest":
                cloud.limit_guest(addr)
                request.state.address = addr
            elif path.startswith("/api/"):  # every other call, existing or not, needs a login
                caller = await run_in_threadpool(cloud.enter, request.headers.get("authorization"), addr,
                                                 path in ("/api/me", "/api/account") or path.startswith("/api/admin/"))
            else:
                cloud.limit_address(addr)
        request.state.caller = caller
        resp = await call_next(request)
    except HTTPException as e:  # raised here in the middleware, FastAPI does not turn it into a response
        resp = JSONResponse({"detail": e.detail}, e.status_code, e.headers)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    if not path.startswith("/static/"):
        resp.headers.add_vary_header("Accept-Language" + (", Accept-Encoding" if resp.status_code == 304 else ""))  # GZip adds its own only with a body
    if caller:
        resp.headers.update(cloud.quota_headers(caller.email))
    if cloud.enabled():
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    elif path.startswith("/static/dist/") and resp.status_code in (200, 304):  # the name changes with the content
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)


def _open_cloud(caller):
    data, state = vault.load(caller.uid, caller.token)
    c = db.open_memory()
    db.load(c, data)
    c.commit()
    return c, state


class SessionRoute(APIRoute):
    """Every /api route: open the user's data, save it (once) only if it changed."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def wrapped(request: Request):
            tables = request.scope.get("guest")  # set only by guest.Door
            async with guest.place() if tables is not None else contextlib.nullcontext():
                return await answer(request, tables)

        async def answer(request, tables):
            caller = None
            if tables is not None:
                c, sent = await run_in_threadpool(guest.open_memory, tables)
            elif cloud.enabled():
                caller = request.state.caller  # checked in guard
                c, state = await run_in_threadpool(_open_cloud, caller)
            else:
                c = db.open_local()
            try:
                before = c.total_changes
                with db.session(c, guest=tables is not None) as s:
                    demo.guard(request.method, request.url.path)
                    resp = await handler(request)
                if s.discard or c.total_changes == before:
                    return resp
                if caller:
                    await run_in_threadpool(vault.save, caller.uid, caller.token, db.dump(c), state)
                elif s.guest:
                    return await run_in_threadpool(guest.answer, resp, db.dump(c), sent)
                return resp
            finally:
                c.close()
        return wrapped


api = APIRouter(route_class=SessionRoute)


@app.exception_handler(ledger.LedgerError)
@app.exception_handler(readers.ReadError)
async def user_error(request, exc):
    return JSONResponse({"detail": str(exc)}, 422)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/config")
def config():
    if not cloud.enabled():
        return {"firebase": None}
    return {"firebase": {"apiKey": cloud.API_KEY, "authDomain": cloud.AUTH_DOMAIN, "projectId": cloud.PROJECT},
            "passwords": cloud.PASSWORDS, "guest": cloud.guests_allowed()}


# ------------------------------------------------------------------ account and admin: never under SessionRoute, they open no portfolio
@app.get("/api/me")
def me(request: Request):
    caller = request.state.caller
    if not caller:  # local mode
        return {"email": None, "role": "user", "quota": None}
    used, limit = cloud.quota(caller.email)
    out = {"email": caller.email, "role": caller.role, "quota": {"used": used, "limit": limit}}
    if caller.role == "admin":
        try:
            out["tickets"] = cloud.manual_tickets(caller.token)
        except HTTPException:  # only a badge: the admin must be able to enter anyway
            pass
    return out


@app.delete("/api/account")
def delete_account(request: Request):
    """Delete the caller's data and, unless admin, their entry in `allowed`. The page then deletes the Firebase login."""
    if not cloud.enabled():
        raise HTTPException(404, T("L'account esiste solo nella versione online"))
    caller = request.state.caller
    if time.time() - caller.auth_time > cloud.FRESH:
        raise HTTPException(428, T("Per eliminare l'account accedi di nuovo: nulla è stato eliminato"))
    # an admin keeps the entry: without any admin nobody could let people in from the app
    mine = [] if caller.role == "admin" else [cloud.entry_name(caller.email)]
    try:
        vault.delete(caller.uid, caller.token, db.TABLES, mine)
    finally:  # also after a failure: a lost answer may hide a deletion that did happen
        cloud.forget(caller.uid, caller.email)
    return {"access_removed": bool(mine)}


def _admin(request: Request):
    if not cloud.enabled():
        raise HTTPException(404, T("Gli utenti si gestiscono solo nella versione online"))
    if request.state.caller.role != "admin":
        raise HTTPException(403, T("Serve un account amministratore"))
    return request.state.caller


admin = APIRouter(prefix="/api/admin", dependencies=[Depends(_admin)])


class Member(BaseModel):
    role: Literal["user", "admin"]
    status: Literal["active", "blocked"]
    daily: Optional[int] = Field(None, ge=1, le=5000)  # None = the default limit


@admin.get("/users")
def admin_users(caller=Depends(_admin)):
    return cloud.list_users(caller.token)


@admin.put("/users/{email}")
def admin_set(email: str, m: Member, caller=Depends(_admin)):
    email = cloud.clean_email(email)
    if email == caller.email and (m.role, m.status) != ("admin", "active"):
        raise HTTPException(400, T("Non puoi bloccare o declassare il tuo account"))
    return cloud.set_user(caller.token, email, m.model_dump())


@admin.delete("/users/{email}")
def admin_remove(email: str, caller=Depends(_admin)):
    email = cloud.clean_email(email)
    if email == caller.email:
        raise HTTPException(400, T("Non puoi rimuovere il tuo account"))
    cloud.remove_user(caller.token, email)
    return {"ok": True}


@admin.post("/users/{email}/reset")
def admin_reset(email: str):
    cloud.reset_user(cloud.clean_email(email))
    return {"ok": True}


# ------------------------------------------------------------------ tickets: instruments we cannot price yet
class Ticket(BaseModel):
    isin: str


class TicketSymbol(BaseModel):
    symbol: Optional[str]


def _online(request: Request):
    if not cloud.enabled():
        raise HTTPException(404, T("Le segnalazioni esistono solo nella versione online"))
    return request.state.caller


@app.post("/api/tickets")
def report_ticket(t: Ticket, caller=Depends(_online)):
    ticket = cloud.open_ticket(caller.token, caller.email, cloud.clean_isin(t.isin))
    return {k: ticket[k] for k in ("isin", "status", "symbol", "new")}


@admin.get("/tickets")
def admin_tickets(caller=Depends(_admin)):
    return cloud.list_tickets(caller.token)


@admin.post("/tickets/retry")
def admin_retry(caller=Depends(_admin)):
    return cloud.retry_tickets(caller.token, importer.find_symbol)


@admin.put("/tickets/{isin}")
def admin_set_ticket(isin: str, t: TicketSymbol, caller=Depends(_admin)):
    isin, symbol = cloud.clean_isin(isin), t.symbol
    if symbol is not None:
        symbol = symbol.strip().upper()
        if not re.fullmatch(r"[A-Z0-9.:^=-]{1,20}", symbol) or not prices._load_quote(symbol):
            raise HTTPException(422, T("Nessuna quotazione trovata per questo simbolo: controllalo e riprova"))
    return cloud.set_ticket(caller.token, isin, symbol)


@admin.delete("/tickets/{isin}")
def admin_remove_ticket(isin: str, caller=Depends(_admin)):
    cloud.remove_ticket(caller.token, cloud.clean_isin(isin))
    return {"ok": True}


def _ticket_symbol(request, isin):
    """Symbol of a solved ticket, "" if there is none."""
    if not request.state.caller:  # local mode, or a guest
        return ""
    try:
        ticket = cloud.get_ticket(request.state.caller.token, cloud.clean_isin(isin))
    except HTTPException:  # not an ISIN, or tickets not readable: the asset is saved anyway
        return ""
    return ticket["symbol"] or "" if ticket and ticket["status"] == "done" else ""


ASSET_FIELDS = ["isin", "name", "symbol", "proxy_symbol", "asset_class", "area", "region", "instrument",
                "currency", "price_source", "price_mult", "manual_price", "accrued", "notes", "replication",
                "ter", "tax_rate", "coupon", "coupon_freq"]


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
    replication: Optional[str] = ""
    ter: Optional[float] = Field(None, ge=0, le=10)
    tax_rate: Optional[float] = Field(None, ge=0, le=100)
    coupon: Optional[str] = ""
    coupon_freq: Literal[1, 2, 4] = 2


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


class Strategy(BaseModel):
    name: str
    targets: dict[str, float]
    proxies: Optional[dict[str, Annotated[list[str], Field(min_length=1, max_length=5)]]] = None  # price history for regions without owned assets, only to compare


class Columns(BaseModel):
    kind: Literal["orders", "positions"]
    head: int = Field(ge=-1)  # header row, -1 = none
    cols: Optional[dict[str, NonNegativeInt]] = None  # field -> column; None = guess from the header


class Component(BaseModel):
    chain: list[str]
    weight: float
    label: Optional[str] = None
    group: Optional[str] = None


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
    band: float = Field(0.05, ge=0, le=1)
    band_rel: float = Field(0.25, ge=0, le=10)
    initial: float = Field(10000, gt=0, le=1e9)
    monthly: float = Field(0, ge=0, le=1e7)
    inflation: float = Field(0, ge=-0.05, le=0.5)
    rolls: bool = True
    own_only: bool = False  # no substitutes for the years before the first price


class Payment(BaseModel):
    asset_id: int
    key: dt.date
    date: dt.date
    net: float = Field(gt=0, le=1e9)


class Skip(BaseModel):
    asset_id: int
    key: dt.date


class InvestReq(BaseModel):
    amount: float = Field(gt=0, le=1e9)
    min_order: float = Field(0, ge=0)
    targets: dict[str, float]


class MCReq(BaseModel):
    components: Optional[list[Component]] = None
    years: float = Field(10, gt=0, le=60)
    initial: Optional[float] = None
    monthly: float = 0
    n: int = 5000
    method: str = "bootstrap"
    exp_return: Optional[float] = None
    exp_vol: Optional[float] = None
    inflation: float = 0.0
    start: Optional[str] = None
    rebalance: str = "Y"
    own_only: bool = False


def _clean(obj):
    """Make NaN/inf JSON-safe."""
    return Response(json.dumps(obj, default=str, ensure_ascii=False, separators=(",", ":")).replace("NaN", "null").replace("Infinity", "null"), media_type="application/json")


# ------------------------------------------------------------------ assets
@api.get("/api/assets")
def list_assets():
    return analytics.assets()


def _check_asset(a: Asset):
    if a.price_source not in ("yahoo", "manual", "fixed"):
        raise HTTPException(400, T("fonte prezzo non valida"))
    if (a.replication or "") not in ("", "physical", "synthetic"):
        raise HTTPException(400, T("replica non valida"))
    if a.price_source == "fixed" and not (a.manual_price and a.manual_price > 0):
        raise HTTPException(400, T("con il prezzo fisso serve il prezzo (es. 100)"))
    try:
        insights.coupon_steps(a.coupon)
    except ValueError:
        raise HTTPException(400, T("cedola non leggibile: scrivi per esempio 2 fino al 15/06/2029; 3"))


@api.post("/api/assets")
def create_asset(a: Asset, request: Request):
    _check_asset(a)
    if a.isin and not a.symbol and a.price_source == "yahoo":  # manual and fixed prices are the user's choice
        a.symbol = _ticket_symbol(request, a.isin)
        if a.symbol.startswith("BIT:"):  # quoted in % of the nominal value
            a.price_mult = 0.01
    d = a.model_dump()
    aid = db.execute(f"INSERT INTO assets({','.join(ASSET_FIELDS)}) VALUES ({','.join('?' * len(ASSET_FIELDS))})",
                     tuple(d[k] for k in ASSET_FIELDS))
    return db.one("SELECT * FROM assets WHERE id=?", (aid,))


@api.put("/api/assets/{aid}")
def update_asset(aid: int, a: Asset):
    _check_asset(a)
    d = a.model_dump()
    db.execute(f"UPDATE assets SET {','.join(k + '=?' for k in ASSET_FIELDS)} WHERE id=?",
               tuple(d[k] for k in ASSET_FIELDS) + (aid,))
    return db.one("SELECT * FROM assets WHERE id=?", (aid,))


@api.delete("/api/assets/{aid}")
def delete_asset(aid: int):
    db.execute("DELETE FROM assets WHERE id=?", (aid,))
    return {"ok": True}


@api.post("/api/assets/{aid}/price")
def set_manual_price(aid: int, p: ManualPrice):
    db.execute("INSERT OR REPLACE INTO manual_prices(asset_id,date,price) VALUES (?,?,?)", (aid, p.date, p.price))
    latest = db.one("SELECT price FROM manual_prices WHERE asset_id=? ORDER BY date DESC LIMIT 1", (aid,))
    db.execute("UPDATE assets SET manual_price=? WHERE id=?", (latest["price"], aid))
    if p.accrued is not None:
        db.execute("UPDATE assets SET accrued=? WHERE id=?", (p.accrued, aid))
    return {"ok": True}


@api.get("/api/assets/{aid}/prices")
def manual_prices(aid: int):
    return db.rows("SELECT * FROM manual_prices WHERE asset_id=? ORDER BY date", (aid,))


@api.delete("/api/assets/{aid}/prices/{date}")
def delete_manual_price(aid: int, date: str):
    db.execute("DELETE FROM manual_prices WHERE asset_id=? AND date=?", (aid, date))
    return {"ok": True}


@api.get("/api/resolve")
def resolve(q: str, price: Optional[float] = None):
    out = []
    q = q.strip().upper()
    if re.match(r"^[A-Z]{2}[A-Z0-9]{9}\d$", q):
        for b in prices.bond_candidates(q, price):
            out.append({"symbol": "BIT:" + b["isin"], "last": b["price"], "currency": "EUR",
                        "desc": b["desc"] + " (Borsa Italiana)", "bond": True})
    try:
        return out + prices.resolve(q, strict=not out)
    except prices.NoAnswer:
        raise HTTPException(502, T("Yahoo Finance non risponde, quindi non sappiamo se il titolo esiste. Riprova tra qualche minuto"))


@api.get("/api/details")
def details(symbol: str):
    symbol = symbol.strip().upper()
    if not prices.SYMBOL.fullmatch(symbol):
        raise HTTPException(400, T("simbolo non valido"))
    return prices.details(symbol)


# ------------------------------------------------------------------ transactions
@api.get("/api/transactions")
def list_tx():
    return db.rows("SELECT t.*, a.name AS asset_name, a.symbol FROM transactions t JOIN assets a ON a.id=t.asset_id "
                   "ORDER BY t.date DESC, t.id DESC")


def _check_tx(t: Tx):
    if not db.one("SELECT 1 AS x FROM assets WHERE id=?", (t.asset_id,)):
        raise HTTPException(400, T("titolo inesistente"))
    if t.kind != "DIV" and (t.quantity <= 0 or t.price <= 0):
        raise HTTPException(400, T("quantità e prezzo devono essere maggiori di zero"))
    if t.kind not in ("BUY", "SELL", "DIV"):
        raise HTTPException(400, T("kind deve essere BUY, SELL o DIV"))
    try:
        dt.date.fromisoformat(t.date)
    except ValueError:
        raise HTTPException(400, T("data non valida (AAAA-MM-GG)"))


def _check_held(tid):
    """After the opening balances are computed. The error also takes back what was written."""
    if tid in analytics.oversold():
        raise HTTPException(400, T("in quella data non hai abbastanza pezzi da vendere: controlla data e quantità, oppure registra prima l'acquisto"))


@api.post("/api/transactions")
def create_tx(t: Tx):
    _check_tx(t)
    tid = db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note) VALUES (?,?,?,?,?,?,?)",
                     (t.asset_id, t.date, t.kind, t.quantity, t.price, t.fees, t.note))
    ledger.rebuild()
    _check_held(tid)
    return db.one("SELECT * FROM transactions WHERE id=?", (tid,))


def _own_tx(tid):
    """The transaction; if it is a computed row, from now on it belongs to the user."""
    t = db.one("SELECT * FROM transactions WHERE id=?", (tid,))
    if t is None:
        raise HTTPException(404, T("movimento non trovato: ricarica la pagina"))
    if t["source"] in ledger.DERIVED:
        ledger.detach(t["asset_id"])


@api.put("/api/transactions/{tid}")
def update_tx(tid: int, t: Tx):
    _check_tx(t)
    _own_tx(tid)
    db.execute("UPDATE transactions SET asset_id=?,date=?,kind=?,quantity=?,price=?,fees=?,note=? WHERE id=?",
               (t.asset_id, t.date, t.kind, t.quantity, t.price, t.fees, t.note, tid))
    ledger.rebuild()
    _check_held(tid)
    return db.one("SELECT * FROM transactions WHERE id=?", (tid,))


@api.delete("/api/transactions/{tid}")
def delete_tx(tid: int):
    _own_tx(tid)
    db.execute("DELETE FROM transactions WHERE id=?", (tid,))
    ledger.rebuild()
    return {"ok": True}


# ------------------------------------------------------------------ import / export
def _iso(s, default=None):
    if not s:
        return default
    try:
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        raise HTTPException(400, T("data non valida (AAAA-MM-GG)"))


@api.get("/api/settings")
def get_settings():
    pages = db.one("SELECT value FROM settings WHERE key='pages'")  # personal pages: part of the user's data, not of the code
    return {"opening_date": ledger.opening_date(), "strategies": _strategies(), "pages": json.loads(pages["value"]) if pages else [],
            **demo.state()}


# ------------------------------------------------------------------ first access and sample portfolio
@api.post("/api/welcome")
def welcome_answered():
    demo.answered()
    return {"ok": True}


@api.post("/api/demo")
def load_demo():
    demo.load()
    return {"ok": True}


@api.delete("/api/demo")
def remove_demo():
    demo.remove()
    return {"ok": True}


def _strategies():
    v = {r["key"]: json.loads(r["value"]) for r in db.rows("SELECT * FROM settings WHERE key IN ('strategies','targets')")}
    if "strategies" in v:
        return v["strategies"]
    return [{"name": "Desiderata", "targets": v["targets"]}] if v.get("targets") else []  # saved before the copies existed


@api.put("/api/strategies")
def set_strategies(items: list[Strategy]):
    """All the desired allocations: weight (%) by region. Regions left out (e.g. bonds) are outside the strategy."""
    given = ("Attuale", "Attuale senza obbligazioni", "Laboratorio")
    reserved = {x.lower() for x in given} | {b["name"].lower() for b in analytics.BENCHMARKS}
    # a name saved before the translations existed stays valid, or nothing else could be saved
    reserved |= {x.lower() for names in lang.each(lambda: [*map(lang.label, given)]) for x in names} - {s["name"].lower() for s in _strategies()}
    seen = set()
    if len(items) > 6:
        raise HTTPException(400, T("massimo 6 desiderate"))
    for s in items:
        s.name = s.name.strip()
        if not 0 < len(s.name) <= 40 or s.name.lower() in reserved | seen:
            raise HTTPException(400, T("nome vuoto, troppo lungo o già usato: {0}", repr(s.name[:40])))
        seen.add(s.name.lower())
        tot = sum(s.targets.values())
        if any(not 0 <= v <= 100 for v in s.targets.values()) or abs(tot - 100) > 0.05:
            raise HTTPException(400, T("{0}: i pesi devono sommare a 100% (ora {1}%)", s.name, lang.number(f"{tot:.2f}")))
        s.proxies = {k: ch for k, ch in (s.proxies or {}).items() if k in s.targets} or None
        if any(not re.fullmatch(r"[A-Z0-9.:^=-]{1,20}", c) for ch in (s.proxies or {}).values() for c in ch):
            raise HTTPException(400, T("{0}: simboli non validi", s.name))
    out = [s.model_dump(exclude_none=True) for s in items]
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('strategies',?)", (json.dumps(out),))
    db.execute("DELETE FROM settings WHERE key='targets'")
    return out


@api.post("/api/import")
def import_files(request: Request, files: list[UploadFile] = File(default=[]), text: str = Form(""), date: str = Form(""),
                 opening: str = Form(""), mapping: str = Form("{}"), columns: str = Form("[]"),
                 preview: bool = Form(True)):
    """Files and/or pasted text. With preview the same work is done and then thrown away.
    columns: one item per file (then the pasted text), null = automatic."""
    sources = []
    for f in files:
        data = f.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, T("{0}: file troppo grande (massimo 5 MB)", f.filename))
        sources.append((f.filename or "file", data))
    if text.strip():
        sources.append((T("testo incollato"), text.encode()))
    if not sources:
        raise HTTPException(400, T("Scegli almeno un file"))
    try:
        names = json.loads(mapping)
        assert isinstance(names, dict)
    except (ValueError, AssertionError):
        raise HTTPException(400, T("abbinamenti non validi"))
    try:
        chosen = TypeAdapter(list[Optional[Columns]]).validate_json(columns)
    except ValidationError:
        raise HTTPException(400, T("colonne non valide"))
    orders, positions, tables = [], [], []
    for i, (name, data) in enumerate(sources):
        manual = chosen[i].model_dump() if i < len(chosen) and chosen[i] else None
        if share.is_shared(readers.text_rows(readers.decode(data.split(b"\n", 1)[0][:2000]))):  # somebody else's holdings must never enter the user's
            raise HTTPException(400, T("{0}: è un portafoglio condiviso, non un file del broker: nessuna modifica", name))
        o, p, table = readers.read_file(name, data, manual)
        if table["error"] and not preview:
            raise HTTPException(400, f"{name}: {table['error']}")
        orders.append(o)
        tables.append(table)
        if p and positions:
            raise HTTPException(400, T("Carica un solo estratto del portafoglio alla volta: ognuno ha la sua data"))
        positions = positions or p
    db.current().discard = preview
    return _clean({**importer.run(orders, positions, _iso(date, analytics.today()), names, _iso(opening),
                                    known=lambda isin: _ticket_symbol(request, isin)),
                   "preview": preview, "files": tables})


@api.get("/api/export")
def export():
    return JSONResponse(db.dump(db.current().conn),
                        headers={"Content-Disposition": "attachment; filename=portafoglio-backup.json"})


@api.post("/api/restore")
def restore(data: dict):
    if not isinstance(data.get("assets"), list):
        raise HTTPException(400, T("non è un backup di questa app"))
    try:
        db.load(db.current().conn, data)
        if not all(isinstance(p["cards"], list) for p in get_settings()["pages"]):  # bad settings would lock the owner out at the next start
            raise ValueError
    except (sqlite3.Error, TypeError, AttributeError, ValueError, KeyError, OverflowError):
        raise HTTPException(400, T("backup danneggiato: nessuna modifica"))
    return {"ok": True}


@api.get("/api/transactions.csv", response_class=PlainTextResponse)
def tx_csv():
    isin = {a["id"]: a["isin"] or "" for a in analytics.assets()}
    n = str if lang.current.get() == "it" else lang.number  # Italian files keep the dot they always had
    rows = [T("data;titolo;isin;tipo;quantita;prezzo;commissioni;note").split(";")]
    rows += [[r["date"], r["asset_name"], isin[r["asset_id"]], r["kind"], n(r["quantity"]), n(r["price"]), n(r["fees"]), " ".join((r["note"] or "").split())] for r in list_tx()]
    return PlainTextResponse(share.text(rows, "\n").removesuffix("\n"), headers={"Content-Disposition": "attachment; filename=movimenti.csv"})


@api.get("/api/share")
def share_table(amounts: bool = False):
    r = share.table(amounts)
    return {**r, "name": "esempio-" + r["name"]} if demo.ids() else r


class FrontierPortfolio(BaseModel):
    name: str = Field(max_length=60)
    weights: dict[str, float]


class FrontierReq(BaseModel):
    components: Optional[list[Component]] = Field(None, max_length=60)
    portfolios: Optional[list[FrontierPortfolio]] = Field(None, max_length=12)
    by_region: bool = False  # only when components is omitted
    min_w: float = Field(0, ge=0, le=1)
    max_w: float = Field(1, ge=0, le=1)
    limits: Optional[dict[str, tuple[float, float]]] = None
    rf: float = Field(0.02, ge=-0.05, le=0.5)
    start: Optional[dt.date] = None
    n: int = Field(300, ge=0, le=1000)
    shrink: bool = True
    own_only: bool = False


@api.post("/api/frontier")
def run_frontier(r: FrontierReq):
    if db.guest():
        r.n = min(r.n, 300)
    if r.components:
        comps = [c.model_dump() for c in r.components]
        guest.check_size([comps])
    else:
        comps = analytics.current_components()
        if r.by_region:
            region = {a["id"]: a["region"] or "n/d" for a in analytics.assets()}
            comps = [{**c, "group": region[c["asset_id"]]} for c in comps]
    ports = [p.model_dump() for p in r.portfolios] if r.portfolios else None
    try:
        with _heavy:
            return _clean(frontier.frontier(comps, ports, r.min_w, r.max_w, r.limits, r.rf, r.start and r.start.isoformat(), r.n, r.shrink, own_only=r.own_only))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ------------------------------------------------------------------ look-through exposure
@api.get("/api/exposure")
def get_exposure():
    return _clean(exposure.summary())


@api.get("/api/exposure/holdings")
def get_holdings(asset: Optional[int] = None, bonds: bool = True):
    return _clean(exposure.holdings(asset, bonds))


@api.get("/api/exposure/overlap")
def get_overlap():
    return exposure.overlap()


@api.post("/api/assets/{aid}/composition")
def upload_composition(aid: int, file: UploadFile = File(...)):
    if not db.one("SELECT 1 AS x FROM assets WHERE id=?", (aid,)):
        raise HTTPException(404, T("titolo inesistente"))
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, T("file troppo grande (massimo 5 MB)"))
    try:
        return exposure.upload(aid, file.filename or "file", data)
    except readers.ReadError:
        raise
    except Exception:
        raise HTTPException(422, T("file non leggibile: usa il CSV o l'Excel (.xlsx) dell'emittente"))


@api.delete("/api/assets/{aid}/composition")
def delete_composition(aid: int):
    db.execute("DELETE FROM compositions WHERE asset_id=?", (aid,))
    return {"ok": True}


# ------------------------------------------------------------------ analytics
@api.get("/api/portfolio")
def get_portfolio(force: bool = False):
    return _clean({**analytics.portfolio(force=force), "demo": bool(demo.ids())})


@api.get("/api/income")
def get_income(months: int = Query(12, ge=1, le=360)):
    return _clean(insights.income(months))


@api.get("/api/income/due")
def income_due():
    return _clean(insights.due())


@api.post("/api/income/confirm")
def income_confirm(items: list[Payment]):
    """Records only the money received, net of tax: never a purchase."""
    for p in items:
        if p.date > dt.date.today():
            raise HTTPException(400, T("la data dell'incasso è nel futuro"))
        if not db.one("SELECT 1 AS x FROM assets WHERE id=?", (p.asset_id,)):
            raise HTTPException(400, T("titolo inesistente"))
        ext = f"inc:{p.key}"
        if db.one("SELECT 1 AS x FROM transactions WHERE asset_id=? AND ext_id=?", (p.asset_id, ext)):
            raise HTTPException(409, T("incasso già registrato: ricarica la pagina"))
        db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note,ext_id) VALUES (?,?,'DIV',0,?,0,?,?)",
                   (p.asset_id, p.date.isoformat(), p.net, "Incasso netto", ext))
    return {"added": len(items)}


@api.post("/api/income/skip")
def income_skip(s: Skip):
    v = sorted({*insights.skipped_payments(), f"{s.asset_id}:{s.key}"})
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('income_skip',?)", (json.dumps(v),))
    return {"ok": True}


@api.delete("/api/income/skip")
def income_unskip():
    db.execute("DELETE FROM settings WHERE key='income_skip'")
    return {"ok": True}


@api.post("/api/invest")
def invest(r: InvestReq):
    return _clean(insights.buy_plan(analytics.portfolio()["positions"], r.targets, r.amount, r.min_order))


@api.get("/api/performance")
def get_performance(start: Optional[str] = None, end: Optional[str] = None, benchmark: Optional[str] = None):
    return _clean(analytics.performance(start, end, benchmark))


@api.get("/api/benchmarks")
def benchmarks():
    return analytics.BENCHMARKS


@api.get("/api/components")
def components():
    return _clean(analytics.current_components())


_heavy = threading.Lock()  # one heavy calculation at a time: the free server has 512 MB


@api.post("/api/backtest")
def run_backtest(r: BacktestReq):
    ports = [{"name": p.name, "is_benchmark": p.is_benchmark, "components": [c.model_dump() for c in p.components]}
             for p in r.portfolios]
    guest.check_size([p["components"] for p in ports])
    with _heavy:
        return _clean(analytics.backtest(ports, r.start, r.end, r.rebalance, r.rf, band=r.band, band_rel=r.band_rel,
                                     initial=r.initial, monthly=r.monthly, inflation=r.inflation, rolls=r.rolls, own_only=r.own_only))


@api.get("/api/correlation")
def get_correlation(start: Optional[str] = None, own_only: bool = False):
    return _clean(analytics.correlation(analytics.current_components(), start, own_only))


@api.post("/api/montecarlo")
def run_mc(r: MCReq):
    comps = [c.model_dump() for c in r.components] if r.components else analytics.current_components()
    guest.check_size([comps])
    initial = r.initial
    if initial is None:
        initial = analytics.portfolio()["totals"]["value"] or 10000
    n = min(r.n, 20000)
    if cloud.enabled():  # the free server has 512 MB of memory
        n = max(200, min(n, int((600_000 if db.guest() else 1_500_000) / max(r.years * 12, 1))))
    with _heavy:
        return _clean(analytics.montecarlo(comps, r.years, initial, r.monthly, n, r.method,
                                           r.exp_return, r.exp_vol, r.inflation, start=r.start, rebalance=r.rebalance, own_only=r.own_only))


@api.post("/api/refresh")
def refresh():
    syms = set()
    for a in analytics.assets():
        syms.update(analytics.extend(analytics.full_chain(a)))
    for b in analytics.BENCHMARKS:
        for c in b["components"]:
            syms.update(analytics.extend(c["chain"]))
    prices.ensure_history(list(syms), force=True)
    return get_portfolio(force=True)


# ------------------------------------------------------------------ frontend
app.include_router(api)
app.include_router(admin)
static = StaticFiles(directory=STATIC)
app.mount("/static", static, name="static")


async def _page(request, name):
    path = os.path.join(STATIC, lang.current.get(), name)
    page = FileResponse(path, stat_result=os.stat(path))
    page.headers["etag"] = f'"{lang.current.get()}-{page.headers["etag"][1:]}'  # Starlette's is only time and size: two languages may have the same
    known = "if-none-match" in request.headers and static.is_not_modified(page.headers, request.headers)  # a date alone says nothing about the language
    return NotModifiedResponse(page.headers) if known else page


@app.get("/")
async def index(request: Request):
    return await _page(request, "index.html")


@app.get("/informazioni")
async def about(request: Request):  # a page of its own: it can be read, and linked, before the login
    name, email = map(html.escape, cloud.CONTROLLER)
    if not (cloud.enabled() and name and email):
        return await _page(request, "informazioni.html")
    with open(os.path.join(STATIC, lang.current.get(), "informazioni.html"), encoding="utf-8") as f:
        page = re.sub(r"<!-- titolare -->.*?<!-- /titolare -->", lambda _: "<p>" + T(
            'Il titolare del trattamento è <b>{0}</b>. Per qualsiasi domanda o richiesta sui tuoi dati scrivi a <a href="mailto:{1}">{1}</a>.', name, email) + "</p>", f.read(), flags=re.S)
    tag = f'"{hashlib.sha256(page.encode()).hexdigest()[:32]}"'
    same = tag in request.headers.get("if-none-match", "")
    return Response(status_code=304, headers={"ETag": tag}) if same else HTMLResponse(page, headers={"ETag": tag})


@app.get("/condizioni")
async def terms(request: Request):
    return await _page(request, "condizioni.html")
