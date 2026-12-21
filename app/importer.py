"""Import / reconcile a broker 'Portafoglio di sintesi' statement (pasted text)."""
import json
import os
import re

from . import analytics, db, prices

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")

# Optional LOCAL overrides (gitignored): data/symbols.json
#   {"<ISIN>": {"symbol": "...", "proxy": "A,B", "region": "...", "area": "..."}}
OVERRIDES_PATH = os.path.join(db.BASE_DIR, "data", "symbols.json")

MARKET_SUFFIX = {"XETRA": [".DE", ".F"], "FRA": [".F", ".DE"], "AFF": [".MI"], "ETF": [".MI"], "MTA": [".MI"],
                 "MI": [".MI"], "EURONEXT": [".PA", ".AS"], "LSE": [".L"]}


def overrides():
    try:
        with open(OVERRIDES_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guess_symbol(isin, broker_symbol="", market=""):
    """Try the broker's ticker on Yahoo suffixes matching the market, then an ISIN search."""
    base, _, bsuf = (broker_symbol or "").partition(".")
    tries = []
    if base:
        sufs = MARKET_SUFFIX.get((market or "").upper(), []) + MARKET_SUFFIX.get(bsuf.upper(), [])
        tries = [base + s for s in dict.fromkeys(sufs + [".MI", ".DE"])]
    for s in tries:
        q = prices._safe(prices._quote_one, s)
        if q and q["currency"] == "EUR":
            return s
    cands = prices.resolve(isin)
    return cands[0]["symbol"] if cands else ""


def num(s):
    s = (s or "").strip().replace("€", "").replace(" ", "")
    if not s:
        return None
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse(text):
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in re.split(r"\t|\s{2,}", line.strip()) if p.strip()]
        if len(parts) < 13 or not ISIN_RE.match(parts[1]):
            continue
        out.append({
            "name": parts[0], "isin": parts[1], "broker_symbol": parts[2], "market": parts[3],
            "instrument": parts[4], "currency": parts[5], "qty": num(parts[6]), "avg_price": num(parts[7]),
            "cost_value": num(parts[9]), "price": num(parts[10]), "value": num(parts[12]),
            "accrued": num(parts[16]) if len(parts) > 16 else 0.0,
        })
    return out


def _guess_asset(r):
    bond = "obblig" in r["instrument"].lower() or r["isin"].startswith("IT000")
    base = dict(isin=r["isin"], name=r["name"], instrument=r["instrument"], currency=r["currency"] or "EUR",
                notes="")
    if bond:
        cands = prices.bond_candidates(r["isin"], r["price"])
        sym = "BIT:" + cands[0]["isin"] if cands else ""
        base.update(symbol=sym, proxy_symbol="", asset_class="Obbligazionario", area="Obbligazioni",
                    region="Italia (governativo)", price_source="yahoo" if sym else "manual", price_mult=0.01,
                    manual_price=r["price"], accrued=r["accrued"] or 0)
        k = overrides().get(r["isin"], {})
        if k.get("proxy"):
            base["proxy_symbol"] = k["proxy"]
        return base
    k = overrides().get(r["isin"], {})
    sym = k.get("symbol") or guess_symbol(r["isin"], r.get("broker_symbol"), r.get("market"))
    proxy, region, area = k.get("proxy", ""), k.get("region", ""), k.get("area", "Sviluppati")
    base.update(symbol=sym, proxy_symbol=proxy, asset_class="Azionario", area=area, region=region,
                price_source="yahoo" if sym else "manual", price_mult=1.0,
                manual_price=None if sym else r["price"], accrued=0)
    return base


def reconcile(text, date, preview=False):
    rows = parse(text)
    al = {a["isin"]: a for a in analytics.assets() if a["isin"]}
    pos = analytics.compute_positions(list(al.values()), analytics.transactions())
    actions = []
    for r in rows:
        a = al.get(r["isin"])
        if a is None:
            spec = _guess_asset(r)
            act = {"isin": r["isin"], "name": r["name"], "action": "nuovo titolo", "symbol": spec["symbol"]}
            if not preview:
                cols = ",".join(spec)
                aid = db.execute(f"INSERT INTO assets({cols}) VALUES ({','.join('?' * len(spec))})",
                                 tuple(spec.values()))
                a = db.one("SELECT * FROM assets WHERE id=?", (aid,))
            cur_qty, cur_cost, mult = 0.0, 0.0, spec["price_mult"]
            actions.append(act)
        else:
            p = pos[a["id"]]
            cur_qty, cur_cost, mult = p["qty"], p["cost"], a["price_mult"] or 1.0
        diff = (r["qty"] or 0) - cur_qty
        if abs(diff) > 1e-9:
            if diff > 0:
                target = (r["qty"] or 0) * (r["avg_price"] or 0) * mult
                px = (target - cur_cost) / (diff * mult) if cur_qty > 0 else r["avg_price"]
                kind = "BUY"
            else:
                px, kind = r["price"], "SELL"
            actions.append({"isin": r["isin"], "name": r["name"], "action": f"{kind} {abs(diff):g} @ {px:.4f}"})
            if not preview:
                db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note) VALUES (?,?,?,?,?,?,?)",
                           (a["id"], date, kind, abs(diff), px, 0, "import estratto conto"))
        if a is not None and (a["price_mult"] or 1) != 1 and not preview:
            db.execute("UPDATE assets SET accrued=? WHERE id=?", (r["accrued"] or 0, a["id"]))
        if a is not None and a["price_source"] == "manual" and r["price"]:
            if not preview:
                db.execute("INSERT OR REPLACE INTO manual_prices(asset_id,date,price) VALUES (?,?,?)",
                           (a["id"], date, r["price"]))
                db.execute("UPDATE assets SET manual_price=?, accrued=? WHERE id=?",
                           (r["price"], r["accrued"] or 0, a["id"]))
            actions.append({"isin": r["isin"], "name": r["name"], "action": f"prezzo manuale {r['price']}"})
    # positions held but absent from statement
    present = {r["isin"] for r in rows}
    for isin, a in al.items():
        if isin not in present and pos[a["id"]]["qty"] > 0:
            actions.append({"isin": isin, "name": a["name"],
                            "action": "non presente nell'estratto (nessuna modifica: vendilo a mano se chiuso)"})
    return {"parsed": len(rows), "actions": actions, "preview": preview}
