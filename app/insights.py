"""Planning helpers: money-weighted return, Italian tax and cost estimates, expected income, buy-only plan."""
import datetime as dt
import json
import math
import re

import pandas as pd

from . import analytics, db, prices
from .lang import T

TAX, TAX_GOV, STAMP = 0.26, 0.125, 0.002  # Italy: capital gains, government bonds, yearly stamp duty


def irr(flows):
    """Yearly rate that brings the flows [(date, amount)] to zero (money put in is negative). None if there is none."""
    flows = [(pd.Timestamp(d), a) for d, a in flows if abs(a) > 1e-9]
    if not flows or min(a for _, a in flows) >= 0 or max(a for _, a in flows) <= 0:
        return None
    t0 = min(d for d, _ in flows)
    ts = [((d - t0).days / 365, a) for d, a in flows]
    f = lambda x: sum(a * math.exp(-x * t) for t, a in ts)  # x = log(1 + rate)
    lo, hi, longest = math.log(.01), math.log(11), max(t for t, _ in ts)
    while f(lo) * f(hi) > 0:  # a strong move in a few days is a huge yearly rate
        lo, hi = lo * 2, hi * 2
        if hi > 80 or -lo * longest > 700:
            return None
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return math.exp((lo + hi) / 2) - 1


# ------------------------------------------------------------------ taxes and costs
def tax_rate(a):
    if a.get("tax_rate") is not None:
        return a["tax_rate"] / 100
    gov = a["asset_class"] == "Obbligazionario" and (
        "governativo" in (a["region"] or "").lower() or (a["isin"] or "").startswith("IT000"))
    return TAX_GOV if gov else TAX


def add_costs(rows, totals):
    """Tax if everything were sold today. Losses do not reduce it: in Italy they cannot offset ETF gains."""
    for r in rows:
        r["tax"] = max(r["pnl"], 0) * tax_rate(r)
        r["net"] = r["value"] - r["tax"]
        r["ter_cost"] = r["value"] * r["ter"] / 100 if r.get("ter") is not None else None
    held = [r for r in rows if r["qty"] > 0]
    totals.update(tax=sum(r["tax"] for r in held), net=sum(r["net"] for r in held),
                  ter_cost=sum(r["ter_cost"] or 0 for r in held), stamp=totals["value"] * STAMP,
                  ter_missing=sum(r["ter"] is None and r["asset_class"] != "Obbligazionario" for r in held))


# ------------------------------------------------------------------ expected income
def coupon_steps(text):
    """'2 fino al 15/06/2029; 3' -> [(2.0, date), (3.0, None)], in every language: it is stored as written. ValueError if it cannot be read."""
    out = []
    for part in filter(None, (p.strip() for p in (text or "").split(";"))):
        m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*%?(?:\s+(?:fino al|until|bis zum|bis|hasta el|hasta)\s+(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}))?", part, re.I)
        if not m or (out and out[-1][1] is None):
            raise ValueError(part)
        until = dt.date(int(m[4]), int(m[3]), int(m[2])) if m[2] else None
        out.append((float(m[1].replace(",", ".")), until))
    return out


def _kind(k):
    return {"cedola": T("cedola"), "rimborso": T("rimborso"), "dividendo": T("dividendo"), "dividendo stimato": T("dividendo stimato")}[k]


def _coupons(a, first, last):
    """Coupon dates walk back from the maturity; quantity is the nominal value."""
    b = prices.bond_info((a["symbol"] or "").removeprefix("BIT:")) or prices.bond_info(a["isin"])
    steps, freq = coupon_steps(a["coupon"]), a["coupon_freq"] or 2
    if not b or not steps:
        return None
    end, out, k = pd.Timestamp(b["maturity"]), [], 0
    while (d := (end - pd.DateOffset(months=k * 12 // freq)).date()) > first:
        rate = next((r for r, until in steps if until is None or d <= until), None)
        if d <= last and rate is not None:
            out.append((d, "cedola", a["qty"] * rate / 100 / freq))
        k += 1
    if first < end.date() <= last:
        out.append((end.date(), "rimborso", a["qty"]))
    return out


def income(months=12):
    """Coupons from the terms of each bond; ETF distributions assume the last 12 months repeat."""
    today = dt.date.today()
    last = (pd.Timestamp(today) + pd.DateOffset(months=months)).date()
    events, missing = [], []
    for p in analytics.portfolio()["positions"]:
        if p["qty"] <= 0:
            continue
        # "ETF" is also what an asset says when nobody chose: a coupon or the bond market say better
        if p["asset_class"] == "Obbligazionario" and (p["coupon"] or (p["symbol"] or "").startswith("BIT:") or "etf" not in (p["instrument"] or "").lower()):
            ev = _coupons(p, today, last)
            if ev is None:
                missing.append({"id": p["id"], "name": p["name"]})
                continue
        else:
            ev = []
            paid = prices.distributions(p["symbol"]) if p["price_source"] == "yahoo" and p["symbol"] else []
            for d, y in paid:
                if (pd.Timestamp(paid[-1][0]) - pd.Timestamp(d)).days > 350:  # the same payment, a year earlier
                    continue
                for n in range(1, months // 12 + 2):
                    nxt = (pd.Timestamp(d) + pd.DateOffset(years=n)).date()
                    if today < nxt <= last:
                        ev.append((nxt, "dividendo stimato", y * p["value"]))
        t = tax_rate(p)
        events += [{"date": d.isoformat(), "name": p["name"], "kind": k, "gross": g,
                    "net": g if k == "rimborso" else g * (1 - t)} for d, k, g in ev]
    events.sort(key=lambda e: (e["date"], e["name"]))
    paid = [e for e in events if e["kind"] != "rimborso"]
    events = [{**e, "kind": _kind(e["kind"])} for e in events]
    return {"events": events, "missing": missing, "gross": sum(e["gross"] for e in paid), "net": sum(e["net"] for e in paid)}


def due():
    """Payments of the last 12 months that should have arrived and are not among the transactions. Amounts are estimates
    on the quantity held the day before; `key` is the nominal date and identifies the payment once confirmed."""
    today = dt.date.today()
    since = today - dt.timedelta(days=365)
    txs = analytics.transactions()
    skipped, out = set(skipped_payments()), []
    for a in analytics.assets():
        mine = [t for t in txs if t["asset_id"] == a["id"]]
        divs = [t for t in mine if t["kind"] == "DIV"]
        sym, unit = a["symbol"], []  # (date, kind, gross for one share or one euro of nominal value)
        if a["coupon"]:
            unit = [e for e in _coupons({**a, "qty": 1}, since, today) or [] if e[1] == "cedola"]
        elif a["price_source"] == "yahoo" and sym and mine and a["asset_class"] != "Obbligazionario":
            px = prices.closes([sym], adjusted=False)[sym].dropna()
            for d, y in prices.distributions(sym):
                before = px[px.index < pd.Timestamp(d)]
                if len(before):
                    unit.append((dt.date.fromisoformat(d), "dividendo", y * before.iloc[-1]))
        for d, kind, g in sorted(unit):
            key = d.isoformat()
            if kind == "cedola":  # banks pay on the next working day
                d += dt.timedelta(days=7 - d.weekday() if d.weekday() > 4 else 0)
            qty = analytics.compute_positions([a], [t for t in mine if t["date"] < key])[a["id"]]["qty"]
            if qty <= 0 or d > today:
                continue
            # already there: confirmed here, or written by hand / imported around that date
            hit = next((t for t in divs if t["ext_id"] == "inc:" + key), None) or next(
                (t for t in divs if not (t["ext_id"] or "").startswith("inc:")
                 and -10 <= (dt.date.fromisoformat(t["date"]) - d).days <= 45), None)
            if hit:
                divs.remove(hit)
            elif f"{a['id']}:{key}" not in skipped:
                out.append({"asset_id": a["id"], "key": key, "date": d.isoformat(), "name": a["name"], "kind": _kind(kind),
                            "gross": round(g * qty, 2), "net": round(g * qty * (1 - tax_rate(a)), 2)})
    return {"items": sorted(out, key=lambda e: (e["date"], e["name"])), "skipped": len(skipped)}


def skipped_payments():
    r = db.one("SELECT value FROM settings WHERE key='income_skip'")
    return json.loads(r["value"]) if r else []


# ------------------------------------------------------------------ new money, no sales
def buy_plan(positions, targets, cash, min_order=0.0):
    """Whole shares to buy with new cash to get closer to the target weights by region, without selling.
    What is held in a region with target 0 is never bought, but it counts in the weights as on the page."""
    g = {k: {"value": 0.0, "items": []} for k, w in targets.items() if w > 0}
    for p in positions:
        k = p["region"] or "n/d"
        if k in g and p["qty"] > 0 and p["last"]:
            g[k]["value"] += p["value"]
            g[k]["items"].append(p)
    empty = [k for k, x in g.items() if not x["items"]]
    tot = sum(targets[k] for k in g if k not in empty)
    w = {k: targets[k] / tot for k in g if k not in empty}
    if not w:
        return {"orders": [], "left": cash, "empty": empty, "full": None}
    rest = sum(p["value"] for p in positions if p["qty"] > 0 and targets.get(p["region"] or "n/d", 1) <= 0)
    total = sum(g[k]["value"] for k in w) + rest
    unit, lot = {}, {}
    for k in w:  # two ETFs in one region: buy the larger one
        p = max(g[k]["items"], key=lambda p: p["value"])
        lot[k] = 1000 if p["price_mult"] == .01 else 1  # government bonds are sold by 1,000 of nominal value
        unit[k] = (p, p["last"] * (p["price_mult"] or 1) * lot[k])
    use = set(w)
    while True:
        gap = {k: w[k] * (total + cash) - g[k]["value"] for k in use}
        need = {k: x for k, x in gap.items() if x > 0}
        scale = min(1, cash / sum(need.values())) if need else 0
        n = {k: int(x * scale / unit[k][1] + 1e-9) for k, x in need.items()}
        left = cash - sum(q * unit[k][1] for k, q in n.items())
        while True:  # what the rounding left over goes to the largest gaps
            best = max((k for k in need if unit[k][1] <= left + 1e-9 and gap[k] - n[k] * unit[k][1] >= unit[k][1] / 2),
                       key=lambda k: gap[k] - n[k] * unit[k][1], default=None)
            if best is None:
                break
            n[best] += 1
            left -= unit[best][1]
        small = [k for k, q in n.items() if 0 < q * unit[k][1] < min_order]
        if not small:
            break
        use.discard(min(small, key=lambda k: n[k] * unit[k][1]))
    after = total + cash - left
    orders = [{"region": k, "name": unit[k][0]["name"], "symbol": unit[k][0]["symbol"], "qty": n.get(k, 0) * lot[k],
               "price": unit[k][0]["last"], "amount": n.get(k, 0) * unit[k][1], "before": g[k]["value"] / total,
               "after": (g[k]["value"] + n.get(k, 0) * unit[k][1]) / after, "target": w[k]} for k in w]
    orders.sort(key=lambda o: -o["amount"])
    return {"orders": orders, "left": left, "empty": empty, "full": None if rest else max(0, max(g[k]["value"] / w[k] for k in w) - total)}
