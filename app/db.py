"""Storage. Every API request works on one SQLite connection (a "session"), all or nothing:
- local mode: the file data/portfolio.db
- cloud mode: an in-memory database filled from the user's Firestore document (see cloud.py)
Market prices are not personal data and live in a separate cache file."""
import contextlib
import contextvars
import datetime as dt
import glob
import logging
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("PORTFOLIO_DB", os.path.join(BASE_DIR, "data", "portfolio.db"))
CACHE_PATH = os.environ.get("PRICE_CACHE_DB", os.path.join(BASE_DIR, "data", "cache.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    isin          TEXT,
    name          TEXT NOT NULL,
    symbol        TEXT,              -- Yahoo Finance symbol (es. VWCE.DE) o BIT:<ISIN> per Borsa Italiana
    proxy_symbol  TEXT,              -- catena di proxy per lo storico, separati da virgola
    asset_class   TEXT DEFAULT 'Azionario',
    area          TEXT DEFAULT 'Sviluppati',
    region        TEXT DEFAULT '',
    instrument    TEXT DEFAULT 'ETF',
    currency      TEXT DEFAULT 'EUR',
    price_source  TEXT DEFAULT 'yahoo',  -- yahoo | manual | fixed (manual_price sempre, es. BTP a 100)
    price_mult    REAL DEFAULT 1.0,      -- 0.01 per obbligazioni quotate a % del nominale
    manual_price  REAL,
    accrued       REAL DEFAULT 0,        -- rateo maturato totale (EUR)
    notes         TEXT DEFAULT '',
    replication   TEXT DEFAULT '',       -- '' = automatica | physical | synthetic
    ter           REAL,                  -- costo annuo dell'ETF in %
    tax_rate      REAL,                  -- imposta in %, NULL = automatica (26, titoli di Stato 12,5)
    coupon        TEXT DEFAULT '',       -- cedola annua in %, es. '2 fino al 15/06/2029; 3'
    coupon_freq   INTEGER DEFAULT 2      -- cedole all'anno
);
CREATE TABLE IF NOT EXISTS transactions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id  INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    date      TEXT NOT NULL,
    kind      TEXT NOT NULL,          -- BUY | SELL | DIV (dividendo/cedola, importo in 'price')
    quantity  REAL NOT NULL DEFAULT 0,
    price     REAL NOT NULL DEFAULT 0,
    fees      REAL NOT NULL DEFAULT 0,
    note      TEXT DEFAULT '',
    source    TEXT DEFAULT '',        -- '' = movimento reale | opening = saldo iniziale | adjust = rettifica (calcolati)
    ext_id    TEXT DEFAULT ''         -- chiave dell'ordine importato, evita i doppioni
);
CREATE TABLE IF NOT EXISTS statements (  -- posizioni lette dall'estratto del broker: da qui si ricava il saldo iniziale
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    date     TEXT NOT NULL,
    qty      REAL NOT NULL,
    cost     REAL NOT NULL,           -- valore di carico in EUR
    price    REAL,
    PRIMARY KEY (asset_id, date)
);
CREATE TABLE IF NOT EXISTS compositions (  -- composizione caricata a mano dal file dell'emittente
    asset_id INTEGER PRIMARY KEY REFERENCES assets(id) ON DELETE CASCADE,
    date     TEXT NOT NULL,
    source   TEXT,
    data     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS manual_prices (
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    date     TEXT NOT NULL,
    price    REAL NOT NULL,
    PRIMARY KEY (asset_id, date)
);
CREATE TABLE IF NOT EXISTS snapshots (
    date  TEXT PRIMARY KEY,
    value REAL,
    cost  REAL
);
"""

CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS price_cache (
    symbol   TEXT NOT NULL,
    date     TEXT NOT NULL,
    close    REAL,
    adjclose REAL,
    PRIMARY KEY (symbol, date)
);
CREATE TABLE IF NOT EXISTS cache_meta (
    symbol     TEXT PRIMARY KEY,
    fetched_at REAL,
    req_start  TEXT,
    last_date  TEXT,
    currency   TEXT
);
CREATE TABLE IF NOT EXISTS compositions (
    isin       TEXT PRIMARY KEY,
    date       TEXT,
    fetched_at REAL,
    data       TEXT
);
"""

# tables of the user's portfolio, parents first
TABLES = ("assets", "transactions", "manual_prices", "statements", "compositions", "settings", "snapshots")


class Session:
    def __init__(self, c, guest=False):
        self.conn = c
        self.guest = guest
        self.discard = False  # True: throw the changes away at the end (preview)


_session = contextvars.ContextVar("db_session", default=None)


def _open(path):
    # FastAPI may use the connection from different worker threads, never at the same time
    c = sqlite3.connect(path, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def open_local():
    return _open(DB_PATH)


def open_memory():
    c = _open(":memory:")
    c.execute("PRAGMA temp_store = MEMORY")  # large sorts would use a temporary file
    c.executescript(SCHEMA)
    return c


@contextlib.contextmanager
def session(c, guest=False):
    """Bind connection `c` to the current request. Commits on success, rolls back on error or preview."""
    s = Session(c, guest)
    token = _session.set(s)
    try:
        yield s
        c.rollback() if s.discard else c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        _session.reset(token)


def guest():
    """Is this the request of a guest? False outside a request."""
    s = _session.get()
    return s is not None and s.guest


def current():
    s = _session.get()
    if s is None:
        raise RuntimeError("nessuna sessione aperta")
    return s


@contextlib.contextmanager
def cache():
    c = _open(CACHE_PATH)
    try:
        yield c
        c.commit()
    finally:
        c.close()


def backup(keep=10):
    """One copy a day of the portfolio in data/backup, made at start-up; the oldest copies beyond `keep` are removed."""
    if not os.path.exists(DB_PATH):
        return
    folder = os.path.join(os.path.dirname(DB_PATH), "backup")
    path = os.path.join(folder, f"portfolio-{dt.date.today().isoformat()}.db")
    if os.path.exists(path):
        return
    os.makedirs(folder, exist_ok=True)
    with contextlib.closing(open_local()) as src, contextlib.closing(sqlite3.connect(path + ".tmp")) as dst:
        if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":  # a damaged file must not push out the good copies
            raise sqlite3.DatabaseError("database danneggiato")
        src.backup(dst)
    os.replace(path + ".tmp", path)
    for old in sorted(glob.glob(os.path.join(glob.escape(folder), "portfolio-????-??-??.db")))[:-keep]:
        os.remove(old)


def init(local=True):
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with cache() as c:
        c.executescript(CACHE_SCHEMA)
    if not local:
        return
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    try:
        backup()
    except (OSError, sqlite3.Error) as e:  # e.g. disk full: the app still starts
        logging.getLogger("uvicorn.error").error("Copia del database NON riuscita: %s", e)
    c = open_local()
    try:
        c.executescript(SCHEMA)
        text = "TEXT DEFAULT ''"
        for table, col, kind in (("transactions", "source", text), ("transactions", "ext_id", text),
                                 ("assets", "replication", text), ("assets", "ter", "REAL"), ("assets", "tax_rate", "REAL"),
                                 ("assets", "coupon", text), ("assets", "coupon_freq", "INTEGER DEFAULT 2")):
            if col not in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        c.commit()
    finally:
        c.close()


def rows(sql, args=()):
    return [dict(r) for r in current().conn.execute(sql, args).fetchall()]


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


def execute(sql, args=()):
    return current().conn.execute(sql, args).lastrowid


def cache_one(sql, args=()):
    with cache() as c:
        r = c.execute(sql, args).fetchone()
        return dict(r) if r else None


def dump(c):
    return {t: [dict(r) for r in c.execute(f"SELECT * FROM {t}")] for t in TABLES}


def load(c, data):
    """Replace the whole portfolio with `data` (as produced by dump). Only known columns are accepted."""
    for t in reversed(TABLES):
        c.execute(f"DELETE FROM {t}")
    for t in TABLES:
        cols = [r["name"] for r in c.execute(f"PRAGMA table_info({t})")]
        for row in data.get(t) or []:
            use = [k for k in cols if k in row]
            c.execute(f"INSERT INTO {t}({','.join(use)}) VALUES ({','.join('?' * len(use))})",
                      tuple(row[k] for k in use))
