"""Import broker files: executed orders become transactions, portfolio statements set the opening balance."""
import json
import os
import re
from collections import Counter

import pandas as pd

from . import analytics, db, ledger, prices
from .lang import T
from .readers import ISIN_RE, norm

# Optional LOCAL overrides (gitignored): data/symbols.json
#   {"<ISIN>": {"symbol": "...", "proxy": "A,B", "region": "...", "area": "..."}}
OVERRIDES_PATH = os.path.join(db.BASE_DIR, "data", "symbols.json")

MARKET_SUFFIX = {"XETRA": [".DE", ".F"], "FRA": [".F", ".DE"], "AFF": [".MI"], "ETF": [".MI"], "MTA": [".MI"], "ETFPLUS": [".MI"], "EXM": [".MI"], "MIL": [".MI"],
                 "MI": [".MI"], "EURONEXT": [".PA", ".AS"], "LSE": [".L"]}


def overrides():
    try:
        with open(OVERRIDES_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def guess_symbol(isin, broker_symbol="", market=""):
    """Try the broker's ticker on Yahoo suffixes matching the market, then an ISIN search.
    Without a known market the ticker alone may be another company: G is Genpact in New York and Generali in Milan."""
    base, _, bsuf = (broker_symbol or "").partition(".")
    tries = []
    if base:
        sufs = MARKET_SUFFIX.get((market or "").upper(), []) + MARKET_SUFFIX.get(bsuf.upper(), [])
        tries = [base + s for s in dict.fromkeys(sufs)]
    for s in tries:
        q = prices._load_quote(s)
        if q and q["currency"] == "EUR":
            return s
    cands = prices.resolve(isin)
    return cands[0]["symbol"] if cands else ""


def find_symbol(isin):
    """Symbol with a quote for an ISIN alone, "" if none. Only the exact bond: a nearby one is a guess that needs the user."""
    bond = "BIT:" + isin
    return bond if prices._load_quote(bond) else guess_symbol(isin)


BOND = dict(asset_class="Obbligazionario", area="Obbligazioni", region="Italia (governativo)", price_mult=0.01)


def _is_bond(isin, name="", instrument=""):
    """Quoted in % of the nominal value? A wrong answer is a value 100 times too big or too small.
    IT000 alone does not tell: it starts the ISIN of government bonds and also of Italian shares."""
    kind = instrument.lower()
    if re.search(r"\b(et[fcnp]s?|fond[oi]|funds?|sicav)\b", kind):
        return False
    if re.search(r"obblig|bond|btp|titol\w* di stato", kind) or re.match(r"(btp|bot|cct|ctz)\b", name, re.I):
        return True
    if "azion" in kind or not isin.startswith("IT000"):
        return False
    return bool(prices.bond_info(isin)) or not guess_symbol(isin)


def _currency(v):
    """Code of a foreign currency, "" for the euro and for a cell that is not a currency ("valuta" is also the value date)."""
    v = str(v or "").strip()
    if v == "GBp" or v.upper() == "GBX":
        return "GBp"
    v = {"ZAC": "ZAc"}.get(v.upper(), v.upper())
    return v if re.fullmatch(r"[A-Z]{3}|ZAc", v) and v != "EUR" else ""


def _rate(currency, day):
    """Euro for one unit on that day, None if unknown."""
    symbol, mult = prices._fx_symbol(currency)
    fx = prices.closes([symbol], adjusted=False, eur=False)
    s = [] if fx.empty else fx[symbol].dropna()[:day]
    return float(s.iloc[-1]) * mult if len(s) and (pd.Timestamp(day) - s.index[-1]).days <= 10 else None


def _no_rate(currency):
    return T("prezzi in {0} e cambio di quel giorno non disponibile: riprova più tardi, oppure scrivi i prezzi in euro", currency)


def _in_euro(currency):
    return T("prezzi in {0} convertiti con il cambio di quel giorno", currency)


def _also(r, why):
    return {**r, "warn": ". ".join(filter(None, [r.get("warn"), why]))}


def _prepare(positions, date):
    """Prices in euro, and one row for each ISIN: a statement may have more, one for each account or market."""
    out, at = [], {}
    for r in positions:
        cur = "" if r.get("skip") else _currency(r["currency"])
        if cur:
            k = _rate(cur, date)
            if k:
                r = {**r, "avg_price": r["avg_price"] and r["avg_price"] * k, "price": r["price"] and r["price"] * k}
                r = r if r["cost_value"] else _also(r, _in_euro(cur))
            elif r["cost_value"]:  # already in euro
                r = {**r, "price": None}
            else:
                r = {**r, "skip": _no_rate(cur)}
        i = None if r.get("skip") else at.get(r["isin"])
        if i is None:
            if not r.get("skip"):
                at[r["isin"]] = len(out)
            out.append(r)
            continue
        old = out[i]
        if all(old[f] == r[f] for f in ("qty", "avg_price", "cost_value")):  # e.g. the same table in two sheets
            out[i] = _also(old, T("due righe uguali nell'estratto: contata una volta sola"))
            continue
        qty = old["qty"] + r["qty"]
        out[i] = _also({**old, "qty": qty, "avg_price": ((old["avg_price"] or 0) * old["qty"] + (r["avg_price"] or 0) * r["qty"]) / qty if qty else 0,
                        "cost_value": old["cost_value"] + r["cost_value"] if old["cost_value"] and r["cost_value"] else None,
                        "price": old["price"] or r["price"], "accrued": old["accrued"] + r["accrued"]},
                       T("più righe nell'estratto: quantità e costi sommati"))
    return out


def _guess_asset(r, known):
    bond = _is_bond(r["isin"], r["name"], r["instrument"])
    base = dict(isin=r["isin"], name=r["name"], instrument=r["instrument"], currency=r["currency"] or "EUR",
                notes="")
    if bond:
        cands = prices.bond_candidates(r["isin"], r["price"])
        sym = "BIT:" + cands[0]["isin"] if cands else ""
    else:
        sym = overrides().get(r["isin"], {}).get("symbol") or guess_symbol(r["isin"], r.get("broker_symbol"), r.get("market"))
    if not sym and (sym := known(r["isin"])):  # the symbol says better than the ISIN if it is a bond
        bond = sym.startswith("BIT:") or bond and "obblig" in r["instrument"].lower()
    if bond:
        base.update(**BOND, symbol=sym, proxy_symbol="", price_source="yahoo" if sym else "manual",
                    manual_price=r["price"], accrued=r["accrued"] or 0)
        k = overrides().get(r["isin"], {})
        if k.get("proxy"):
            base["proxy_symbol"] = k["proxy"]
        return base
    k = overrides().get(r["isin"], {})
    proxy, region, area = k.get("proxy", ""), k.get("region", ""), k.get("area", "Sviluppati")
    base.update(symbol=sym, proxy_symbol=proxy, asset_class="Azionario", area=area, region=region,
                price_source="yahoo" if sym else "manual", price_mult=1.0,
                manual_price=None if sym else r["price"], accrued=0)
    return base


def _insert_asset(spec):
    return db.execute(f"INSERT INTO assets({','.join(spec)}) VALUES ({','.join('?' * len(spec))})", tuple(spec.values()))


def _import_positions(positions, date, known):
    """Record the statement; ledger.rebuild() turns it into opening balance and adjustments."""
    out = []
    by_isin = {a["isin"]: a for a in analytics.assets() if a["isin"]}
    for r in positions:
        if why := r.get("skip") or r.get("warn"):
            out.append({"isin": r["isin"], "name": r["name"], "action": why})
        if r.get("skip"):
            continue
        a = by_isin.get(r["isin"])
        if a is None:
            spec = _guess_asset(r, known)
            a = by_isin[r["isin"]] = {**spec, "id": _insert_asset(spec)}
            out.append({"isin": r["isin"], "name": r["name"], "action": T("nuovo titolo"),
                        "symbol": spec["symbol"] or "prezzo manuale"})  # Italian: import.ts compares it
        m = a["price_mult"] or 1.0
        cost = r["cost_value"] or r["qty"] * r["avg_price"] * m
        # the first statement replaces nothing: positions typed by hand before it are real transactions
        db.execute("INSERT OR REPLACE INTO statements(asset_id,date,qty,cost,price) VALUES (?,?,?,?,?)",
                   (a["id"], date, r["qty"], cost, r["price"]))
        latest = db.one("SELECT MAX(date) AS d FROM statements WHERE asset_id=?", (a["id"],))["d"] == date
        if latest and m != 1:
            db.execute("UPDATE assets SET accrued=? WHERE id=?", (r["accrued"], a["id"]))
        if a["price_source"] == "manual" and r["price"]:
            db.execute("INSERT OR REPLACE INTO manual_prices(asset_id,date,price) VALUES (?,?,?)", (a["id"], date, r["price"]))
            if latest:
                db.execute("UPDATE assets SET manual_price=? WHERE id=?", (r["price"], a["id"]))
    present, refused = {r["isin"] for r in positions}, {norm(r["name"]) for r in positions if r.get("skip")}
    # with a mistyped ISIN and an unknown name, any of the others may be in the statement
    lost = {norm(r["name"]) for r in positions if not ISIN_RE.match(r["isin"])} - {norm(a["name"]) for a in by_isin.values()}
    if positions and not lost:
        pos = analytics.compute_positions(analytics.assets(), analytics.transactions())
        for isin, a in by_isin.items():
            if isin not in present and norm(a["name"]) not in refused and pos.get(a["id"], {}).get("qty", 0) > 0:
                out.append({"isin": isin, "name": a["name"],
                            "action": T("non presente nell'estratto: nessuna modifica, se l'hai venduto registra la vendita")})
    return out


def _same_time(a, b):
    """The same moment, written in one of the two without the seconds or without the time."""
    a, b = (x.removesuffix("T00:00:00").removesuffix(":00") for x in (a, b))
    return a.startswith(b) or b.startswith(a)


def _clock(when):
    """Does it have a time, and not only the midnight of a date cell?"""
    return "T" in when and not when.endswith("T00:00:00")


def _import_orders(files_orders, mapping, known):
    out = []
    al = analytics.assets()
    by_isin = {a["isin"]: a["id"] for a in al if a["isin"]}
    names = Counter(norm(a["name"]) for a in al)
    by_name = {norm(a["name"]): a["id"] for a in al if names[norm(a["name"])] == 1}
    ids = {a["id"] for a in al}
    txs = analytics.transactions()
    seen = {t["ext_id"] for t in txs if t["ext_id"]}
    manual = Counter((t["asset_id"], t["date"], t["kind"], round(t["quantity"], 6), round(t["price"], 4))
                     for t in txs if not t["ext_id"] and not t["source"])
    timed = {}  # (security, kind, moment) -> its orders: one that was executed in part comes back whole in a later file
    for t in txs:
        if len(x := (t["ext_id"] or "").split("|")) > 4 and _clock(x[0]) and x[3] == str(t["quantity"]):  # not one corrected by hand
            timed.setdefault((t["asset_id"], t["kind"], x[0]), []).append((t["id"], t["quantity"], t["ext_id"]))
    imported = {}  # what other files already brought, to recognise an order written there with more or less of its time
    for t in txs:
        if t["ext_id"] and t["kind"] != "DIV":
            when, name = (t["ext_id"] + "|").split("|")[:2]
            imported.setdefault((t["asset_id"], t["date"], t["kind"], round(t["quantity"], 6), round(t["price"], 4)), []).append((when, name, None))
    held = {r["asset_id"] for r in db.rows("SELECT DISTINCT asset_id FROM statements")}
    start = ledger.opening_date()
    todo = []
    for file, orders in enumerate(files_orders):
        # two identical orders inside one file are two orders; the same order in two files is one
        n = Counter()
        for o in orders:
            base = "|".join(map(str, (o["when"], norm(o["name"]), o["kind"], o["qty"], o["price"])))
            todo.append({**o, "ext_id": f"{base}|{n[base]}", "file": file})
            n[base] += 1
    together = {}  # rows of one file are different orders
    for o in todo:
        together.setdefault(o["file"], set()).add(o["ext_id"])
    for o in sorted(todo, key=lambda x: x["when"] or ""):
        row = {k: o[k] for k in ("name", "when", "kind", "qty", "price", "fees")}
        out.append(row)
        if o.get("skip"):
            row.update(state="skip", why=o["skip"])
            continue
        if o["ext_id"] in seen:
            row.update(state="dup", why=T("già importato"))
            continue
        seen.add(o["ext_id"])
        day = o["when"][:10]
        if cur := _currency(o.get("currency")):
            k = _rate(cur, day)
            if k is None:
                row.update(state="skip", why=_no_rate(cur))
                continue
            o = _also({**o, "price": o["price"] * k}, _in_euro(cur))
            row["price"] = o["price"]
        aid = by_isin.get(o["isin"]) or by_name.get(norm(o["name"]))
        if aid is None:
            choice = str(mapping.get(o["name"], ""))
            if choice == "new":
                sym = known(o["isin"]) if o["isin"] else ""
                bond = sym.startswith("BIT:") or not sym and _is_bond(o["isin"], o["name"])
                if bond and not sym and prices.bond_info(o["isin"]):
                    sym = "BIT:" + o["isin"]
                bond = {**BOND, "instrument": "Obbligazione"} if bond else {}
                aid = _insert_asset({**dict(name=o["name"], isin=o["isin"], symbol=sym, price_source="yahoo" if sym else "manual",
                                            price_mult=1.0, manual_price=o["price"]), **bond})
                ids.add(aid)
                by_name[norm(o["name"])] = aid
            elif choice.isdigit() and int(choice) in ids:
                aid = int(choice)
            else:
                row.update(state="unmatched", why=T("titolo da abbinare"))
                continue
        if aid in held and day < start:
            row.update(state="skip", why=T("precede l'inizio dello storico: è già nel saldo iniziale"))
            continue
        key = (aid, day, o["kind"], round(o["qty"], 6), round(o["price"], 4))
        if manual[key]:
            manual[key] -= 1
            row.update(state="dup", why=T("uguale a un movimento inserito a mano"))
            continue
        when, name, others = o["when"], norm(o["name"]), imported.setdefault(key, [])
        same = next((x for x in others if x[2] != o["file"] and (x[1] != name if x[0] == when else _same_time(x[0], when))), None)
        if same:
            others.remove(same)
            row.update(state="dup", why=T("già importato da un altro file"))
            continue
        others.append((when, name, o["file"]))
        parts = timed.setdefault((aid, o["kind"], when), []) if _clock(when) else []
        part = [x for x in parts if x[2] not in together[o["file"]]]
        if len(part) == 1 and part[0][1] > o["qty"]:
            row.update(state="dup", why=T("già importato da un altro file"))
            continue
        if len(part) == 1:
            parts.remove(part[0])
            parts.append((part[0][0], o["qty"], o["ext_id"]))
            db.execute("UPDATE transactions SET quantity=?,price=?,fees=?,ext_id=? WHERE id=?", (o["qty"], o["price"], o["fees"], o["ext_id"], part[0][0]))
            row.update(state="new", why=". ".join(filter(None, [T("completa un ordine già importato in parte"), o.get("warn")])))
            continue
        tid = db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note,ext_id) VALUES (?,?,?,?,?,?,?,?)",
                   (aid, day, o["kind"], o["qty"], o["price"], o["fees"], "importato dal broker", o["ext_id"]))
        parts.append((tid, o["qty"], o["ext_id"]))
        row.update(state="new", why=o.get("warn", ""))
    return out


def run(files_orders, positions, date, mapping=None, opening=None, known=lambda isin: ""):
    """files_orders: one list of orders per file. Works inside the current session: the caller decides
    whether to keep the result (import) or discard it (preview). known(isin): symbol found by other means, or ""."""
    if opening:
        ledger.set_opening_date(opening)
    elif not db.one("SELECT 1 AS x FROM settings WHERE key='opening_date'"):
        ledger.set_opening_date(date[:4] + "-01-01")
    positions = _prepare(positions, date)
    actions = _import_positions(positions, date, known)
    orders = _import_orders(files_orders, mapping or {}, known)
    try:
        ledger.rebuild()
    except ledger.LedgerError as e:  # a number read in the wrong way may be the reason
        doubts = sorted((x for part in (positions, *files_orders) for x in part if x.get("warn")), key=lambda x: "skip" not in x)
        raise ledger.LedgerError(" ".join([str(e), ". ".join([x["warn"] for x in doubts[:10]]
                                                             + ([T("Altre righe da controllare: {0}", len(doubts) - 10)] if len(doubts) > 10 else []))]).strip())
    names = {a["id"]: a for a in analytics.assets()}
    short = analytics.oversold()
    for aid in dict.fromkeys(t["asset_id"] for t in analytics.transactions() if t["id"] in short):
        actions.append({"isin": names[aid]["isin"], "name": names[aid]["name"],
                        "action": T("venduti più pezzi di quelli registrati: manca un acquisto, aggiungilo o carica un estratto")})
    pos = analytics.compute_positions(list(names.values()), analytics.transactions())
    derived = [{"name": names[t["asset_id"]]["name"], "date": t["date"], "source": t["source"], "kind": t["kind"],
                "qty": t["quantity"], "price": t["price"], "final_qty": pos[t["asset_id"]]["qty"]}
               for t in analytics.transactions() if t["source"]]
    return {"orders": orders, "positions": sum("skip" not in r for r in positions), "actions": actions, "derived": derived}
