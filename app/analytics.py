"""Portfolio maths: positions, real performance (TWR), backtests, risk metrics, Monte Carlo."""
import datetime as dt
import math
import re
import threading
from collections import OrderedDict, defaultdict
from itertools import groupby

import numpy as np
import pandas as pd

from . import db, insights, lang, prices
from .lang import T


def _f(x, nd=6):
    if x is None:
        return None
    try:
        if isinstance(x, (np.floating, float)) and (math.isnan(x) or math.isinf(x)):
            return None
    except Exception:
        pass
    return round(float(x), nd)


def _days(idx):
    return np.datetime_as_string(idx.values, unit="D").tolist()


def today():
    return dt.date.today().isoformat()


# ====================================================================== positions
def assets():
    return db.rows("SELECT * FROM assets ORDER BY name")


def recorded():
    return db.rows("SELECT * FROM transactions ORDER BY date, "
                   "CASE source WHEN 'opening' THEN 0 WHEN 'adjust' THEN 2 ELSE 1 END, id")


def transactions():
    """In the order they happened. A sale of more than was held waits for the purchases of the same day: files with
    the newest rows first, and rows typed in any order, have no time that says which came first."""
    held, out = defaultdict(float), []
    for _, day in groupby(recorded(), key=lambda t: (t["date"], t["source"] == "adjust")):
        wait = []
        for t in day:
            aid, q = t["asset_id"], t["quantity"] or 0
            if t["kind"] == "SELL" and q > held[aid] + 1e-9:
                wait.append(t)
                continue
            held[aid] += {"BUY": q, "SELL": -q}.get(t["kind"], 0)
            out.append(t)
        for t in wait:
            held[t["asset_id"]] = max(0.0, held[t["asset_id"]] - (t["quantity"] or 0))
        out += wait
    return out


def covered(txs):
    """The same rows, where a sale of more than was held sells only what there was, as in compute_positions."""
    held, out = defaultdict(float), []
    for t in txs:
        if t["kind"] == "BUY":
            held[t["asset_id"]] += t["quantity"] or 0
        elif t["kind"] == "SELL":
            q = min(t["quantity"] or 0, held[t["asset_id"]])
            held[t["asset_id"]] -= q
            t = {**t, "quantity": q}
        out.append(t)
    return out


def oversold():
    """Ids of the sales of more than was held."""
    txs = transactions()
    return {t["id"] for t, c in zip(txs, covered(txs)) if t["kind"] == "SELL" and t["quantity"] > c["quantity"] + 1e-6}


def compute_positions(asset_list, txs):
    pos = {a["id"]: {"qty": 0.0, "cost": 0.0, "realized": 0.0, "income": 0.0, "fees": 0.0} for a in asset_list}
    mult = {a["id"]: a["price_mult"] or 1.0 for a in asset_list}
    for t in txs:
        p = pos.get(t["asset_id"])
        if p is None:
            continue
        m = mult[t["asset_id"]]
        q, px, fee = t["quantity"] or 0, t["price"] or 0, t["fees"] or 0
        p["fees"] += fee
        if t["kind"] == "BUY":
            p["cost"] += q * px * m + fee
            p["qty"] += q
        elif t["kind"] == "SELL":
            avg = p["cost"] / p["qty"] if p["qty"] > 1e-12 else 0
            q = min(q, p["qty"])
            p["realized"] += q * px * m - fee - avg * q
            p["cost"] -= avg * q
            p["qty"] -= q
            if p["qty"] < 1e-9:
                p["qty"], p["cost"] = 0.0, 0.0
        elif t["kind"] == "DIV":
            p["income"] += px - fee
    return pos


def latest_manual_prices():
    out = {}
    for r in db.rows("SELECT asset_id, date, price FROM manual_prices ORDER BY date"):
        out.setdefault(r["asset_id"], []).append(r)
    return out


def portfolio(force=False):
    al = assets()
    txs = transactions()
    pos = compute_positions(al, txs)
    yahoo = [a["symbol"] for a in al if a["price_source"] == "yahoo" and a["symbol"]]
    q = prices.quotes(yahoo, force=force)
    manual = latest_manual_prices()
    rows = []
    for a in al:
        p = pos[a["id"]]
        m = a["price_mult"] or 1.0
        last = prev = None
        qtime = None
        if a["price_source"] == "yahoo" and a["symbol"] in q:
            last, prev = q[a["symbol"]].get("last_eur"), q[a["symbol"]].get("prev_eur")
            qtime = q[a["symbol"]]["time"]
        elif a["price_source"] == "fixed":  # held to maturity: market swings do not matter
            last = prev = a["manual_price"]
        elif a["price_source"] == "manual":
            hist = manual.get(a["id"], [])
            last = hist[-1]["price"] if hist else a["manual_price"]
            prev = hist[-2]["price"] if len(hist) > 1 and hist[-1]["date"] == today() else last  # an older price did not move today
            qtime = hist[-1]["date"] if hist else None
        no_price = last is None and p["qty"] > 0
        if no_price:  # fallback: costo medio
            last = prev = p["cost"] / (p["qty"] * m) if p["qty"] else None
        value = p["qty"] * (last or 0) * m
        day_base = p["qty"] * (prev or 0) * m
        if a["price_source"] == "yahoo" and qtime and prev:  # what was bought on the day of the quote starts from its own price
            day = dt.datetime.fromtimestamp(qtime, dt.timezone.utc).date().isoformat()
            new = [t for t in txs if t["asset_id"] == a["id"] and t["kind"] == "BUY" and t["date"] >= day and t["source"] not in ("opening", "adjust")]
            bought = sum(t["quantity"] for t in new)
            if bought:
                day_base += min(bought, p["qty"]) * (sum(t["quantity"] * t["price"] for t in new) / bought - prev) * m
        rows.append({
            **a,
            "qty": p["qty"],
            "avg_price": p["cost"] / (p["qty"] * m) if p["qty"] > 0 else None,
            "cost": p["cost"],
            "last": last,
            "prev": prev,
            "no_price": no_price,
            "quote_time": qtime,
            "value": value,
            "day_change": value - day_base,
            "day_change_pct": value / day_base - 1 if value and day_base else (last / prev - 1) if last and prev else None,
            "pnl": value - p["cost"] if p["qty"] > 0 else 0,
            "pnl_pct": (value / p["cost"] - 1) if p["cost"] > 0 else None,
            "realized": p["realized"],
            "income": p["income"],
            "accrued": a["accrued"] or 0 if p["qty"] > 0 else 0,
        })
    total_value = sum(r["value"] for r in rows)
    total_cost = sum(r["cost"] for r in rows)
    for r in rows:
        r["weight"] = r["value"] / total_value if total_value else 0
    open_rows = [r for r in rows if r["qty"] > 0]
    day = sum(r["day_change"] for r in open_rows)
    totals = {
        "value": total_value,
        "cost": total_cost,
        "pnl": total_value - total_cost,
        "pnl_pct": total_value / total_cost - 1 if total_cost else None,
        "day_change": day,
        "day_change_pct": day / (total_value - day) if total_value - day else None,
        "accrued": sum(r["accrued"] for r in open_rows),
        "realized": sum(r["realized"] for r in rows),
        "income": sum(r["income"] for r in rows),
        "n_positions": len(open_rows),
    }
    insights.add_costs(rows, totals)

    def group(key):
        g = {}
        for r in open_rows:
            g[r[key] or "n/d"] = g.get(r[key] or "n/d", 0) + r["value"]
        return sorted(
            [{"label": k, "value": v, "weight": v / total_value if total_value else 0} for k, v in g.items()],
            key=lambda x: -x["value"],
        )

    late = prices.late(yahoo)
    alloc = {k: group(k) for k in ("asset_class", "area", "region", "instrument", "currency")}
    return {
        "positions": rows,
        "totals": totals,
        "allocation": alloc,
        "late": [r["name"] for r in open_rows if r["price_source"] == "yahoo" and r["symbol"] in late],
        "updated": dt.datetime.now().isoformat(timespec="seconds"),
    }


# ====================================================================== real performance
def _bday_index(start, end):
    return pd.bdate_range(start, end)


def real_history():
    """Daily value / invested / TWR index of the real portfolio, rebuilt from transactions."""
    al = {a["id"]: a for a in assets()}
    txs = covered(transactions())
    if not txs:
        return None
    first = min(t["date"] for t in txs)
    idx = _bday_index(first, today())
    if len(idx) == 0:
        idx = pd.DatetimeIndex([pd.Timestamp(today())])
    yahoo_syms = [a["symbol"] for a in al.values() if a["price_source"] == "yahoo" and a["symbol"]]
    px = prices.closes(yahoo_syms, adjusted=False) if yahoo_syms else pd.DataFrame()
    live = prices.quotes(yahoo_syms)
    manual = latest_manual_prices()

    tx = pd.DataFrame(txs)
    tx["d"] = pd.to_datetime(tx["date"])
    # weekend/holiday transactions -> next business day in the index
    pos_i = idx.searchsorted(tx["d"])
    pos_i = np.clip(pos_i, 0, len(idx) - 1)
    tx["d"] = idx[pos_i]

    values = pd.DataFrame(index=idx)
    flows = pd.DataFrame(index=idx)
    paid = pd.DataFrame(index=idx)      # like flows, but the opening balance counts at its historical cost
    open0 = {}                          # market value of the opening balances on the first day, by asset
    for aid, a in al.items():
        t = tx[tx.asset_id == aid]
        if t.empty:
            continue
        m = a["price_mult"] or 1.0
        sign = t.kind.map({"BUY": 1, "SELL": -1}).fillna(0)
        dq = (t.quantity * sign).groupby(t.d).sum().reindex(idx, fill_value=0)
        qty = dq.cumsum().clip(lower=0)
        # price series
        first_px = t[t.kind == "BUY"].price.iloc[0] if (t.kind == "BUY").any() else np.nan
        if a["price_source"] == "yahoo" and a["symbol"] in px.columns:
            s = px[a["symbol"]].reindex(idx.union(px.index)).ffill().reindex(idx)
            if a["symbol"] in live and live[a["symbol"]].get("last_eur"):
                s.iloc[-1] = live[a["symbol"]]["last_eur"]
        else:
            mp = manual.get(aid, []) if a["price_source"] != "fixed" else []
            if mp:
                ms = pd.Series({pd.Timestamp(r["date"]): r["price"] for r in mp}).sort_index()
                s = ms.reindex(idx.union(ms.index)).ffill().reindex(idx)
            else:
                s = pd.Series(a["manual_price"] if a["manual_price"] else np.nan, index=idx)
        # before data/first manual price: use transaction prices (step) then first available
        tx_px = t[t.kind != "DIV"].groupby("d").price.last()
        s = s.fillna(tx_px.reindex(idx).ffill()).bfill().fillna(first_px)
        values[aid] = qty * s * m
        amt = np.where(t.kind == "BUY", t.quantity * t.price * m + t.fees,
                       np.where(t.kind == "SELL", -(t.quantity * t.price * m - t.fees), -(t.price - t.fees)))
        paid[aid] = pd.Series(amt, index=t.d).groupby(level=0).sum().reindex(idx, fill_value=0)
        # the opening balance enters at market value: gains made before the start are not part of the return
        opening = (t.source == "opening").values
        mkt = np.where(opening, t.quantity * s.reindex(t.d).values * m, amt)
        flows[aid] = pd.Series(mkt, index=t.d).groupby(level=0).sum().reindex(idx, fill_value=0)
        open0[aid] = float(mkt[opening & (t.d == idx[0]).values].sum())

    values = values.fillna(0)
    flows = flows.reindex(columns=values.columns).fillna(0)
    V = values.sum(axis=1)
    F = flows.sum(axis=1)
    denom = V.shift(1).fillna(0) + F.clip(lower=0)  # money in works from the start of the day, money out until its end
    r = np.where(denom > 1e-9, (V - F.clip(upper=0)) / denom.where(denom > 1e-9, 1) - 1, 0.0)
    twr = pd.Series(np.cumprod(1 + r), index=idx)
    invested = paid.fillna(0).sum(axis=1).cumsum()
    return {"open0": open0, "idx": idx, "V": V, "F": F, "twr": twr, "invested": invested, "values": values, "flows": flows, "assets": al}


def performance(start=None, end=None, benchmark=None):
    h = real_history()
    if h is None:
        return {"empty": True}
    idx = h["idx"]
    start = pd.Timestamp(start) if start else idx[0]
    end = pd.Timestamp(end) if end else idx[-1]
    end = min(end, idx[-1])
    start = max(start, idx[0])
    sel = (idx >= start) & (idx <= end)
    if not sel.any():
        return {"empty": True}
    i0 = np.argmax(sel)
    i1 = len(idx) - 1 - np.argmax(sel[::-1])
    base_i = i0 - 1  # valore al giorno prima dell'inizio del periodo
    V, F, twr = h["V"], h["F"], h["twr"]
    open0 = h["open0"]
    open_tot = sum(open0.values())
    Vs = V.iloc[base_i] if base_i >= 0 else open_tot
    twr_s = twr.iloc[base_i] if base_i >= 0 else 1.0
    Ve = V.iloc[i1]
    flow_p = F.iloc[i0:i1 + 1].sum() - (0 if base_i >= 0 else open_tot)
    gain = Ve - Vs - flow_p
    period_twr = twr.iloc[i1] / twr_s - 1
    days = (idx[i1] - (idx[base_i] if base_i >= 0 else idx[i0])).days or 1
    ann = (1 + period_twr) ** (365.25 / days) - 1 if days >= 365 else None
    # share of the period each day's money was at work (Modified Dietz), for the return of each holding
    held = pd.Series(np.arange(i1 - i0 + 1, 0, -1) / (i1 - i0 + 1), index=idx[i0:i1 + 1])
    real = F.iloc[i0:i1 + 1].copy()
    if base_i < 0:
        real.iloc[0] -= open_tot
    out = 1 / len(held)  # money out works until the end of its day, as in the TWR
    capital = Vs + (real * held - real.clip(upper=0) * out).sum()
    irr = insights.irr([(idx[max(base_i, 0)], -Vs), *zip(real.index, -real), (idx[i1], Ve)])

    sub = slice(max(base_i, 0), i1 + 1)
    series = {
        "dates": _days(idx[sub]),
        "value": [_f(x, 2) for x in V.iloc[sub]],
        "invested": [_f(x, 2) for x in h["invested"].iloc[sub]],
        "twr": [_f(x / twr_s - 1) for x in twr.iloc[sub]],
    }
    # drawdown of TWR in the period
    t_sub = twr.iloc[sub]
    dd = t_sub / t_sub.cummax().clip(lower=twr_s) - 1  # the starting value is a peak too
    series["drawdown"] = [_f(x) for x in dd]

    # benchmark comparison on the same window
    bench = None
    if benchmark:
        try:
            bs = prices.closes([benchmark], adjusted=True)[benchmark].dropna()
            b = bs.reindex(idx[sub].union(bs.index)).ffill().reindex(idx[sub])
            if b.notna().any():
                b = b / b.dropna().iloc[0] - 1
                bench = {"symbol": benchmark, "values": [_f(x) for x in b]}
        except Exception:
            bench = None

    # per-asset breakdown
    per = []
    vals, fl = h["values"], h["flows"]
    for aid in vals.columns:
        a = h["assets"][aid]
        vs = vals[aid].iloc[base_i] if base_i >= 0 else open0.get(aid, 0.0)
        ve = vals[aid].iloc[i1]
        f = fl[aid].iloc[i0:i1 + 1].sum() - (0 if base_i >= 0 else open0.get(aid, 0.0))
        g = ve - vs - f
        day_f = fl[aid].iloc[i0:i1 + 1].copy()
        if base_i < 0:
            day_f.iloc[0] -= open0.get(aid, 0.0)
        inv = vs + (day_f * held - day_f.clip(upper=0) * out).sum()
        if abs(vs) < 1e-9 and abs(ve) < 1e-9 and abs(f) < 1e-9:
            continue
        per.append({"id": aid, "name": a["name"], "symbol": a["symbol"], "start_value": vs, "end_value": ve,
                    "flows": f, "gain": g, "return": g / inv if inv > 1e-9 else None,
                    "contribution": g / capital if capital > 1e-9 else None})
    per.sort(key=lambda x: -x["gain"])

    # monthly & yearly recap on the whole history
    me = twr.resample("ME").last()
    prev = pd.concat([pd.Series([1.0], index=[idx[0] - pd.Timedelta(days=1)]), me]).shift(1).iloc[1:]
    mret = me / prev - 1
    Vm = V.resample("ME").last()
    Fm = F.resample("ME").sum()
    Fm.iloc[0] -= open_tot
    Vm_prev = Vm.shift(1).fillna(open_tot)
    monthly = [{"month": d.strftime("%Y-%m"), "return": _f(mret[d]), "value": _f(Vm[d], 2),
                "flows": _f(Fm[d], 2), "gain": _f(Vm[d] - Vm_prev[d] - Fm[d], 2)} for d in me.index]
    ye = twr.resample("YE").last()
    yprev = pd.concat([pd.Series([1.0], index=[idx[0] - pd.Timedelta(days=1)]), ye]).shift(1).iloc[1:]
    yret = ye / yprev - 1
    Vy = V.resample("YE").last()
    Fy = F.resample("YE").sum()
    Fy.iloc[0] -= open_tot
    Vy_prev = Vy.shift(1).fillna(open_tot)
    yearly = [{"year": d.year, "return": _f(yret[d]), "value": _f(Vy[d], 2), "flows": _f(Fy[d], 2),
               "gain": _f(Vy[d] - Vy_prev[d] - Fy[d], 2)} for d in ye.index]

    return {
        "start": idx[i0].strftime("%Y-%m-%d"), "end": idx[i1].strftime("%Y-%m-%d"),
        "first_date": idx[0].strftime("%Y-%m-%d"),
        "kpi": {"start_value": Vs, "end_value": Ve, "flows": flow_p, "gain": gain, "twr": period_twr,
                "annualized": ann, "irr": irr, "irr_period": (1 + irr) ** (days / 365) - 1 if irr is not None else None,
                "max_drawdown": float(dd.min()) if len(dd) else None},
        "series": series, "benchmark": bench, "per_asset": per,
        "monthly": monthly, "yearly": yearly,
    }


# ====================================================================== backtest
# A chain = the symbol of the instrument, then its substitutes for the years before it. "+X" is a substitute written by
# the person: only these are used when there is nothing to compare them with, as for an instrument without a symbol.
def asset_chain(a):
    own = [a["symbol"]] if a["price_source"] in ("yahoo", "fixed") and a["symbol"] else []
    return own + ["+" + p.strip() for p in (a["proxy_symbol"] or "").split(",") if p.strip()]


def nature(a):
    """"materie", "cripto", "liquidita" or None: what has no companies and no country inside."""
    kind = {"Materie prime": "materie", "Monetario": "liquidita", "Liquidità": "liquidita"}.get(a.get("asset_class"))
    if kind or a.get("asset_class") in ("Obbligazionario", "Immobiliare"):
        return kind
    if prices.CRYPTO.fullmatch(a.get("symbol") or "") or "cripto" in (a.get("region") or "").lower():
        return "cripto"
    return prices.nature(a["name"], a.get("instrument") or "")


# much older instruments on the same market, appended after the European ETFs (converted to EUR)
LONG = {
    "SMEA.MI": ["VEURX"], "IWDA.AS": ["SYN:WORLD"], "SWDA.MI": ["SYN:WORLD"], "VWCE.DE": ["IWDA.AS", "SYN:WORLD"],
    "CSSPX.MI": ["VFINX"], "CSJP.MI": ["EWJ"], "CSPXJ.MI": ["EPP", "EWA"], "CSCA.MI": ["EWC"], "LTAM.MI": ["ILF", "PRLAX"],
    "EIMI.MI": ["VEIEX"], "IITB.MI": ["SYN:BTP"], "XGLE.DE": ["SYN:BUND"], "AAXJ": ["PRASX"],
}


def extend(chain):
    out = list(chain)
    for sym in out:  # grows while iterating: also follows the links of what it adds
        out += [x for x in LONG.get(sym.lstrip("+"), []) if x not in out and "+" + x not in out]
    return out


def symbols(components):
    return sorted({s.lstrip("+") for c in components for s in c["chain"]})


def repaired(s, ref):
    """Yahoo has false jumps in some ETF histories (+45% one day, -33% two days later). A move above 10%
    that the reference on the same market does not show in the surrounding days is replaced by the reference's.
    Real crashes and rebounds (October 2008) stay: the reference moves alike that day, or one day apart."""
    r = s.pct_change()
    big = np.flatnonzero((r.abs() > 0.10).values)
    if not len(big) or ref is None:
        return s, 0
    R = ref.reindex(s.index.union(ref.index)).ffill().reindex(s.index)
    day = R.pct_change()
    fixed = 0
    for i in big:
        lo, hi = R.iloc[max(i - 3, 0)], R.iloc[min(i + 2, len(R) - 1)]
        if pd.isna(lo) or pd.isna(hi) or pd.isna(R.iloc[i - 1]):
            continue
        if (day.iloc[max(i - 1, 0):i + 2] - r.iloc[i]).abs().min() <= 0.08:
            continue
        move = hi / lo - 1
        if abs(r.iloc[i] - move) > 0.08 and abs(move) < abs(r.iloc[i]) / 2:
            r.iloc[i] = R.iloc[i] / R.iloc[i - 1] - 1
            fixed += 1
    if not fixed:
        return s, 0
    k = (1 + r.fillna(0)).cumprod()
    return k * (s.iloc[-1] / k.iloc[-1]), fixed


LEAST, WEEKS = .75, 52  # a substitute must be this similar, measured on at least this many weeks
_alike_lock = threading.Lock()
_alike = OrderedDict()   # (both symbols, ends of both series) -> similarity; public prices only


def similarity(a, b):
    """How much b moves like a, up to 1 and rounded down to 1%: Lin's concordance of the weekly returns in euro. Like a correlation, but it also
    falls when the size of the moves is different, as in a leveraged fund. None: not enough weeks in common.
    The weeks with a price that `repaired` calls false are left out: they say nothing about the instrument."""
    key = (a.name, b.name, *((x.index[i], x.iloc[i]) for x in (a, b) for i in (0, -1)))
    with _alike_lock:
        if key in _alike:
            return _alike[key]
    false = [((repaired(x, y)[0].pct_change() - x.pct_change()).abs() > 1e-9) for x, y in ((a, b), (b, a))]
    d = pd.concat([a, b, *false], axis=1, join="inner").resample("W-FRI")
    r = d.last().iloc[:, :2].pct_change(fill_method=None)[d.max().iloc[:, 2:].sum(axis=1) == 0].dropna().values
    out = None
    if len(r) >= WEEKS:
        (x, y), (mx, my) = r.var(axis=0), r.mean(axis=0)
        size = x + y + (mx - my) ** 2
        out = math.floor(200 * ((r[:, 0] - mx) * (r[:, 1] - my)).mean() / size + 1e-9) / 100 if size > 0 else None
    if not db.guest():  # which symbols a guest holds must not outlive the request
        with _alike_lock:
            _alike[key] = out
            while len(_alike) > 500:
                _alike.popitem(last=False)
    return out


def spliced(chain, adj, notes=None, own_only=False):
    """The instrument's own prices, extended backwards with the returns of the substitutes that are similar enough to it
    (rescaled at the junction). None if there is nothing to use. Adds to `notes`:
    used [(symbol, from, to, similarity or None)], refused [(symbol, similarity or None)], fixed {symbol: false jumps},
    silent: the instrument's own symbol when it came without prices.
    own_only: only the instrument's own prices; the substitutes just help to find Yahoo's false jumps."""
    notes = {} if notes is None else notes
    notes.update(used=[], refused=[], fixed={}, silent=None, own_only=own_only)
    data = {}
    for sym in chain:
        q = adj[sym.lstrip("+")].dropna() if sym.lstrip("+") in adj.columns else []
        if not len(q):
            continue
        still = int((q != q.iloc[0]).values.argmax())  # Yahoo repeats the first quote for months in some new ETFs
        data[sym] = q.iloc[still:] if still > 5 else q
    own = data.get(chain[0]) if chain and chain[0][0] != "+" else None
    if own is None and chain and chain[0][0] != "+":
        notes["silent"] = chain[0]
    alike = {}
    for sym in [x for x in data if own is None or x != chain[0]]:
        alike[sym] = similarity(own, data[sym]) if own is not None else None
        if alike[sym] < LEAST if alike[sym] is not None else sym[0] != "+":
            if own is None or data[sym].index[0] < own.index[0]:
                notes["refused"].append((sym.lstrip("+"), alike[sym]))
            del data[sym]
    if own_only:
        notes["refused"] = []  # nobody asked for them
        if own is None:
            return None
    s = None
    for sym, q in data.items():
        name = sym.lstrip("+")
        ref = max((o for x, o in data.items() if x != sym), key=len, default=None)
        q, fixed = repaired(q, ref)
        if fixed:
            notes["fixed"][name] = fixed
        if s is None:
            s = q
            if own is None:
                notes["used"].append((name, q.index[0], q.index[-1], None))
            if own_only:
                break
            continue
        first = s.index[0]
        before = q[q.index < first]
        if before.empty:
            continue
        anchor = q[q.index <= first].iloc[-1]
        s = pd.concat([before * (s.iloc[0] / anchor), s])
        notes["used"].append((name, before.index[0], first, alike[sym]))
    return s


def no_history(items):
    """The message for instruments that cannot be calculated: [(name, notes of `spliced`)]."""
    def why(refused):
        return "; ".join(T("{0} è simile solo al {1}", sym, lang.percent(x)) if x is not None else T("{0} non è confrontabile, manca un anno di prezzi in comune", sym) for sym, x in refused)
    names = ", ".join(T("«{0}» ({1})", n, why(x["refused"])) if x["refused"] else T("«{0}»", n) for n, x in items)
    silent = ", ".join(x["silent"] for _, x in items if x["silent"])
    many, least = len(items) > 1, lang.percent(LEAST)
    if items[0][1]["own_only"] and not silent:
        return (T("{0} non hanno uno storico dei prezzi. In «Anni senza dati» scegli «riempi con titoli simili», oppure togli questi titoli dal calcolo.", names) if many
                else T("{0} non ha uno storico dei prezzi. In «Anni senza dati» scegli «riempi con titoli simili», oppure togli questo titolo dal calcolo.", names))
    if silent:
        silent = T("Yahoo non ha dato prezzi per {0}: forse basta riprovare tra qualche minuto.", silent) + " "
        what = (T("Adesso {0} non hanno né uno storico dei prezzi né un sostituto abbastanza simile (almeno {1}).", names, least) if many
                else T("Adesso {0} non ha né uno storico dei prezzi né un sostituto abbastanza simile (almeno {1}).", names, least))
    else:
        what = (T("{0} non hanno né uno storico dei prezzi né un sostituto abbastanza simile (almeno {1}).", names, least) if many
                else T("{0} non ha né uno storico dei prezzi né un sostituto abbastanza simile (almeno {1}).", names, least))
    return f"{silent}{what} " + T("Apri il titolo e scrivi uno strumento simile in «Proxy storico extra»: per la liquidità in euro, per esempio, XEON.DE.")


def used_substitutes(notes, start):
    """Rows for the page, the least similar first. notes: [(name of the instrument, notes of `spliced`)]"""
    rows = {(n, sym): {"asset": n, "proxy": sym, "from": f"{max(a, start):%Y-%m-%d}", "to": f"{b:%Y-%m-%d}", "similarity": _f(x, 4)}
            for n, x_ in notes for sym, a, b, x in x_["used"] if b > start}
    return sorted(rows.values(), key=lambda r: -1 if r["similarity"] is None else r["similarity"])


def refused_substitutes(notes):
    return [{"asset": n, "proxy": sym, "similarity": _f(x, 4)} for (n, sym), x in {(n, s): x for n, x_ in notes for s, x in x_["refused"]}.items()]


# long-history ETFs used as "closest alternative" when an asset has no proxy of its own
REGION_PROXY = {
    "europa": "SMEA.MI", "mondo": "IWDA.AS", "globale": "IWDA.AS", "usa": "CSSPX.MI", "stati uniti": "CSSPX.MI",
    "giappone": "CSJP.MI", "pacifico": "CSPXJ.MI", "canada": "CSCA.MI", "america latina": "LTAM.MI",
    "asia emergente": "AAXJ", "emergenti": "EIMI.MI", "cina": "EIMI.MI", "india": "EIMI.MI",
    "italia (governativo)": "IITB.MI", "governativo": "XGLE.DE", "obbligazion": "XGLE.DE",
}


SAME_THING = {"gold|oro": "GC=F", "silver|argento": "SI=F", "platinum|platino": "PL=F", "palladium|palladio": "PA=F",
              "bitcoin|btc": "BTC-EUR", "ethereum": "ETH-EUR"}  # futures on metals follow the metal; on oil or wheat they do not


def auto_proxies(a):
    """Closest alternatives for history, appended after the asset's own symbol and proxies. Nothing if none is recognised:
    `spliced` then uses only those similar enough."""
    out = []
    sym = a.get("symbol") or ""
    reg = (a.get("region") or "").lower()
    if nature(a):
        hits = [s for words, s in SAME_THING.items() if re.search(rf"\b({words})\b", a["name"], re.I)]
        out += hits if len(hits) == 1 else []
    elif sym.startswith("BIT:"):
        b = prices.bond_info(sym[4:])
        if b:
            alt = prices.closest_regular_btp(b["maturity"], exclude={sym[4:]})
            if alt:
                out.append("BIT:" + alt["isin"])
        if sym.startswith("BIT:IT000"):
            out.append("IITB.MI")
    elif a.get("asset_class") == "Obbligazionario":
        out += ["IITB.MI"] if "ital" in reg else ["XGLE.DE"] if re.search("govern|obbligaz", reg) else []
    else:
        # most specific match first ("pacifico ex giappone" must not match "giappone")
        hits = [k for k in REGION_PROXY if k in reg and not (k == "giappone" and "ex giappone" in reg)]
        for k in sorted(hits, key=len, reverse=True)[:1]:
            out.append(REGION_PROXY[k])
        if not hits and a.get("area") == "Emergenti":
            out.append("EIMI.MI")
    return out


def full_chain(a):
    ch = asset_chain(a)
    for p in auto_proxies(a):
        if p not in ch and "+" + p not in ch:
            ch.append(p)
    return ch


def current_components():
    p = portfolio()
    comps, used = [], set()
    for r in p["positions"]:
        if r["qty"] > 0 and r["value"] > 0:
            ch = full_chain(r)
            label, n = r["name"], 2
            while label in used:  # the calculations tell the securities apart by their label
                label, n = f"{r['name']} ({n})", n + 1
            used.add(label)
            comps.append({"label": label, "chain": ch, "weight": r["weight"], "asset_id": r["id"],
                          "symbol": r["symbol"], "class": r["asset_class"]})
    return comps


BENCHMARKS = [
    {"id": "world", "name": "MSCI World (IWDA)", "components": [{"chain": ["IWDA.AS"], "weight": 1}]},
    {"id": "acwi", "name": "ACWI-like 88/12 (World + EM)",
     "components": [{"chain": ["IWDA.AS"], "weight": 0.88}, {"chain": ["EIMI.MI"], "weight": 0.12}]},
    {"id": "em", "name": "MSCI EM IMI (EIMI)", "components": [{"chain": ["EIMI.MI"], "weight": 1}]},
    {"id": "sp500", "name": "S&P 500 (CSSPX)", "components": [{"chain": ["CSSPX.MI"], "weight": 1}]},
    {"id": "6040", "name": "60/40 World / Govt EUR",
     "components": [{"chain": ["IWDA.AS"], "weight": 0.6}, {"chain": ["XGLE.DE"], "weight": 0.4}]},
    {"id": "8020", "name": "80/20 World / Govt EUR",
     "components": [{"chain": ["IWDA.AS"], "weight": 0.8}, {"chain": ["XGLE.DE"], "weight": 0.2}]},
]


def _index_from(df, w, rebalance, band=0.05, band_rel=0.25):
    """Value of the portfolio and number of rebalances. "B": only when a weight leaves its band, checked at each
    close: more than `band` points from the target or `band_rel` of the target itself (0 = off)."""
    P = df.values
    h = w / P[0]
    if rebalance != "B":  # the quantities change only at the start of a period: one product for each period
        keys = df.index.to_period(rebalance).asi8 if rebalance in ("M", "Q", "Y") else np.zeros(len(P))
        cuts = [0, *(np.flatnonzero(np.diff(keys)) + 1), len(P)]
        out = np.empty(len(P))
        for j, (a, b) in enumerate(zip(cuts, cuts[1:])):
            if j:
                h = w * (h @ P[a - 1]) / P[a - 1]
            out[a:b] = P[a:b] @ h
        return pd.Series(out / out[0], index=df.index), len(cuts) - 2
    out = np.empty(len(P))
    room, n = np.minimum(band or np.inf, w * band_rel if band_rel else np.inf), 0
    for i in range(len(P)):
        out[i] = h @ P[i]
        if (np.abs(h * P[i] / out[i] - w) > room).any():
            h = w * out[i] / P[i]
            n += 1
    return pd.Series(out / out[0], index=df.index), n


def wealth(s, initial=10000.0, monthly=0.0, inflation=0.0):
    """Money in the account: first deposit plus one at the start of every later month, in euros of the first day."""
    month = s.index.to_period("M").asi8
    paid = pd.Series(np.where(month != np.roll(month, 1), monthly, 0.0), index=s.index)
    paid.iloc[0] = initial
    v = (paid / s).cumsum() * s
    defl = (1 + inflation) ** ((s.index - s.index[0]).days / 365.25)
    v, paid = v / defl, paid / defl
    return v, {"final": _f(v.iloc[-1], 2), "invested": _f(paid.sum(), 2),
               "irr": _f(insights.irr([*zip(paid.index, -paid), (s.index[-1], v.iloc[-1])]))}


def metrics(s, rf=0.02, bench=None):
    s = s.dropna()
    if len(s) < 3:
        return {}
    r = s.pct_change().dropna()
    days = (s.index[-1] - s.index[0]).days or 1
    total = s.iloc[-1] / s.iloc[0] - 1
    cagr = (1 + total) ** (365.25 / days) - 1
    vol = r.std() * np.sqrt(252)
    down = np.sqrt((np.minimum(r - rf / 252, 0) ** 2).mean() * 252)
    dd = s / s.cummax() - 1
    mdd = dd.min()
    ulcer = np.sqrt((dd ** 2).mean())
    highs = dd.index[dd == 0].append(dd.index[-1:])
    trough = dd.idxmin()
    peak = s.loc[:trough].idxmax()
    rec = s.loc[trough:][s.loc[trough:] >= s.loc[peak]]
    recovery = rec.index[0] if len(rec) else None
    m = s.resample("ME").last().pct_change().dropna()
    y = s.resample("YE").last()
    y = pd.concat([pd.Series([s.iloc[0]], index=[s.index[0]]), y]).pct_change().dropna()
    out = {
        "start": s.index[0].strftime("%Y-%m-%d"), "end": s.index[-1].strftime("%Y-%m-%d"),
        "total": _f(total), "cagr": _f(cagr), "vol": _f(vol),
        "sharpe": _f((cagr - rf) / vol) if vol else None,
        "sortino": _f((cagr - rf) / down) if down else None,
        "max_dd": _f(mdd), "dd_peak": peak.strftime("%Y-%m-%d"), "dd_trough": trough.strftime("%Y-%m-%d"),
        "dd_recovery": recovery.strftime("%Y-%m-%d") if recovery is not None else None,
        "calmar": _f(cagr / -mdd) if mdd < 0 else None,
        "ulcer": _f(ulcer), "upi": _f((cagr - rf) / ulcer) if ulcer else None,
        "underwater": int(np.diff(highs.values).max() / np.timedelta64(1, "D")) if len(highs) > 1 else 0,
        "best_month": _f(m.max()) if len(m) else None, "worst_month": _f(m.min()) if len(m) else None,
        "pos_months": _f((m > 0).mean()) if len(m) else None,
        "best_year": _f(y.max()) if len(y) else None, "worst_year": _f(y.min()) if len(y) else None,
    }
    if bench is not None:
        # weekly returns to limit noise from different exchange closing times
        a = s.resample("W-FRI").last().pct_change()
        b = bench.reindex(s.index).ffill().resample("W-FRI").last().pct_change()
        j = pd.concat([a, b], axis=1).dropna()
        if len(j) > 10:
            cov = np.cov(j.iloc[:, 0], j.iloc[:, 1])
            beta = cov[0, 1] / cov[1, 1] if cov[1, 1] else None
            corr = j.iloc[:, 0].corr(j.iloc[:, 1])
            te = (j.iloc[:, 0] - j.iloc[:, 1]).std() * np.sqrt(52)
            bm = metrics(bench.reindex(s.index).ffill(), rf)
            out.update({"beta": _f(beta), "corr": _f(corr), "tracking_error": _f(te),
                        "excess_cagr": _f(cagr - (bm.get("cagr") or 0)),
                        "info_ratio": _f((cagr - (bm.get("cagr") or 0)) / te) if te else None})
    return out


SCENARIOS = [
    ("Crisi asiatica e russa 1997-98", "1997-07-01", "1998-10-08"),
    ("Bolla dot-com 2000-03", "2000-03-24", "2003-03-12"),
    ("Crisi finanziaria 2007-09", "2007-10-09", "2009-03-09"),
    ("Crisi del debito euro 2011", "2011-05-02", "2011-11-25"),
    ("Crollo Cina / petrolio 2015-16", "2015-04-15", "2016-02-11"),
    ("Q4 2018", "2018-09-28", "2018-12-27"),
    ("Covid (feb-mar 2020)", "2020-02-19", "2020-03-23"),
    ("Rimbalzo post-Covid", "2020-03-23", "2020-12-31"),
    ("Inflazione e tassi 2022", "2022-01-03", "2022-10-12"),
    ("Anno 2023", "2022-12-30", "2023-12-29"),
    ("Dazi aprile 2025", "2025-02-18", "2025-04-08"),
]


HORIZONS = (1, 3, 5, 10, 15, 20)


def month_steps(idx):
    """Row = starting day, column = months later: position of the last close by that date, -1 beyond the history."""
    n = min(12 * HORIZONS[-1], (idx[-1].year - idx[0].year) * 12 + 12)
    ends = [idx + pd.DateOffset(months=k) for k in range(n + 1)]
    return np.column_stack([np.where(e <= idx[-1], idx.searchsorted(e, side="right") - 1, -1) for e in ends]).astype(np.int32)


def rolling(s, bench=None, inflation=0.0, initial=10000.0, monthly=0.0, steps=None, light=None):
    """Every possible holding period of N years, one starting on each trading day: the start date stops mattering.
    `growth`: the money after each month, over all those starts (deposits as in `wealth`, in euros of the first day).
    light: decimals of the money for the page, which gets the days once from `backtest`."""
    steps = month_steps(s.index) if steps is None else steps
    v = s.values
    b = bench.reindex(s.index).ffill().values if bench is not None else None
    out, cents = {}, 2 if light is None else light
    for h in HORIZONS:
        L = 12 * h
        k = int((steps[:, L] >= 0).sum()) if steps.shape[1] > L else 0
        if k < 250:  # at least a year of different starts
            continue
        pos = steps[:k, :L + 1]
        P = v[pos]
        r = (P[:, -1] / P[:, 0]) ** (1 / h) - 1
        lo, p10, med, p90, hi = np.quantile(r, [0, .1, .5, .9, 1])
        # share of the initial capital that could be spent every year (first day of each year) ending exactly at zero
        spend = 1 / ((P[:, :1] / P[:, :L:12]) * (1 + inflation) ** np.arange(h)).sum(axis=1)
        paid = np.full_like(P, monthly)
        paid[:, 0] = initial
        money = P * np.cumsum(paid / P, axis=1) / (1 + inflation) ** (np.arange(L + 1) / 12)
        q = np.quantile(money, [.1, .5, .9], axis=0)
        thin = slice(None, None, 5)  # the line needs one point a week, the numbers use every start
        out[str(h)] = {
            **({"dates": _days(s.index[:k][thin])} if light is None else {}), "cagr": [_f(x, 6 if light is None else 4) for x in r[thin]], "n": k,
            "min": _f(lo), "p10": _f(p10), "median": _f(med), "p90": _f(p90), "max": _f(hi),
            "worst_start": s.index[r.argmin()].strftime("%Y-%m-%d"), "loss": _f((r < 0).mean()),
            "swr_min": _f(spend.min()), "swr_median": _f(np.median(spend)),
            "growth": {"mean": [_f(x, cents) for x in money.mean(axis=0)], **{n: [_f(x, cents) for x in y] for n, y in zip(("p10", "median", "p90"), q)}}}
        if b is not None:
            out[str(h)]["beats"] = _f((r > (b[pos[:, -1]] / b[pos[:, 0]]) ** (1 / h) - 1).mean())
    return out


def backtest(portfolios, start=None, end=None, rebalance="none", rf=0.02, raw=False, only_series=False,
             band=0.05, band_rel=0.25, initial=10000.0, monthly=0.0, inflation=0.0, rolls=True, own_only=False):
    """portfolios: [{name, components:[{chain:[...], weight}]}]. First one is the reference.
    Long daily series are thinned to weekly for the charts, unless `raw`: the metrics always use every day.
    Without `raw` the days are sent once for all the lines and the lines have only the decimals the page needs.
    rolls: also every possible holding period. own_only: see `spliced`; the benchmarks are extended anyway, or they would shorten the period."""
    for p in portfolios:
        for c in p["components"]:
            c["chain"] = extend(c["chain"])
    syms = symbols([c for p in portfolios for c in p["components"]])
    adj = prices.closes(syms, adjusted=True)
    warnings, repairs = [], {}
    blocked = {}  # reason -> portfolios
    built, begins, done = [], [], {}  # done: chain -> (series, notes), the same in several portfolios
    for p in portfolios:
        series, weights, lost, starts, p["_notes"] = {}, [], [], [], []
        for i, c in enumerate(p["components"]):
            if not c.get("weight"):
                continue
            alone = own_only and not p.get("is_benchmark")
            k = tuple(c["chain"]), alone
            if k not in done:
                notes = {}
                done[k] = spliced(c["chain"], adj, notes, alone), notes
            s, notes = done[k]
            name = c.get("label") or (c["chain"] or ["?"])[0].lstrip("+")
            p["_notes"].append((name, notes))
            if s is None:
                lost.append((name, notes))
                continue
            repairs.update(notes["fixed"])
            key = f"c{i}"
            series[key] = s
            weights.append((key, float(c["weight"])))
            starts.append((s.index[0], name))
        if lost:  # without one piece the numbers would be those of another portfolio
            blocked.setdefault(no_history(lost), []).append(p["name"])
        elif series:
            built.append((p, series, weights))
            begins += starts
    warnings += [T("Analisi non possibile per {0}. {1}", ", ".join(map(lang.portfolio, names)), why) for why, names in blocked.items()]
    if not built or all(p.get("is_benchmark") for p, _, _ in built) and warnings:
        return {"error": " ".join(warnings) or T("Nessuno storico disponibile")}
    limit = max(begins, key=lambda x: x[0])
    common = max(s.first_valid_index() for _, ser, _ in built for s in ser.values())
    notes = [x for p, _, _ in built if not p.get("is_benchmark") for x in p["_notes"]]
    history = {"proxies": used_substitutes(notes, common), "refused": refused_substitutes(notes), "own_only": own_only,
               "limit": {"date": limit[0].strftime("%Y-%m-%d"), "label": limit[1]}}
    st = max(pd.Timestamp(start), common) if start else common
    if start and pd.Timestamp(start) < common:
        warnings.append(T("Storico comune disponibile solo dal {0}", f"{common:%d/%m/%Y}"))
    en = pd.Timestamp(end) if end else None

    # the first day with a price: the same for every line, with the last known price where that market was closed
    st = min((s.index[s.index >= st][0] for _, ser, _ in built for s in ser.values() if s.index[-1] >= st), default=st)
    results = []
    for p, ser, weights in built:
        df = pd.DataFrame(ser)
        df = df.reindex(df.index.union([st])).ffill()
        df = df[df.index >= st]
        if en is not None:
            df = df[df.index <= en]
        df = df.ffill().dropna()
        if len(df) < 3 or any(s.index[-1] < st for s in ser.values()):  # a price that ended before the period is not a flat line
            warnings.append(T("Analisi non possibile per {0}. {1}", lang.portfolio(p["name"]), T("Periodo troppo breve")))
            continue
        w = np.array([wt for _, wt in weights])
        w = w / w.sum()
        df = df[[k for k, _ in weights]]
        s, p["_rebalances"] = _index_from(df, w, rebalance, band, band_rel)
        results.append((p, s))
    if not results:
        return {"error": T("Periodo troppo breve"), "warnings": warnings}
    # align all on the union of dates, ffill
    allidx = results[0][1].index
    for _, s in results[1:]:
        allidx = allidx.union(s.index)
    if only_series:
        return {"start": allidx[0].strftime("%Y-%m-%d"), "series": results[0][1].reindex(allidx).ffill().bfill().round(6), "history": history}
    # beta / correlation of every series vs the first benchmark (or vs the reference if alone)
    ref_k = next((k for k, (p, _) in enumerate(results) if p.get("is_benchmark")), None)
    ref = results[ref_k][1].reindex(allidx).ffill() if ref_k is not None else None
    out = []
    steps = month_steps(allidx) if rolls else None
    light = None if raw else 0 if initial >= 1000 else 2  # small amounts need the cents, or the line has steps
    for k, (p, s) in enumerate(results):
        s = s.reindex(allidx).ffill().bfill()
        dd = s / s.cummax() - 1
        y = s.resample("YE").last()
        y = pd.concat([pd.Series([s.iloc[0]], index=[s.index[0]]), y]).pct_change().dropna()
        scen = []
        for name, a, b in SCENARIOS:
            a_, b_ = pd.Timestamp(a), pd.Timestamp(b)
            if a_ < s.index[0] or b_ > s.index[-1]:
                scen.append({"name": name, "from": a, "to": b, "return": None, "max_dd": None})
                continue
            w = s.loc[a_:b_]
            scen.append({"name": name, "from": a, "to": b, "return": _f(w.iloc[-1] / w.iloc[0] - 1),
                         "max_dd": _f((w / w.cummax() - 1).min())})
        thin = pd.Series(True, index=s.index)
        if len(s) > 3000 and not raw:
            week = s.index.to_period("W").asi8
            thin = pd.Series(week != np.roll(week, -1), index=s.index)
            thin.iloc[[0, -1]] = True
        k_ = thin.values
        money, sums = wealth(s, initial, monthly, inflation)
        out.append({
            "name": p["name"],
            "metrics": {**metrics(s, rf, ref if ref is not None and k != ref_k else None), **sums, "rebalances": p["_rebalances"]},
            "wealth": [_f(x, 2 if raw else light) for x in money[k_]],
            "vs": results[ref_k][0]["name"] if ref_k is not None else None,
            **({"dates": _days(s.index[k_])} if raw else {}),
            "index": [_f(x, 6 if raw else 5) for x in s[k_]],
            "drawdown": [_f(x, 6 if raw else 4) for x in dd[k_]],
            "rolling": rolling(s, ref if ref is not None and k != ref_k else None, inflation, initial, monthly, steps, light) if rolls else {},
            "yearly": [{"year": d.year, "return": _f(v)} for d, v in y.items()],
            "scenarios": scen,
        })
    days = {} if raw else {"dates": _days(allidx[k_]), "rolling_dates": _days(allidx[::5]) if rolls else []}
    return {**days, "start": allidx[0].strftime("%Y-%m-%d"), "end": allidx[-1].strftime("%Y-%m-%d"),
            "rebalance": rebalance, "results": out, "warnings": warnings, "repairs": repairs, **history}


def correlation(components, start=None, own_only=False):
    for c in components:
        c["chain"] = extend(c["chain"])
    if start is None:
        start = "2015-01-01"
    adj = prices.closes(symbols(components), adjusted=True)
    cols, lost = {}, []
    for c in components:
        notes = {}
        s = spliced(c["chain"], adj, notes, own_only)
        if s is None:
            lost.append((c["label"], notes))
        else:
            cols[c["label"]] = s
    if lost:  # the shares of risk are of the whole portfolio
        return {"labels": [], "matrix": [], "months": 0, "error": T("Calcolo non possibile. {0}", no_history(lost))}
    df = pd.DataFrame(cols).sort_index().ffill()
    if start:
        df = df[df.index >= pd.Timestamp(start)]
    m = df.resample("ME").last().pct_change().dropna(how="all")
    m = m.dropna()
    if len(m) < 6:
        return {"labels": list(cols), "matrix": [], "months": len(m)}
    corr = m.corr()
    # share of the portfolio's volatility due to each holding: weight x covariance with the portfolio / variance
    w = pd.Series({c["label"]: c.get("weight", 0) for c in components}).reindex(corr.columns)
    w = w / w.sum() if w.sum() else w
    with_p = m.cov() @ w
    risk = w * with_p / (w @ with_p) if w @ with_p else w * 0
    return {"weight": [_f(x) for x in w], "risk": [_f(x) for x in risk], "labels": list(corr.columns), "matrix": [[_f(x, 3) for x in row] for row in corr.values],
            "months": len(m),
            "from": m.index[0].strftime("%Y-%m"), "to": m.index[-1].strftime("%Y-%m")}


# ====================================================================== Monte Carlo
def whole_months(df):
    """Without the current month, that is not over."""
    if len(df) and (df.index[-1] + pd.offsets.BDay()).month == df.index[-1].month:
        return df[df.index < df.index[-1].replace(day=1)]
    return df


def montecarlo(components, years=10, initial=None, monthly=0.0, n=5000, method="bootstrap",
               exp_return=None, exp_vol=None, inflation=0.0, block=6, start=None, rebalance="Y", seed=None, own_only=False):
    bt = backtest([{"name": T("Portafoglio"), "components": components}], start=start, rebalance=rebalance, only_series=True, own_only=own_only)
    if "error" in bt:
        return bt
    s = bt["series"]
    returns = lambda x: x.resample("ME").last().pct_change().dropna().values
    mr = returns(whole_months(s))
    mr = mr if len(mr) else returns(s)
    H = int(years * 12)
    rng = np.random.default_rng(seed)
    if method == "normal" or len(mr) < 24:
        mu = (exp_return if exp_return is not None else (1 + mr.mean()) ** 12 - 1)
        sig = exp_vol if exp_vol is not None else mr.std() * np.sqrt(12)
        mu_m = (1 + mu) ** (1 / 12) - 1
        sig_m = sig / np.sqrt(12)
        # lognormal monthly returns with matching arithmetic mean
        s2 = np.log(1 + (sig_m ** 2) / (1 + mu_m) ** 2)
        R = np.exp(rng.normal(np.log(1 + mu_m) - s2 / 2, np.sqrt(s2), size=(n, H))) - 1
    else:
        L = len(mr)
        nb = int(np.ceil(H / block))
        starts = rng.integers(0, L - block + 1, size=(n, nb))
        R = mr[(starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[:, :H]]
    V0 = float(initial) if initial is not None else 10000.0
    vals = np.empty((n, H + 1))
    vals[:, 0] = V0
    v = np.full(n, V0)
    for t in range(H):
        v = v * (1 + R[:, t]) + monthly
        vals[:, t + 1] = v
    path = np.cumprod(np.column_stack([np.ones(n), 1 + R]), axis=1)  # without the deposits, that would hide the falls
    defl = (1 + inflation) ** (np.arange(H + 1) / 12)
    vals_real = vals / defl
    invested = V0 + np.concatenate([[0], np.cumsum(monthly / defl[1:])])  # same euros as the results
    pct = [5, 10, 25, 50, 75, 90, 95]
    bands = {str(p): [_f(x, 2) for x in row] for p, row in zip(pct, np.percentile(vals_real, pct, axis=0))}
    final = vals_real[:, -1]
    hist = np.histogram(final, bins=40)
    return {
        "months": H, "n": n, "method": method if len(mr) >= 24 else "normal",
        "history_months": int(len(mr)), "history_from": bt["start"],
        "hist_cagr": _f(np.prod(1 + mr) ** (12 / len(mr)) - 1), "hist_vol": _f(mr.std() * np.sqrt(12)),
        "bands": bands, "invested": [_f(x, 2) for x in invested],
        "final": {str(p): _f(np.percentile(final, p), 2) for p in pct},
        "prob_loss": _f((final < invested[-1]).mean()),
        "prob_double": _f((final >= 2 * invested[-1]).mean()),
        "worst_path_dd": _f(np.median(np.min(path / np.maximum.accumulate(path, axis=1) - 1, axis=1))),
        "histogram": {"counts": hist[0].tolist(), "edges": [_f(x, 2) for x in hist[1]]},
        "inflation": inflation, **bt["history"],
    }
