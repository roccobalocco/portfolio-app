"""First access and the sample portfolio (demo.json, built by scripts/demo.py).

While the sample is loaded the account holds nothing else: it loads only into an empty account, and `guard` refuses every
change to assets and transactions. So removing it can never touch the user's own rows. Two settings, part of the user's data:
welcome = the first question has been answered, demo = ids of the sample assets."""
import json
from pathlib import Path

from fastapi import HTTPException

from . import db, lang
from .lang import T

DATA = json.loads((Path(__file__).parent / "demo.json").read_text(encoding="utf-8"))
LOCKED = ("/api/assets", "/api/transactions", "/api/import", "/api/restore")  # payments may be confirmed: they go away with their asset


def _setting(key, default=None):
    r = db.one("SELECT value FROM settings WHERE key=?", (key,))
    return json.loads(r["value"]) if r else default


def _put(key, value):
    db.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (key, json.dumps(value)))


def ids():
    out = _setting("demo", [])
    if not all(type(i) is int for i in out):  # a damaged backup: restore refuses it
        raise ValueError("demo")
    return out


def _empty():
    return not db.one("SELECT 1 AS x FROM assets UNION ALL SELECT 1 FROM transactions LIMIT 1")


def state():
    return {"demo": bool(ids()), "welcome": _empty() and not _setting("welcome")}


def answered():
    _put("welcome", True)


def guard(method, path):
    if method not in ("GET", "HEAD") and path.startswith(LOCKED) and ids():
        raise HTTPException(409, T("Il portafoglio di esempio non si modifica: eliminalo e poi inserisci i tuoi dati"), {"X-Demo": "1"})


def _strategy():
    return T("Esempio 60/20/20")


def load():
    answered()  # written first: it takes the write lock, so two calls at once cannot both find the account empty
    if not _empty():
        raise HTTPException(409, T("L'esempio si carica solo in un portafoglio senza titoli e movimenti: nessuna modifica"))
    new = []
    for a in DATA["assets"]:
        a = {**a, "name": T("{0} (esempio)", a["name"].removesuffix(" (esempio)"))}
        txs = a.pop("transactions")
        new.append(db.execute(f"INSERT INTO assets({','.join(a)}) VALUES ({','.join('?' * len(a))})", tuple(a.values())))
        for t in txs:
            db.execute("INSERT INTO transactions(asset_id,date,kind,quantity,price,note) VALUES (?,?,?,?,?,'Esempio')", (new[-1], *t))
    _put("demo", new)
    mine = _setting("strategies", [])
    if not mine:
        _put("strategies", [{**DATA["strategy"], "name": _strategy()}])


def remove():
    gone = ids()
    for i in gone:
        db.execute("DELETE FROM assets WHERE id=?", (i,))  # everything that hangs on an asset goes with it
    if not gone:
        return
    # ids can be used again: nothing that names the old ones may stay
    skipped = [s for s in _setting("income_skip", []) if int(s.split(":")[0]) not in gone]
    db.execute("DELETE FROM settings WHERE key IN ('demo','income_skip')")
    if skipped:
        _put("income_skip", skipped)
    if _setting("strategies"):
        _put("strategies", [s for s in _setting("strategies") if s["name"] not in lang.each(_strategy)])  # it may have been loaded in another language
