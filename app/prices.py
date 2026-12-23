"""Market data via Yahoo Finance (yfinance), with a SQLite cache for daily history."""
import datetime as dt
import html as _html
import json
import logging
import re
import threading
import urllib.request
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pandas as pd
import yfinance as yf

from . import db

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

HIST_START = "1990-01-01"
HIST_TTL = 3 * 3600      # rinfresca lo storico giornaliero ogni 3 ore
QUOTE_TTL = 60           # quotazioni "live" (Yahoo ha ~15 min di ritardo sulle borse EU)
_quotes = {}
_lock = threading.Lock()


# ---------------------------------------------------------------- history
def _fred(series):
    """Monthly or daily series from FRED (Federal Reserve of St. Louis), free and without a key."""
    r = httpx.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": series}, timeout=30)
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
    for d, row in h.iterrows():
        c = row.get("Close")
        a = row.get("Adj Close", c)
        if pd.notna(c) and c > 0:
            out.append((sym, d.strftime("%Y-%m-%d"), float(c), float(a if pd.notna(a) else c)))
    return out, cur


def ensure_history(symbols, start=HIST_START, force=False):
    symbols = sorted({s for s in symbols if s})
    if not symbols:
        return
    now = time.time()
    todo = []
    for s in symbols:
        m = db.cache_one("SELECT * FROM cache_meta WHERE symbol=?", (s,))
        if m is None or start < (m["req_start"] or "9999"):
            todo.append((s, start, True, m))
        elif force or now - (m["fetched_at"] or 0) > HIST_TTL:
            last = m["last_date"] or start
            st = (pd.Timestamp(last) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
            todo.append((s, st, False, m))
    if not todo:
        return

    def work(item):
        s, st, full, m = item
        try:
            res = _fetch_one(s, st)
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


def closes(symbols, adjusted=True, eur=True):
    """DataFrame (DatetimeIndex x symbols) of daily closes, optionally converted to EUR."""
    symbols = [s for s in dict.fromkeys(symbols) if s]
    if not symbols:
        return pd.DataFrame()
    ensure_history(symbols)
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
        for s in symbols:
            fxs, mult = _fx_symbol(currency_of(s))
            if fxs:
                fx = closes([fxs], adjusted=False, eur=False)
                if not fx.empty:
                    f = fx[fxs].reindex(wide.index.union(fx.index)).ffill().reindex(wide.index)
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
    t = yf.Ticker(sym)
    h = t.history(period="5d", interval="1d", auto_adjust=False, actions=False)
    if h is None or h.empty:
        return None
    meta = {}
    try:
        meta = t.history_metadata or {}
    except Exception:
        pass
    last = float(h["Close"].iloc[-1])
    prev = float(h["Close"].iloc[-2]) if len(h) > 1 else last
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
        "time": ts or int(h.index[-1].timestamp()),
    }


def quotes(symbols, force=False):
    symbols = sorted({s for s in symbols if s})
    now = time.time()
    with _lock:
        todo = [s for s in symbols if force or s not in _quotes or now - _quotes[s][0] > QUOTE_TTL]
    if todo:
        with ThreadPoolExecutor(max_workers=8) as ex:
            res = list(ex.map(lambda s: (s, _safe(_quote_one, s)), todo))
        with _lock:
            for s, q in res:
                if q:
                    _quotes[s] = (now, q)
    out = {}
    fx_cache = {}
    for s in symbols:
        q = _quotes.get(s, (0, None))[1]
        if not q:
            continue
        q = dict(q)
        fxs, mult = _fx_symbol(q["currency"])
        if fxs:
            if fxs not in fx_cache:
                fq = _safe(_quote_one, fxs)
                fx_cache[fxs] = fq["last"] if fq else None
            rate = fx_cache[fxs]
            if rate:
                q["last_eur"] = q["last"] * rate * mult
                q["prev_eur"] = q["prev"] * rate * mult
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


def resolve(query):
    """Find Yahoo symbols for an ISIN or ticker; returns candidates with last price and currency."""
    query = query.strip()
    cands = []
    try:
        for q in yf.Search(query, max_results=8).quotes:
            if q.get("symbol"):
                cands.append(q["symbol"])
    except Exception:
        pass
    bases = {c.split(".")[0] for c in cands}
    if "." not in query and len(query) <= 6:
        bases.add(query.upper())
    for b in list(bases):
        for suf in SUFFIXES:
            cands.append(b + suf)
    if "." in query:
        cands.insert(0, query.upper())
    cands = list(dict.fromkeys(cands))[:30]
    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(lambda s: _safe(_quote_one, s), cands))
    out = []
    for s, q in zip(cands, res):
        if q:
            out.append({"symbol": s, "last": q["last"], "currency": q["currency"]})
    # EUR quotes first, then Milano / Xetra
    pref = {".MI": 0, ".DE": 1}
    out.sort(key=lambda x: (x["currency"] != "EUR", pref.get("." + x["symbol"].split(".")[-1], 5)))
    return out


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


def _bit_quote(isin):
    daily = _bit_series(isin, "1d", "1m")
    intra = _safe(_bit_series, isin, "1mm", "1d") or []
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
        ts = int(dt.datetime.fromisoformat(daily[-1][0]).timestamp())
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
