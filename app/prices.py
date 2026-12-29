"""Market data via Yahoo Finance (yfinance), with a SQLite cache for daily history."""
import datetime as dt
from collections import OrderedDict
import html as _html
import json
import logging
import re
import threading
import urllib.request
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import HTTPException

from . import cloud, countries, db
from .lang import T

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)


HIST_START = "1990-01-01"
QUOTE_TTL = 15 * 60      # market open: Yahoo is about 15 minutes late anyway
SETTLE = 30 * 60         # the official closing price is surely published this long after the close
LAG_TTL = 3 * 3600       # the last session is still missing from the data: ask again after this long
MIN_GAP = 60             # after a failure or a manual refresh, wait at least this long per symbol
MAX_QUOTES = 1000

# Public prices only, shared by all users: symbol -> (asked at, expires at, quote or None), oldest first.
_quotes = {}
_lock = threading.Lock()
_quote_locks = [threading.Lock() for _ in range(64)]  # a symbol always gets the same one
_hist_lock = threading.Lock()
_hist_failed = {}        # symbol -> time of the last failed download


# ---------------------------------------------------------------- market hours
# suffix -> (time zone, open, close). Unknown markets count as open all day, Monday to Friday.
_CONTINENT = ("09:00", "17:30")
_HOURS = {
    "MI": ("Europe/Rome", *_CONTINENT),
    "DE": ("Europe/Berlin", *_CONTINENT),
    "F": ("Europe/Berlin", "08:00", "22:00"),
    "PA": ("Europe/Paris", *_CONTINENT),
    "AS": ("Europe/Amsterdam", *_CONTINENT),
    "SW": ("Europe/Zurich", *_CONTINENT),
    "L": ("Europe/London", "08:00", "16:30"),
}
_US = ("America/New_York", "09:30", "16:00")
_ALL_DAY = ("Europe/London", "00:00", "23:59")  # currencies on Yahoo follow the London day


CRYPTO = re.compile(r"[A-Z0-9]+-(EUR|USD|GBP)")


def _hours(sym):
    """(time zone, open, close, trading days a week) of the market of a symbol."""
    if sym.startswith("BIT:"):
        return (*_HOURS["MI"], 5)
    if CRYPTO.fullmatch(sym):  # crypto never closes
        return (*_ALL_DAY, 7)
    if sym.startswith(("^", "SYN:")) or "=" in sym:
        return (*_ALL_DAY, 5)
    if "." in sym:
        return (*_HOURS.get(sym.rsplit(".", 1)[1], _ALL_DAY), 5)
    return (*_US, 5)


def _expires(sym, fetched, data_day, live):
    """When data downloaded at `fetched` can be outdated (epoch seconds). data_day: ISO day of its last price.
    live=True for quotes, which move while the market is open; False for daily closes."""
    # shortcut: holidays count as trading days, which costs a few useless requests; add a calendar if they matter
    zone, opens, closes_, days = _hours(sym)
    tz = ZoneInfo(zone)

    def at(day, clock):
        return dt.datetime.combine(day, dt.time.fromisoformat(clock), tz).timestamp()

    day = dt.datetime.fromtimestamp(fetched, tz).date() - dt.timedelta(days=4)
    done = None  # last session already closed and settled
    while day.weekday() >= days or at(day, closes_) + SETTLE <= fetched:
        if day.weekday() < days:
            done = day.isoformat()
        day += dt.timedelta(days=1)
    if not live:
        until = at(day, closes_) + SETTLE
    elif fetched >= at(day, opens):
        until = fetched + QUOTE_TTL
    else:
        until = at(day, opens)
    if done and (data_day or "") < done and not sym.startswith("SYN:"):  # SYN: monthly data, always behind
        until = min(until, fetched + LAG_TTL)
    return until


def http():
    return cloud._http  # created once at start


SYMBOL = re.compile(r"[A-Z0-9.:^=-]{1,20}")


def spend(symbols):
    """Called before every download. For a guest it counts them, and refuses what is not a symbol: these names stay in the
    shared cache. The threads of _load_quotes have no session, so nothing is counted twice."""
    if db.guest():
        if not all(SYMBOL.fullmatch(s) for s in symbols):
            raise HTTPException(400, T("simbolo non valido: usa solo lettere, numeri e . : ^ = -"))
        cloud.guest_downloads(len(symbols))


# ---------------------------------------------------------------- history
def _fred(series):
    """Monthly or daily series from FRED (Federal Reserve of St. Louis), free and without a key."""
    r = http().get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series}, timeout=30)
    r.raise_for_status()
    rows = [x.split(",") for x in r.text.splitlines()[1:]]
    return pd.Series({pd.Timestamp(d): float(v) for d, v in rows if v not in ("", ".")}).sort_index()


def _usdeur_before_yahoo():
    """EUR per USD: euro rate from 1999, before that the German mark at its fixed conversion rate."""
    euro = 1 / _fred("DEXUSEU")
    mark = _fred("EXGEUS")[:"1998-12-31"] / 1.95583
    mark.index = mark.index + pd.Timedelta(days=14)  # monthly averages: place them mid-month
    s = pd.concat([mark, euro])
    return s.reindex(pd.bdate_range(s.index[0], s.index[-1]).union(s.index)).interpolate("time")


def _bond_index(yields, years):
    """Total return of a constant-maturity par bond, from monthly average yields (%)."""
    y = yields / 100
    prev, new = y.shift(1), y
    price = prev / new * (1 - (1 + new) ** -years) + (1 + new) ** -years
    idx = (price + prev / 12).fillna(1.0).cumprod() * 100
    idx.index = idx.index + pd.Timedelta(days=14)
    days = pd.bdate_range(idx.index[0], idx.index[-1])
    return np.exp(np.log(idx).reindex(days.union(idx.index)).interpolate("time")).reindex(days)


def _synthetic(sym):
    """Long histories that no fund offers. Only used before the real instruments exist."""
    if sym == "SYN:WORLD":  # MSCI World price index (USD) + 1.5% a year of net dividends
        h = yf.Ticker("^990100-USD-STRD").history(start=HIST_START, auto_adjust=False, actions=False)["Close"].dropna()
        h.index = h.index.tz_localize(None)
        return h * 1.015 ** ((h.index - pd.Timestamp(HIST_START)).days / 365.25), "USD"
    if sym == "SYN:BTP":    # Italian 10-year yield
        return _bond_index(_fred("IRLTLT01ITM156N"), 7), "EUR"
    if sym == "SYN:BUND":   # German 10-year yield
        return _bond_index(_fred("IRLTLT01DEM156N")["1989":], 8), "EUR"
    raise ValueError(sym)


def _fetch_one(sym, start):
    if sym.startswith("SYN:"):
        s, cur = _synthetic(sym)
        return [(sym, d.strftime("%Y-%m-%d"), float(v), float(v)) for d, v in s[start:].items() if v > 0], cur
    rows, cur = _fetch_market(sym, start)
    if sym == "USDEUR=X" and rows and start < "2003":
        old = _usdeur_before_yahoo()[start:rows[0][1]].iloc[:-1]
        rows = [(sym, d.strftime("%Y-%m-%d"), float(v), float(v)) for d, v in old.items()] + rows
    return rows, cur


def _fetch_market(sym, start):
    if sym.startswith("BIT:"):
        pts = _bit_series(sym[4:], "1d", "10y")
        rows = [(sym, d, c, c) for d, c in pts if d >= start]
        return rows, "EUR"
    t = yf.Ticker(sym)
    h = t.history(start=start, auto_adjust=False, actions=False)
    cur = None
    try:
        cur = (t.history_metadata or {}).get("currency")
    except Exception:
        pass
    if h is None or h.empty:
        return [], cur
    if h.index.tz is not None:
        h.index = h.index.tz_localize(None)
    out = []
    close = h["Close"].tolist()
    for d, c, a in zip(h.index, close, h["Adj Close"].tolist() if "Adj Close" in h else close):
        if pd.notna(c) and c > 0:
            out.append((sym, d.strftime("%Y-%m-%d"), float(c), float(a if pd.notna(a) else c)))
    return out, cur


def _stale_history(symbols, start, force):
    """Downloads needed, as (symbol, from date, whole history?, cache_meta row)."""
    now = time.time()
    todo, meta = [], _meta(symbols)
    for s in symbols:
        if now - _hist_failed.get(s, 0) < MIN_GAP:
            continue
        m = meta.get(s)
        if m is None or start < (m["req_start"] or "9999"):
            todo.append((s, start, True, m))
            continue
        got = m["fetched_at"] or 0
        if now - got >= MIN_GAP if force else now >= _expires(s, got, m["last_date"], live=False):
            last = m["last_date"] or start
            st = (pd.Timestamp(last) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
            todo.append((s, st, False, m))
    return todo


def ensure_history(symbols, start=HIST_START, force=False):
    symbols = sorted({s.lstrip("+") for s in symbols if s})  # "+": see analytics.asset_chain
    if not (todo := _stale_history(symbols, start, force)):
        return
    spend([s for s, *_ in todo])
    # shortcut: one history download at a time for all users; use a lock per symbol if they start to queue
    with _hist_lock:
        todo = _stale_history(symbols, start, force)  # another request may have just downloaded them
        if todo:
            _download_history(todo)


def _download_history(todo):
    now = time.time()
    for s in [s for s, t in _hist_failed.items() if now - t >= MIN_GAP]:
        del _hist_failed[s]

    def work(item):
        s, st, full, m = item
        try:
            res = _fetch_one(s, st)
            if not res[0] and not (m and m["last_date"]):  # yfinance hides most errors behind an empty table
                return item, None
            if not full and res[0]:
                # after a dividend the whole adjusted history changes: the few new days are not enough
                _, day, _, adj = res[0][0]
                old = db.cache_one("SELECT adjclose FROM price_cache WHERE symbol=? AND date=?", (s, day))
                if old and old["adjclose"] and abs(adj / old["adjclose"] - 1) > 1e-4:
                    return (s, m["req_start"], True, m), _fetch_one(s, m["req_start"])
            return item, res
        except Exception:
            return item, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(work, todo))
    with db.cache() as c:
        for (s, st, full, m), res in results:
            if res is None:
                _hist_failed[s] = now
                continue
            data, cur = res
            if data:
                c.executemany("INSERT OR REPLACE INTO price_cache VALUES (?,?,?,?)", data)
            last = max([r[1] for r in data]) if data else (m["last_date"] if m else None)
            req = st if full else m["req_start"]
            cur = cur or (m["currency"] if m else None)
            c.execute(
                "INSERT OR REPLACE INTO cache_meta(symbol,fetched_at,req_start,last_date,currency) VALUES (?,?,?,?,?)",
                (s, now, req, last, cur),
            )


def _meta(symbols):
    with db.cache() as c:
        return {r["symbol"]: dict(r) for r in c.execute(f"SELECT * FROM cache_meta WHERE symbol IN ({','.join('?' * len(symbols))})", list(symbols))}


def currency_of(sym):
    m = db.cache_one("SELECT currency FROM cache_meta WHERE symbol=?", (sym,))
    return (m or {}).get("currency") or "EUR"


def _fx_symbol(cur):
    if cur in (None, "EUR"):
        return None, 1.0
    if cur == "GBp":
        return "GBPEUR=X", 0.01
    if cur == "ZAc":
        return "ZAREUR=X", 0.01
    return f"{cur}EUR=X", 1.0


_tables = OrderedDict()  # (version, symbols, adjusted, eur) -> closes; public prices only, the caller must not change them


def closes(symbols, adjusted=True, eur=True):
    """DataFrame (DatetimeIndex x symbols) of daily closes, optionally converted to EUR."""
    symbols = [s for s in dict.fromkeys(symbols) if s]
    if not symbols:
        return pd.DataFrame()
    ensure_history(symbols)
    fx = {f for m in _meta(symbols).values() if eur and (f := _fx_symbol(m["currency"])[0])}
    ensure_history(fx)
    version = tuple(sorted((s, m["fetched_at"]) for s, m in _meta({*symbols, *fx}).items()))
    key = (version, tuple(symbols), adjusted, eur, int(_BONDS["t"]))
    with _lock:
        if key in _tables:
            _tables.move_to_end(key)
            return _tables[key]
    wide = _closes(symbols, adjusted, eur)
    if db.guest():  # the list of symbols held by a guest must not outlive the request
        return wide
    with _lock:
        _tables[key] = wide
        while len(_tables) > 8:
            _tables.popitem(last=False)
    return wide


def _closes(symbols, adjusted, eur):
    col = "adjclose" if adjusted else "close"
    q = ",".join("?" * len(symbols))
    with db.cache() as c:
        df = pd.read_sql_query(
            f"SELECT symbol, date, {col} AS v FROM price_cache WHERE symbol IN ({q})", c, params=symbols
        )
    if df.empty:
        return pd.DataFrame(columns=symbols)
    wide = df.pivot(index="date", columns="symbol", values="v")
    wide.index = pd.to_datetime(wide.index)
    wide = wide.sort_index()
    wide = wide[wide.index.day_of_week < 5]
    for s in symbols:
        if s not in wide.columns:
            wide[s] = float("nan")
    wide = wide[symbols]
    if adjusted:
        # clean bond prices -> approximate total return: add the coupon accrued since the first point
        for s_ in symbols:
            if s_.startswith("BIT:"):
                cpn = bond_coupon(s_[4:])
                col_ = wide[s_]
                first = col_.first_valid_index()
                if cpn and first is not None:
                    years = np.clip(np.asarray((wide.index - first).days, dtype=float) / 365.25, 0, None)
                    wide[s_] = col_ + cpn * years
    if eur:
        meta, rates = _meta(symbols), {}
        for s in symbols:
            fxs, mult = _fx_symbol((meta.get(s) or {}).get("currency") or "EUR")
            if fxs:
                if fxs not in rates:
                    rates[fxs] = closes([fxs], adjusted=False, eur=False)
                fx = rates[fxs]
                # without the exchange rate there is no price in euro: never show dollars or pence as if they were
                f = fx[fxs].reindex(wide.index.union(fx.index)).ffill().reindex(wide.index) if not fx.empty else float("nan")
                wide[s] = wide[s] * f * mult
    return wide


def distributions(sym):
    """Payouts of the last 12 months as (date, share of the price), read from the adjusted closes."""
    ensure_history([sym])
    since = (dt.date.today() - dt.timedelta(days=375)).isoformat()
    with db.cache() as c:
        r = c.execute("SELECT date, adjclose / close FROM price_cache WHERE symbol=? AND date>=? ORDER BY date", (sym, since)).fetchall()
    start = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    return [(d, 1 - a / b) for (_, a), (d, b) in zip(r, r[1:]) if d > start and 1 - a / b > 0.001]


# ---------------------------------------------------------------- live quotes
def _quote_one(sym):
    if sym.startswith("BIT:"):
        return _bit_quote(sym[4:])
    q = _safe(_yahoo_quote, sym)
    if not q and sym.endswith(".MI") and currency_of(sym) == "EUR":  # Yahoo does not answer: the same listing, from the exchange itself
        q = _bit_quote(sym[:-3], "MTA")
        q = q and {**q, "symbol": sym}
    return q


def _noon(day):
    """The time of a price that has only its day: the same day in every time zone near ours."""
    return int(dt.datetime.fromisoformat(day + "T12:00+00:00").timestamp())


def _yahoo_quote(sym):
    t = yf.Ticker(sym)
    h = t.history(period="5d", interval="1d", auto_adjust=False, actions=False)
    if h is None or h.empty:
        return None
    meta = {}
    try:
        meta = t.history_metadata or {}
    except Exception:
        pass
    c = h["Close"].dropna()
    now = meta.get("regularMarketPrice")
    if pd.isna(h["Close"].iloc[-1]) and now and pd.notna(now) and now > 0:  # around midnight the last day comes without its close
        c = pd.concat([c, pd.Series([now], index=h.index[-1:])])
    if c.empty:
        return None
    last = float(c.iloc[-1])
    prev = float(c.iloc[-2]) if len(c) > 1 else last
    ts = meta.get("regularMarketTime")
    try:
        ts = int(ts.timestamp()) if hasattr(ts, "timestamp") else int(ts)
    except (TypeError, ValueError):
        ts = None
    return {
        "symbol": sym,
        "last": last,
        "prev": prev,
        "currency": meta.get("currency") or "EUR",
        "time": ts or _noon(c.index[-1].date().isoformat()),
    }


def _fresh(sym, force):
    """The remembered (asked, expires, quote) if it must not be downloaded again, else None."""
    with _lock:
        e = _quotes.get(sym)
    now = time.time()
    return e if e and (now - e[0] < MIN_GAP if force else now < e[1]) else None


def _load_quote(sym, force=False):
    with _quote_locks[hash(sym) % len(_quote_locks)]:  # who comes second waits, then finds the quote ready
        e = _fresh(sym, force)
        if e:
            return e[2]
        spend([sym])
        now = time.time()
        q = _safe(_quote_one, sym)
        if q:
            day = dt.datetime.fromtimestamp(q["time"], ZoneInfo(_hours(sym)[0])).date().isoformat()
            until = _expires(sym, now, day, live=True)
        else:
            until = now + MIN_GAP
        failed = not q
        with _lock:
            old = _quotes.pop(sym, None)
            q = q or (old and old[2])  # failed: keep showing the previous quote
            _quotes[sym] = (now, until, q, failed)
            if len(_quotes) > MAX_QUOTES:
                del _quotes[next(iter(_quotes))]
        return q


def _load_quotes(symbols, force=False):
    """{symbol: quote or None}, downloading only what is missing or expired."""
    out = {s: _fresh(s, force) for s in symbols}
    todo = [s for s, e in out.items() if e is None]
    out = {s: e and e[2] for s, e in out.items()}
    if todo:
        spend(todo)
        with ThreadPoolExecutor(max_workers=8) as ex:
            out.update(zip(todo, ex.map(lambda s: _load_quote(s, force), todo)))
    return out


def late(symbols):
    """Those whose last download failed: what is shown is an older price."""
    with _lock:
        return {s for s in symbols if (e := _quotes.get(s)) and e[3]}


def quotes_expire_in(symbols):
    """Seconds before asking again can give a different value (0 = now, None = no symbols)."""
    symbols = {s for s in symbols if s}
    with _lock:
        held = {s: _quotes.get(s) for s in symbols}
        for e in list(held.values()):
            fxs = _fx_symbol(e[2]["currency"])[0] if e and e[2] else None
            if fxs:
                held[fxs] = _quotes.get(fxs)
    if not held:
        return None
    return max(0, int(min(e[1] if e else 0 for e in held.values()) - time.time()))


def quotes(symbols, force=False):
    symbols = sorted({s for s in symbols if s})
    raw = _load_quotes(symbols, force)
    fx = _load_quotes({f for q in raw.values() if q and (f := _fx_symbol(q["currency"])[0])}, force)
    out = {}
    for s in symbols:
        q = raw[s]
        if not q:
            continue
        q = dict(q)
        fxs, mult = _fx_symbol(q["currency"])
        if fxs:
            if fx[fxs]:
                rate = fx[fxs]["last"]
                q["last_eur"] = q["last"] * rate * mult
                q["prev_eur"] = q["prev"] * fx[fxs]["prev"] * mult
        else:
            q["last_eur"], q["prev_eur"] = q["last"], q["prev"]
        out[s] = q
    missing = [s for s in symbols if out.get(s, {}).get("last_eur") is None]
    if missing:  # live quote not available: use the last known closes, never the purchase price
        hist = closes(missing, adjusted=False)
        for s in missing:
            c = hist[s].dropna() if s in hist else []
            if len(c):
                last, prev = float(c.iloc[-1]), float(c.iloc[-2] if len(c) > 1 else c.iloc[-1])
                out[s] = {"symbol": s, "last": last, "prev": prev, "last_eur": last, "prev_eur": prev,
                          "currency": "EUR", "time": int(c.index[-1].timestamp())}
    return out


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


# ---------------------------------------------------------------- symbol search
SUFFIXES = [".MI", ".DE", ".F", ".AS", ".PA", ".L", ".SW"]


class NoAnswer(Exception):
    """The sources did not answer: it does not mean that the instrument does not exist."""


def _milan_symbols(isin):
    """Symbols of an ISIN on Borsa Italiana, from OpenFIGI (free, no key): for when Yahoo does not know or does not answer."""
    r = httpx.post("https://api.openfigi.com/v3/mapping", json=[{"idType": "ID_ISIN", "idValue": isin, "exchCode": "IM"}], timeout=10)
    r.raise_for_status()
    return [x["ticker"] + ".MI" for x in r.json()[0].get("data", []) if SYMBOL.fullmatch(x.get("ticker") or "")]


def resolve(query, strict=False):
    """Find symbols for an ISIN or ticker; returns candidates with last price and currency.
    strict: raise NoAnswer instead of an empty list when Yahoo did not answer."""
    query = query.strip()
    cands, down = [], False
    try:
        for q in yf.Search(query, max_results=8).quotes:
            if q.get("symbol"):
                cands.append(q["symbol"])
    except Exception:
        down = True
    known = bool(cands)
    if not cands and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", query.upper()):
        cands = _safe(_milan_symbols, query.upper()) or []
        known = bool(cands)
    bases = {c.split(".")[0] for c in cands}
    if "." not in query and len(query) <= 6:
        bases.add(query.upper())
    for b in list(bases):
        for suf in SUFFIXES:
            cands.append(b + suf)
    if "." in query:
        cands.insert(0, query.upper())
    cands = list(dict.fromkeys(cands))[:30]
    out = []
    for s, q in _load_quotes(cands).items():
        if q:
            out.append({"symbol": s, "last": q["last"], "currency": q["currency"]})
    if strict and not out and (down or known):  # found but without any price: it is the source that does not work
        raise NoAnswer
    # EUR quotes first, then Milano / Xetra
    pref = {".MI": 0, ".DE": 1}
    out.sort(key=lambda x: (x["currency"] != "EUR", pref.get("." + x["symbol"].split(".")[-1], 5)))
    return out


TYPES = {"EQUITY": "Azione", "ETF": "ETF", "MUTUALFUND": "Fondo", "CRYPTOCURRENCY": "Criptovaluta"}
# words in the name of a fund -> class, area, region. The first that matches wins
FUND_WORDS = [(re.compile(p, re.I), v) for p, v in (
    (r"\bbtp\b|ital\w+ (gov|bond)", ("Obbligazionario", "Obbligazioni", "Italia (governativo)")),
    (r"overnight|money market|[€e]str\b", ("Monetario", "Altro", "Monetario")),
    (r"(euro\w*|emu|eur) (gov|sovereign|treasury)", ("Obbligazionario", "Obbligazioni", "Governativo Eurozona")),
    (r"\bcorp(orate)?\b.*\bbonds?\b|high yield.*bond", ("Obbligazionario", "Obbligazioni", "Obbligazioni societarie")),
    (r"\bbonds?\b|treasur|\bgilts?\b|\bgovt\b|aggregate", ("Obbligazionario", "Obbligazioni", "Obbligazioni")),
    (r"\bminers?\b|\bmining\b|producers", ("Azionario", "Globale", "Mondo")),
    (r"\bgold\b|\bsilver\b|\bplatinum\b|\bpalladium\b|\bcopper\b|crude oil|natural gas|commodit|precious metal", ("Materie prime", "Altro", "Materie prime")),
    (r"real estate|property|\breits?\b", ("Immobiliare", "Globale", "Mondo")),
    (r"latin america", ("Azionario", "Emergenti", "America Latina")),
    (r"(em|emerging)( markets?)? asia|asia.*emerging", ("Azionario", "Emergenti", "Asia emergente")),
    (r"emerging|\bem\b", ("Azionario", "Emergenti", "Paesi emergenti")),
    (r"acwi|all[- ]world|all country", ("Azionario", "Globale", "Mondo")),
    (r"\bworld\b", ("Azionario", "Sviluppati", "Mondo sviluppato")),
    (r"pacific.*ex[- ]japan", ("Azionario", "Sviluppati", "Pacifico ex Giappone")),
    (r"s&p 500|nasdaq|\busa?\b|russell|dow jones industrial", ("Azionario", "Sviluppati", "Stati Uniti")),
    (r"europe|stoxx|\bemu\b|eurozone", ("Azionario", "Sviluppati", "Europa")))]


COINS = re.compile(r"\b(bitcoin|btc|ethereum|solana|xrp|litecoin|cr[iy]pto\w*)\b", re.I)
GOODS = re.compile(r"\b(gold|silver|platinum|palladium|copper|oro|argento|platino|palladio|commodit\w+|precious metals?)\b", re.I)
FIRMS = re.compile(r"\b(miners?|mining|producers?|compan\w+|equit\w+|stocks?|blockchain|innovators|group|inc|corp\w*|ltd|plc|se|ag|spa)\b", re.I)
HELD = re.compile(r"\b(etc|etp|etn|physical\w*|fisic\w+|bullion|xetra)\b", re.I)  # a metal in a safe, not a company with "gold" in its name


def nature(name, instrument=""):
    """"cripto", "materie" (commodities) or None, from the name: brokers and Yahoo call many of these products shares."""
    if FIRMS.search(name):
        return None
    if COINS.search(name):
        return "cripto"
    return "materie" if GOODS.search(name) and HELD.search(f"{name} {instrument}") else None


def _classify(name, kind, country):
    """(class, area, region) or None: Yahoo does not say them, so this is a guess that the user checks."""
    what = nature(name)
    if kind == "CRYPTOCURRENCY" or what == "cripto":
        return "Altro", "Altro", "Criptovalute"
    if what:
        return "Materie prime", "Altro", "Materie prime"
    if kind != "EQUITY":
        for words, found in FUND_WORDS:
            if words.search(name):
                return found
    code = countries.code(country or "") if kind == "EQUITY" else countries.code_in_text(name)
    c = countries.COUNTRIES[code]
    if c["area"] not in ("Sviluppati", "Emergenti"):
        return None
    return "Azionario", c["area"], "Stati Uniti" if code == "USA" else c["region"]


def details(sym):
    """What Yahoo knows about an instrument, to fill in the form of a new one. {} when it does not answer."""
    spend([sym])
    t = yf.Ticker(sym)
    i = _safe(lambda: t.info) or {}
    if not (i.get("longName") or i.get("shortName")):  # this one asks for more and is refused more often
        i = {**(_safe(t.get_history_metadata) or {})}
        i["quoteType"] = i.get("instrumentType")
    name = i.get("longName") or i.get("shortName")
    if not name:
        return {}
    found = _classify(name, i.get("quoteType"), i.get("country")) or (None, None, None)
    ter = i.get("netExpenseRatio")
    return {"name": name, "instrument": TYPES.get(i.get("quoteType")), "ter": ter if isinstance(ter, (int, float)) and 0 < ter <= 10 else None,
            "asset_class": found[0], "area": found[1], "region": found[2]}


# ---------------------------------------------------------------- Borsa Italiana (MOT bonds: BTP, BOT, ...)
# Free chart service used by borsaitaliana.it: daily history and intraday prices (15 min delay).
BIT_URL = "https://charts.borsaitaliana.it/charts/services/ChartWService.asmx/GetPricesWithVolume"
_BIT_HEADERS = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json; charset=UTF-8"}


def _bit_series(isin, sample="1d", timeframe="10y", market="MOT"):
    body = {"request": {"SampleTime": sample, "TimeFrame": timeframe, "RequestedDataSetType": "ohlc",
                        "ChartPriceType": "price", "Key": f"{isin}.{market}", "OffSet": 0, "FromDate": None,
                        "ToDate": None, "UseDelay": True, "KeyType": "Topic", "KeyType2": "Topic",
                        "Language": "it-IT"}}
    req = urllib.request.Request(BIT_URL, data=json.dumps(body).encode(), headers=_BIT_HEADERS)
    d = json.loads(urllib.request.urlopen(req, timeout=20).read())["d"] or []
    out = []
    for p in d:
        if p and len(p) > 5 and p[5] is not None:
            t = dt.datetime.fromtimestamp(p[0] / 1000, dt.timezone.utc)
            out.append((t.strftime("%Y-%m-%d") if sample == "1d" else t, float(p[5])))
    return out


def _bit_quote(isin, market="MOT"):
    """market "MTA" (shares and ETFs) wants the ticker of Milan instead of the ISIN."""
    daily = _bit_series(isin, "1d", "1m", market)
    intra = _safe(_bit_series, isin, "1mm", "1d", market) or []
    if not daily and not intra:
        return None
    today_s = dt.date.today().isoformat()
    past = [x for x in daily if x[0] < today_s]
    if intra:
        last, ts = intra[-1][1], int(intra[-1][0].timestamp())
        prev = past[-1][1] if past else last
    else:
        last = daily[-1][1]
        prev = past[-1][1] if past and past[-1][0] != daily[-1][0] else (daily[-2][1] if len(daily) > 1 else last)
        ts = _noon(daily[-1][0])
    return {"symbol": "BIT:" + isin, "last": last, "prev": prev, "currency": "EUR", "time": ts}


# Italian government bond list (ISIN, description, maturity, reference price) from simpletoolsforinvestors.eu
_BONDS = {"t": 0, "rows": []}
BONDS_URL = "https://www.simpletoolsforinvestors.eu/monitor_info.php?monitor=italia&yieldtype=G&timescale=DUR"


def bond_list():
    if time.time() - _BONDS["t"] < 12 * 3600 and _BONDS["rows"]:
        return _BONDS["rows"]
    try:
        h = urllib.request.urlopen(urllib.request.Request(BONDS_URL, headers={"User-Agent": "Mozilla/5.0"}),
                                   timeout=30).read().decode("utf-8", "ignore")
    except Exception:
        return _BONDS["rows"]
    rows = []
    for r in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        c = [_html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
        if len(c) > 13 and re.match(r"^[A-Z]{2}[A-Z0-9]{9}\d$", c[0]):
            def n(x):
                try:
                    return float(x.replace(".", "").replace(",", "."))
                except ValueError:
                    return None
            rows.append({"isin": c[0], "desc": c[3], "maturity": c[5], "market": c[8], "price": n(c[9]),
                         "kind": c[12], "yield": n(c[13])})
    if rows:
        _BONDS.update(t=time.time(), rows=rows)
    return rows


def bond_info(isin):
    return next((b for b in bond_list() if b["isin"] == isin), None)


def bond_coupon(isin):
    """Average coupon (% of nominal per year) parsed from the description, e.g. 'STEP UP 3,25% - 4%'."""
    b = bond_info(isin)
    if not b:
        return None
    nums = [float(x.replace(",", ".")) for x in re.findall(r"(\d+(?:,\d+)?)%", b["desc"])]
    return sum(nums) / len(nums) if nums else None


RETAIL = ("VALORE", "PIU", "PIU'", "ITALIA", "FUTURA", "BTPI", "BTP€I")


def is_regular_btp(b):
    d = b["desc"].upper()
    return d.startswith("BTP ") and not any(k in d for k in RETAIL) and b["kind"] == "Fisso"


def bond_candidates(isin, ref_price=None):
    """Listed ISIN for a bond. Retail BTPs (Valore, Più...) often show a placement ISIN at the broker:
    look for listed bonds with a nearby ISIN number and, if given, the closest price."""
    isin = isin.upper()
    lst = bond_list()
    exact = [b for b in lst if b["isin"] == isin]
    if exact:
        return exact
    m = re.match(r"^(IT000)(\d{6})(\d)$", isin)
    if not m:
        return []
    n = int(m.group(2))
    near = []
    for b in lst:
        mb = re.match(r"^IT000(\d{6})\d$", b["isin"])
        if mb and 0 < int(mb.group(1)) - n <= 30:
            near.append(b)
    if ref_price:
        near.sort(key=lambda b: abs((b["price"] or 0) - ref_price))
    else:
        near.sort(key=lambda b: int(b["isin"][5:11]) - n)
    return near[:5]


def closest_regular_btp(maturity, exclude=()):
    """Regular fixed-coupon BTP with maturity close to the given one and the longest history."""
    try:
        target = dt.date.fromisoformat(maturity)
    except (TypeError, ValueError):
        return None
    best = []
    for b in bond_list():
        if b["isin"] in exclude or not is_regular_btp(b):
            continue
        try:
            mt = dt.date.fromisoformat(b["maturity"])
        except ValueError:
            continue
        gap = abs((mt - target).days)
        if gap <= 400:
            best.append((int(b["isin"][5:11]), gap, b))  # lower ISIN number = older issue = longer history
    best.sort(key=lambda x: (x[0], x[1]))
    return best[0][2] if best else None
