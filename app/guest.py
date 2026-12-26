"""Guests: people who use the online app without an account. Their portfolio stays in their browser.

Every call of a guest is a POST /api/guest. The body has two lines of JSON, then the body of the real call as it is:
    {"method", "url", "type"}      the call the page wants to make, and the content type of its body
    {"assets": [...], ...}         the portfolio, as db.dump gives it ({} for a new guest)
Door turns it into the real call, so guests use the same routes and code as everybody else; nothing of theirs is in an
address. SessionRoute fills an in-memory database with the portfolio and, when something changed, puts the changed tables
in one line before the answer. The server keeps nothing: no file, no Firestore, no log."""
import asyncio
import contextlib
import datetime as dt
import json
import logging
import math
import os
import re
import threading
import time
import traceback
from urllib.parse import unquote, urlsplit

from fastapi import HTTPException
from starlette.responses import JSONResponse, Response

from . import cloud, countries, db, exposure, insights, lang, prices
from .lang import T

MAX_DATA = 2_000_000        # bytes of the portfolio
MAX_CALL = 8_000_000        # portfolio plus the files of an import
MAX_ROWS = {"assets": 60, "transactions": 3_000, "manual_prices": 3_000, "statements": 1_000, "compositions": 30, "settings": 10, "snapshots": 4_000}
MAX_TEXT = 1_000            # letters in one cell
MAX_HOLDINGS = 6_000        # rows of one uploaded composition
TOO_MANY = {"assets": lambda n: T("senza account puoi avere al massimo {0} titoli", n), "transactions": lambda n: T("senza account puoi avere al massimo {0} movimenti", n),
            "manual_prices": lambda n: T("senza account puoi avere al massimo {0} prezzi a mano", n),
            "compositions": lambda n: T("senza account puoi avere al massimo {0} composizioni caricate", n)}
HEAVY = {"/api/backtest", "/api/montecarlo", "/api/frontier"}
MAX_LINES, MAX_PIECES, MAX_CHAIN, MAX_SYMBOLS = 16, 60, 15, 200  # of a backtest, Monte Carlo or frontier
MAX_WAIT = 25               # seconds in the queue for a place
MAX_READ = 90               # seconds to receive a call

_places = threading.BoundedSemaphore(2)  # calculations of guests at the same time; the others wait
_room = 24_000_000          # bytes that calls being received or waiting may take together
_lock = threading.Lock()


# ------------------------------------------------------------------ the portfolio
def _columns():
    with contextlib.closing(db.open_memory()) as c:
        return {t: {r["name"]: r["type"] for r in c.execute(f"PRAGMA table_info({t})")} for t in db.TABLES}


COLUMNS = _columns()
LONG_TEXT = {("settings", "value"), ("compositions", "data")}
CHOICES = {("assets", "price_source"): ("yahoo", "manual", "fixed"), ("assets", "replication"): ("", "physical", "synthetic", None),
           ("assets", "coupon_freq"): (1, 2, 4, None), ("transactions", "kind"): ("BUY", "SELL", "DIV"), ("transactions", "source"): ("", "opening", "adjust")}


class Bad(ValueError):
    """The message is for the person: it never contains their data."""


def _json(raw):
    def no(_):
        raise ValueError
    return json.loads(raw, parse_constant=no)  # NaN and Infinity are not JSON


def _number(v):
    return type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e12


def _cell(table, col, kind, v):
    if v is None:
        return (table, col) not in CHOICES or None in CHOICES[table, col]
    if (table, col) in CHOICES:
        return v in CHOICES[table, col]
    if kind == "TEXT":
        return isinstance(v, str) and ((table, col) in LONG_TEXT or len(v) <= MAX_TEXT)
    return type(v) is int and abs(v) < 2 ** 53 if kind == "INTEGER" else _number(v)


def _day(v):
    try:
        return isinstance(v, str) and len(v) == 10 and 1970 <= dt.date.fromisoformat(v).year <= 2100
    except ValueError:
        return False


def _symbols(v):
    return all(prices.SYMBOL.fullmatch(s.strip()) for s in (v or "").split(",") if s.strip())


def _asset(a):
    for k in ("symbol", "proxy_symbol"):
        if not _symbols(a.get(k)):
            raise Bad(T("un simbolo contiene caratteri non ammessi"))
    if not re.fullmatch(r"[A-Z0-9]{0,20}", a.get("isin") or ""):
        raise Bad(T("un ISIN contiene caratteri non ammessi"))
    if (a.get("price_mult") or 1) <= 0:
        raise Bad(T("il moltiplicatore del prezzo deve essere maggiore di zero"))
    insights.coupon_steps(a.get("coupon"))


def _setting(s):
    key, v = s["key"], s["value"]
    if key == "opening_date":
        ok = _day(v)
    else:
        v = _json(v)
        ok = {"welcome": lambda: isinstance(v, bool),
              "demo": lambda: all(type(i) is int for i in v),
              "income_skip": lambda: all(re.fullmatch(r"\d{1,9}:\d{4}-\d\d-\d\d", x) for x in v),
              "targets": lambda: all(_number(w) for w in v.values()),
              "strategies": lambda: len(v) <= 6 and all(
                  isinstance(x["name"], str) and all(_number(w) for w in x["targets"].values())
                  and all(prices.SYMBOL.fullmatch(c) for ch in (x.get("proxies") or {}).values() for c in ch) for x in v),
              "pages": lambda: len(v) <= 30 and all(isinstance(p["cards"], list) for p in v)}[key]()
    if not ok:
        raise ValueError


def _holdings(c):
    # country and sector end in a cache shared by everybody (exposure._estimate): only the known ones may pass
    rows = _json(c["data"])
    if not 1 <= len(rows) <= MAX_HOLDINGS:
        raise Bad(T("una composizione caricata ha troppe righe (massimo {0})", MAX_HOLDINGS))
    for name, isin, country, sector, w, cur in rows:
        if not (isinstance(name, str) and isinstance(isin, str) and isinstance(cur, str) and _number(w)
                and (country == countries.UNKNOWN or country in countries.COUNTRIES) and (sector == exposure.NO_SECTOR or sector in exposure.SECTORS)):
            raise ValueError


ROWS = {"assets": _asset, "settings": _setting, "compositions": _holdings}


def check(tables):
    """Raise Bad unless `tables` is a portfolio this server could have written."""
    try:
        if not isinstance(tables, dict) or not tables.keys() <= COLUMNS.keys():
            raise ValueError
        for t, rows in tables.items():
            if len(rows) > MAX_ROWS[t]:
                n = f"{MAX_ROWS[t]:,}"
                raise Bad(TOO_MANY.get(t, lambda n: T("senza account puoi avere al massimo {0} righe", n))(n if lang.current.get() == "en" else n.replace(",", ".")))
            for r in rows:
                if not all(_cell(t, k, COLUMNS[t][k], v) for k, v in r.items() if k in COLUMNS[t]):  # the others are dropped by db.load
                    raise ValueError
                if t != "assets" and "date" in COLUMNS[t] and not _day(r["date"]):
                    raise Bad(T("una data non è valida o è prima del 1970"))
                if t in ROWS:
                    ROWS[t](r)
    except Bad:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise Bad(T("i dati del portafoglio non sono validi"))


def read(raw):
    try:
        if len(raw) > MAX_DATA:
            raise Bad(T("il portafoglio è troppo grande"))
        try:
            tables = _json(raw)
        except (ValueError, RecursionError):
            raise Bad(T("i dati del portafoglio non sono validi"))
        check(tables)
    except Bad as e:
        raise HTTPException(400, T("Dati salvati in questo browser: {0}", e))
    return tables


def open_memory(raw):
    """(connection, tables received)"""
    tables = read(raw)
    c = db.open_memory()
    try:
        db.load(c, tables)
        c.commit()
    except Exception:  # duplicate ids, a movement without its instrument...
        c.close()
        raise HTTPException(400, T("Dati salvati in questo browser: {0}", T("i dati del portafoglio non sono validi")))
    return c, tables


def answer(resp, tables, sent):
    """The answer with the changed tables in its first line: the browser saves them."""
    try:
        check(tables)
        if len(_dump(tables)) > MAX_DATA:
            raise Bad(T("il portafoglio è troppo grande per l'uso senza account (massimo 2 MB)"))
    except Bad as e:
        raise HTTPException(400, T("Nessuna modifica: {0}", e))
    changed = {t: rows for t, rows in tables.items() if rows != sent.get(t)}
    return Response(_dump(changed) + b"\n" + resp.body, resp.status_code, {"X-Changed": "1"}, "text/plain")


def _dump(tables):
    return json.dumps(tables, ensure_ascii=False, separators=(",", ":")).encode()


def check_size(portfolios):
    """The request of a long calculation. portfolios: lists of components."""
    if db.guest() and (len(portfolios) > MAX_LINES or any(len(p) > MAX_PIECES or any(len(c["chain"]) > MAX_CHAIN for c in p) for p in portfolios)
                       or len({s for p in portfolios for c in p for s in c["chain"]}) > MAX_SYMBOLS):
        raise HTTPException(400, T("Calcolo troppo grande senza account: al massimo {0} portafogli da {1} titoli", MAX_LINES, MAX_PIECES))


# ------------------------------------------------------------------ the call
@contextlib.asynccontextmanager
async def place():
    """One of the few places for calculations of guests."""
    end = time.monotonic() + MAX_WAIT
    while not _places.acquire(blocking=False):
        if time.monotonic() > end:
            raise HTTPException(503, T("Il server sta calcolando per altre persone: riprova tra qualche secondo"), {"Retry-After": "10"})
        await asyncio.sleep(.05)
    try:
        yield
    finally:
        _places.release()


@contextlib.contextmanager
def _space(size):
    global _room
    with _lock:
        if size > _room:
            raise HTTPException(503, T("Il server è molto occupato: riprova tra qualche secondo"), {"Retry-After": "10"})
        _room -= size
    try:
        yield
    finally:
        with _lock:
            _room += size


async def _body(receive):
    parts, more = [], True
    while more:
        m = await receive()
        if m["type"] == "http.disconnect":
            raise HTTPException(400, T("Richiesta interrotta"))
        parts.append(m.get("body", b""))
        more = m.get("more_body", False)
    return b"".join(parts)


class Door:
    """ASGI middleware, inside main.guard. may(scope): is this a route that guests can use?"""

    def __init__(self, app, may):
        self.app, self.may = app, may

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/api/guest":
            return await self.app(scope, receive, send)
        begun = False

        async def out(m):
            nonlocal begun
            begun = True
            await send(m)
        try:
            await self._enter(scope, receive, out)
        except HTTPException as e:
            resp = JSONResponse({"detail": e.detail}, e.status_code, e.headers)
        except Exception as e:  # never up to uvicorn: it would write the message, which may quote the portfolio
            at = traceback.extract_tb(e.__traceback__)[-1]
            logging.getLogger("uvicorn.error").error("Richiesta senza account non riuscita: %s in %s:%s", type(e).__name__, os.path.basename(at.filename), at.lineno)
            resp = JSONResponse({"detail": T("Errore del server: nessuna modifica")}, 500)
        else:
            return
        if not begun:
            await resp(scope, receive, send)

    async def _enter(self, scope, receive, send):
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        if not cloud.guests_allowed():
            raise HTTPException(403, T("L'uso senza account non è attivo"))
        if scope["method"] != "POST" or urlsplit(headers.get("origin", "")).netloc != headers.get("host"):  # only the pages of this app
            raise HTTPException(403, T("Richiesta non ammessa"))
        size = headers.get("content-length", "")
        if not size.isdigit() or int(size) > MAX_CALL:
            raise HTTPException(413, T("Dati troppo grandi: senza account al massimo 8 MB per volta"))
        with _space(max(int(size), 50_000)):
            try:
                raw = await asyncio.wait_for(_body(receive), MAX_READ)
            except TimeoutError:
                raise HTTPException(408, T("Connessione troppo lenta: riprova"))
            try:
                first, tables, body = raw.split(b"\n", 2)
                call = _json(first)
                method, kind, url = call["method"], call["type"].encode("ascii"), urlsplit(call["url"])
                url.query.encode("ascii"), method.encode("ascii"), url.path.encode("ascii")
                if len(first) > 4_000 or method not in ("GET", "POST", "PUT", "DELETE"):
                    raise ValueError
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                raise HTTPException(400, T("Richiesta non valida"))
            del raw
            inner = {**scope, "method": method, "path": unquote(url.path), "raw_path": url.path.encode(), "query_string": url.query.encode(), "guest": tables,
                     "headers": [(b"host", headers["host"].encode("latin-1")), (b"content-length", str(len(body)).encode()), *([(b"content-type", kind)] if kind else [])]}
            if not self.may(inner):
                raise HTTPException(403, T("Questa funzione richiede un account"))
            if inner["path"] in HEAVY:
                cloud.limit_guest(scope["state"]["address"], heavy=True)
            given = False

            async def again():
                nonlocal given
                if given:
                    return await receive()  # only the end of the connection can follow
                given = True
                return {"type": "http.request", "body": body, "more_body": False}
            await self.app(inner, again, send)
