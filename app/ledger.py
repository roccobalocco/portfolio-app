"""Opening balance and adjustments, derived from the broker statements and the real transactions.

The statement says how much is held on a given day. Walking back from it through the known transactions
gives what was already there at the start of the history: that becomes the opening balance. When older
transactions are added later the opening balance shrinks by itself, so nothing is counted twice."""
from itertools import groupby

from . import analytics, db
from .lang import T

EPS = 1e-6
DERIVED = ("opening", "adjust")


class LedgerError(ValueError):
    pass


def opening_date():
    r = db.one("SELECT value FROM settings WHERE key='opening_date'")
    return r["value"] if r else analytics.today()[:4] + "-01-01"


def set_opening_date(d):
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('opening_date',?)", (d,))


def _insert(aid, date, kind, qty, price, note, source):
    db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,note,source) VALUES (?,?,?,?,?,0,?,?)",
               (aid, date, kind, round(qty, 9), price, note, source))


def detach(aid):
    """The user takes over a derived row: keep the rows as they are and stop recomputing them."""
    db.execute("DELETE FROM statements WHERE asset_id=?", (aid,))
    db.execute("UPDATE transactions SET source='' WHERE asset_id=?", (aid,))


def _it(d):
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}"


def _back(txs, held):
    """From the last to the first. A purchase of more than is held comes after the sales of the same day: see analytics.transactions."""
    for _, day in groupby(reversed(txs), key=lambda t: t["date"]):
        wait = []
        for t in day:
            if t["kind"] == "BUY" and t["quantity"] > held + EPS:
                wait.append(t)
                continue
            held += t["quantity"] if t["kind"] == "SELL" else -t["quantity"]
            yield t
        for t in wait:
            held -= t["quantity"]
            yield t


def rebuild():
    start = opening_date()
    for a in analytics.assets():
        stm = db.rows("SELECT * FROM statements WHERE asset_id=? ORDER BY date", (a["id"],))
        if not stm:
            continue
        aid, m = a["id"], a["price_mult"] or 1.0
        db.execute("DELETE FROM transactions WHERE asset_id=? AND source IN ('opening','adjust')", (aid,))
        real = [t for t in analytics.recorded() if t["asset_id"] == aid and t["kind"] != "DIV"]
        first = stm[0]
        qty, cost = first["qty"], first["cost"]
        for t in _back([t for t in real if t["date"] <= first["date"]], qty):
            q, amount = t["quantity"], t["quantity"] * t["price"] * m
            if t["kind"] == "BUY":
                qty, cost = qty - q, cost - amount - (t["fees"] or 0)
            else:  # a sale leaves the average cost unchanged; if everything was sold, assume no gain
                cost += cost / qty * q if qty > EPS else amount
                qty += q
            if qty < -EPS or (qty > EPS and cost <= 0):
                raise LedgerError(T("{0}: i movimenti fino al {1} non tornano con i {2} pezzi dell'estratto di quel giorno. Controlla quantità, prezzi e date, "
                                    "oppure carica un estratto più recente.", a["name"], _it(first["date"]), f"{first['qty']:g}"))
        if qty > EPS:
            day = min([start, first["date"]] + [t["date"] for t in real])
            _insert(aid, day, "BUY", qty, cost / (qty * m), "Saldo iniziale (calcolato)", "opening")
        for s in stm[1:]:
            txs = [t for t in analytics.transactions() if t["asset_id"] == aid and t["date"] <= s["date"]]
            p = analytics.compute_positions([a], txs)[aid]
            diff = s["qty"] - p["qty"]
            if abs(diff) <= EPS:
                continue
            fallback = s["price"] or (s["cost"] / (s["qty"] * m) if s["qty"] else 0)
            px = (s["cost"] - p["cost"]) / (diff * m) if diff > 0 else fallback
            _insert(aid, s["date"], "BUY" if diff > 0 else "SELL", abs(diff), px if px > 0 else fallback,
                    "Rettifica da estratto (calcolata)", "adjust")
