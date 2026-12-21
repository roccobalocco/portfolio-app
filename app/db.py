"""SQLite storage: assets, transactions, manual prices, price cache, daily snapshots."""
import contextlib
import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("PORTFOLIO_DB", os.path.join(BASE_DIR, "data", "portfolio.db"))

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
    price_source  TEXT DEFAULT 'yahoo',  -- yahoo | manual
    price_mult    REAL DEFAULT 1.0,      -- 0.01 per obbligazioni quotate a % del nominale
    manual_price  REAL,
    accrued       REAL DEFAULT 0,        -- rateo maturato totale (EUR)
    notes         TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS transactions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id  INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    date      TEXT NOT NULL,
    kind      TEXT NOT NULL,          -- BUY | SELL | DIV (dividendo/cedola, importo in 'price')
    quantity  REAL NOT NULL DEFAULT 0,
    price     REAL NOT NULL DEFAULT 0,
    fees      REAL NOT NULL DEFAULT 0,
    note      TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS manual_prices (
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    date     TEXT NOT NULL,
    price    REAL NOT NULL,
    PRIMARY KEY (asset_id, date)
);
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
CREATE TABLE IF NOT EXISTS snapshots (
    date  TEXT PRIMARY KEY,
    value REAL,
    cost  REAL
);
"""


@contextlib.contextmanager
def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with conn() as c:
        c.executescript(SCHEMA)


def rows(sql, args=()):
    with conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


def execute(sql, args=()):
    with conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid
