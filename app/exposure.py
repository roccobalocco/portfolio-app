"""Look-through: what the portfolio really holds, by country, region, sector and company.

Where the composition of each fund comes from, best first:
1. upload    the issuer's holdings file loaded by the user
2. real      the full daily holdings published by the issuer (Xtrackers / DWS)
3. index     synthetic funds: the index they pay, not the collateral they hold
   none      commodities, crypto and cash: nothing to look into, and no country
4. estimate  physical funds without their own file: the composition of their index
Index compositions come from physical ETFs on MSCI World and MSCI Emerging Markets. The regional emerging
indices are subsets of the latter with the same free-float weights, so they are cut out of it."""
import io
import json
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import httpx
import openpyxl

from . import analytics, countries, db, prices, readers
from .countries import NOWHERE, UNKNOWN
from .lang import T
from .readers import norm

DWS_URL = "https://etf.dws.com/etfdata/export/GBR/ENG/excel/product/constituent/{}/"
TTL = 12 * 3600      # issuers publish once a day
RETRY = 15 * 60      # after a failed download
WORLD, EMERGING = "IE00BJ0KDQ92", "IE00BTJRMP35"   # Xtrackers MSCI World / MSCI Emerging Markets
_failed = {}

SECTORS = {
    "Tecnologia": "Information Technology/Technology/Informatica/IT/Tecnologia",
    "Finanza": "Financials/Finanza/Finanziari/Finanziario/Servizi finanziari",
    "Industria": "Industrials/Industria/Industriali/Prodotti industriali",
    "Salute": "Health Care/Healthcare/Salute/Sanità/Assistenza sanitaria/Settore sanitario",
    "Consumi ciclici": "Consumer Discretionary/Consumi ciclici/Consumi discrezionali/Beni voluttuari",
    "Consumi difensivi": "Consumer Staples/Consumi difensivi/Generi di largo consumo/Beni di prima necessità/Beni di consumo primari",
    "Comunicazioni": "Communication Services/Communication/Comunicazione/Servizi di comunicazione/Comunicazioni",
    "Materiali": "Materials/Materiali/Materie prime",
    "Energia": "Energy/Energia/Energetici",
    "Servizi pubblici": "Utilities/Servizi pubblici/Servizi di pubblica utilità/Imprese di servizi di pubblica utilità",
    "Immobiliare": "Real Estate/Immobiliare/Immobili/Beni immobili",
}
_SECTOR = {norm(n): k for k, names in SECTORS.items() for n in names.split("/")}
NO_SECTOR = "Non classificato"
NO_COMPANY = {"materie": "Materie prime", "cripto": "Criptovalute", "liquidita": "Liquidità e monetario"}  # in place of the sector
SKIP = re.compile(r"cash|future|forward|money market|derivat|fx|currency|liquid|contant|valut|swap|collateral", re.I)


# ------------------------------------------------------------------ holdings files
HEAD = {
    "name": ["name", "nome", "issuername", "nomedellemittente", "descrizione", "denominazione"],
    "isin": ["isin"],
    "country": ["country", "location", "paese", "areageografica", "localita", "localizzazione", "posizione", "sede", "ubicazione", "countryofrisk"],
    "currency": ["currency", "marketcurrency", "valuta", "valutadimercato"],
    "type": ["typeofsecurity", "assetclass", "tipo", "classediattivita", "classediattivo", "assetclassi"],
    "sector": ["industryclassification", "sector", "settore", "gicssector"],
    "weight": ["weighting", "weight", "ponderazione", "peso", "pesopercentuale"],
}


def _rows(data):
    if data[:2] == b"PK":
        return list(readers._xlsx(data, sheets=1))
    if data[:4] == b"\xd0\xcf\x11\xe0":
        return list(readers._xls(data))
    import csv
    text, best = readers.decode(data), []
    for sep in ",;\t":
        rows = list(csv.reader(text.splitlines(), delimiter=sep))
        if any(_columns(r) for r in rows[:40]):
            best = rows
            break
    return best


def _columns(row):
    names = [norm(c) for c in row]
    col = {f: names.index(o) for f, opts in HEAD.items() for o in reversed(opts) if o in names}
    return col if {"name", "country", "weight"} <= col.keys() else None


def parse(data, file=""):
    """-> [[name, isin, country, sector, weight, currency]] normalised to 1, cash and derivatives left out."""
    rows, col, out = _rows(data), None, []
    for i, r in enumerate(rows, 1):
        if col is None:
            col, head = _columns(r), r
            continue

        def get(f):
            return r[col[f]] if f in col and col[f] < len(r) else ""
        w, name, kind = get("weight"), str(get("name")).strip(), str(get("type"))
        if not name or readers.blank(w) or SKIP.search(kind) or str(get("isin")).startswith("_") or _columns(r):
            continue
        ways = readers.readings(w)
        if not ways and (not file or norm(w) in ("na", "nd", "nan")):  # the issuer has no weight for it; one odd cell of a download must not lose the whole fund
            continue
        if not ways:
            raise readers.ReadError(readers.not_a_number(file, i, head[col["weight"]], w))
        w = min(ways.values(), key=abs)  # "5,123" is not 5123%
        if not w:
            continue
        c = countries.code(get("country"))
        if c == UNKNOWN and norm(kind) in ("shareclass", "fund", "etf", "funds"):
            c = countries.code_in_text(name)
        out.append([name, str(get("isin")).strip(), c, _SECTOR.get(norm(get("sector")), NO_SECTOR), w,
                    str(get("currency")).strip().upper()])
    tot = sum(x[4] for x in out)
    if len(out) < 5 or tot <= 0:
        raise readers.ReadError(T("non è un file di composizione: servono le colonne nome, paese e peso di tutti i titoli"))
    for x in out:
        x[4] /= tot
    return out


def _download(isin):
    r = prices.http().get(DWS_URL.format(isin), timeout=25, follow_redirects=True)
    r.raise_for_status()
    rows = parse(r.content)
    title = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True).worksheets[0].title
    return rows, title if re.fullmatch(r"\d{4}-\d\d-\d\d", title) else analytics.today()


def _stale(isin, c, now):
    return (c is None or now - c["fetched_at"] > TTL) and now - _failed.get(isin, 0) > RETRY


def published(isin):
    """Issuer composition from the cache, refreshed when old. An old copy is better than none."""
    c = db.cache_one("SELECT * FROM compositions WHERE isin=?", (isin,))
    now = time.time()
    if _stale(isin, c, now):
        try:
            rows, day = _download(isin)
            with db.cache() as k:
                k.execute("INSERT OR REPLACE INTO compositions VALUES (?,?,?,?)", (isin, day, now, json.dumps(rows)))
            return {"rows": rows, "date": day}
        except (httpx.HTTPError, readers.ReadError, ValueError, KeyError, OSError):
            _failed[isin] = now
    return {"rows": json.loads(c["data"]), "date": c["date"]} if c else None


# ------------------------------------------------------------------ which composition for which asset
VARIANT = re.compile(r"\b(small|esg|sri|screened|value|momentum|quality|select|climate|paris|equal|leader|dividend|minimum|volatility|islamic|sector|leveraged|short|it|tech\w*|health\w*|financial\w*|energy)\b")


def index_of(name):
    """(source ISIN, countries to keep or None, label) of the index named in a fund's name."""
    n = " " + re.sub(r"[^a-z0-9]+", " ", name.lower()) + " "
    if VARIANT.search(n) or "msci" not in n:
        return None
    em = " em " in n or " emerging " in n
    if em and " ex china " in n:
        return EMERGING, countries.EM - {"CHN"}, "MSCI Emerging Markets ex China"
    if " ex " in n:
        return None
    if em and (" latin america " in n or " lat america " in n):
        return EMERGING, countries.EM_LATAM, "MSCI EM Latin America"
    if em and " asia " in n:
        return EMERGING, countries.EM_ASIA, "MSCI EM Asia"
    if em and not re.search(r" (europe|eastern|middle|africa|emea) ", n):
        return EMERGING, None, "MSCI Emerging Markets"
    if " world " in n:
        return WORLD, None, "MSCI World"
    return None


def _subset(rows, keep):
    """Cut a regional index out of MSCI Emerging Markets. A stock whose legal seat is elsewhere
    (e.g. a Swiss company listed in Hong Kong) follows its trading currency, as MSCI does in most cases."""
    out = []
    for name, isin, c, sector, w, cur in rows:
        c = c if c in countries.EM else countries.CURRENCY.get(cur, UNKNOWN)
        if c in keep:
            out.append([name, isin, c, sector, w, cur])
    tot = sum(x[4] for x in out)
    return [[*x[:4], x[4] / tot, x[5]] for x in out]


def is_synthetic(a):
    return a["replication"] == "synthetic" or (not a["replication"] and "swap" in a["name"].lower())


def is_bond(a):
    return a["asset_class"] == "Obbligazionario"


def _needs(a):
    """Published compositions this asset may use."""
    idx = index_of(a["name"])
    own = [a["isin"]] if a["name"].lower().startswith("xtrackers") and a["isin"] and not is_synthetic(a) else []
    return own or ([idx[0]] if idx else [])


def composition(a, get, uploads):
    if a["id"] in uploads:
        u = uploads[a["id"]]
        file = re.fullmatch(r"file caricato \((.*)\)", u["source"] or "", re.S)  # stored in Italian
        return {"method": "upload", "source": T("file caricato ({0})", file[1]) if file else u["source"], "date": u["date"], "rows": json.loads(u["data"])}
    if what := analytics.nature(a):
        return {"method": "none", "source": T("non contiene società"), "date": None,
                "rows": [[a["name"], a["isin"] or "", NOWHERE, NO_COMPANY[what], 1.0, a["currency"]]]}
    # the ISIN of a fund says where it was set up, not where it invests
    fund = re.search(r"et[fcpn]|fond|fund|sicav", (a["instrument"] or "").lower()) or "etf" in a["name"].lower()
    if not fund:
        c = countries.ISO2.get((a["isin"] or "")[:2], UNKNOWN)
        return {"method": "direct", "source": T("titolo singolo"), "date": None,
                "rows": [[a["name"], a["isin"] or "", c, NO_SECTOR, 1.0, a["currency"]]]}
    synthetic = is_synthetic(a)
    need = _needs(a)
    if need and need[0] == a["isin"]:
        p = get(a["isin"])
        if p:
            return {"method": "real", "source": T("file dell'emittente (Xtrackers)"), "date": p["date"], "rows": p["rows"]}
    idx = index_of(a["name"])
    p = get(idx[0]) if idx else None
    if p:
        return {"method": "index" if synthetic else "estimate", "source": T("indice {0}", idx[2]), "date": p["date"],
                "rows": _subset(p["rows"], idx[1]) if idx[1] else p["rows"]}
    return {"method": "missing", "source": T("composizione non disponibile"), "date": None,
            "rows": [[a["name"], a["isin"] or "", UNKNOWN, NO_SECTOR, 1.0, a["currency"]]]}


def _load():
    pos = [p for p in analytics.portfolio()["positions"] if p["qty"] > 0 and p["value"] > 0]
    uploads = {u["asset_id"]: u for u in db.rows("SELECT * FROM compositions")}
    want = sorted({i for p in pos if p["id"] not in uploads for i in _needs(p)} | ({WORLD} if pos else set()))
    if db.guest():
        prices.spend([i for i in want if _stale(i, db.cache_one("SELECT fetched_at FROM compositions WHERE isin=?", (i,)), time.time())])
    with ThreadPoolExecutor(max_workers=3) as ex:
        pub = dict(zip(want, ex.map(published, want)))
    # some issuer files omit the sector: take it from the others, by ISIN
    sector = {r[1]: r[3] for p in pub.values() if p for r in p["rows"] if r[1] and r[3] != NO_SECTOR}
    out = []
    for p in pos:
        c = composition(p, lambda i: pub.get(i) or published(i), uploads)
        c["rows"] = [[*r[:3], sector.get(r[1], r[3]) if r[3] == NO_SECTOR else r[3], *r[4:]] for r in c["rows"]]
        out.append((p, c))
    return out


# ------------------------------------------------------------------ where the companies sell (experimental)
# My assumptions: share of sales made at home by a developed-market company, by sector. For the USA the medians in revenue.json win.
HOME = {"Finanza": .75, "Servizi pubblici": .8, "Immobiliare": .85, "Comunicazioni": .7, "Consumi difensivi": .5, "Consumi ciclici": .45,
        "Energia": .55, "Industria": .45, "Salute": .35, "Materiali": .4, "Tecnologia": .3, NO_SECTOR: .5}


@lru_cache(maxsize=1)
def _revenue():
    """(GDP shares, USA home share by sector, {isin: {country: share of sales}}), built by scripts/revenue.py."""
    d = json.loads((Path(__file__).parent / "revenue.json").read_text(encoding="utf-8"))
    table = {}
    for c in d["companies"]:
        tot = sum(c["shares"].values())  # the file is rounded
        table |= dict.fromkeys(c["isin"], {k: v / tot for k, v in c["shares"].items()})
    return d["gdp"], d["us_home"], table


@lru_cache(maxsize=None)
def _estimate(country, sector):
    # shortcut: sales abroad follow GDP, not trade links; replace with real data by adding companies to revenue.json
    if country in (UNKNOWN, NOWHERE):
        return {country: 1.0}
    gdp, us_home, _ = _revenue()
    home = HOME.get(sector, HOME[NO_SECTOR])
    if country == "USA":
        home = us_home.get(sector, home)
    elif countries.COUNTRIES[country]["area"] == "Emergenti":
        home = min(home + .15, .9)
    abroad = sum(v for c, v in gdp.items() if c != country)
    return {c: (1 - home) * v / abroad for c, v in gdp.items() if c != country} | {country: home}


def operations(row, bond=False):
    """{country: share of sales} of one holding. The result is shared: do not change it."""
    if bond:
        return {row[2]: 1.0}
    return _revenue()[2].get(row[1]) or _estimate(row[2], row[3])


def _operations(rows, bond):
    """({country: weight}, weight held in companies with reported sales)"""
    table, out, same, reported = _revenue()[2], defaultdict(float), {}, 0.0
    for r in rows:  # rows with the same split are added up first: a fund has over 1,000 rows and few distinct splits
        k = r[1] if not bond and r[1] in table else (r[2], r[3])
        reported += r[4] if k == r[1] else 0
        same.setdefault(k, [r, 0.0])[1] += r[4]
    for r, w in same.values():
        for c, x in operations(r, bond).items():
            out[c] += w * x
    return out, reported


def summary():
    out = []
    for p, c in _load():
        sales, reported = _operations(c["rows"], is_bond(p))
        by = {"countries": defaultdict(float), "sectors": defaultdict(float)}
        for r in c["rows"]:
            by["countries"][r[2]] += r[4]
            by["sectors"][r[3]] += r[4]
        out.append({"id": p["id"], "name": p["name"], "symbol": p["symbol"], "value": p["value"], "bond": is_bond(p),
                    "replication": p["replication"], "method": c["method"], "source": c["source"], "date": c["date"],
                    "count": len(c["rows"]), "operations": sales, "reported": reported, **by})
    return {"assets": out, "countries": countries.COUNTRIES, "updated": analytics.today()}


_LEGAL = re.compile(r"\b(inc|corp|corporation|plc|ltd|limited|co|company|ag|sa|se|nv|spa|holding|holdings|group|the|com)\b")


def _key(name):
    return norm(_LEGAL.sub(" ", re.sub(r"[^a-z0-9 ]", " ", name.lower())))


def _company(isin, name, by_name):
    """Same company in different files: by ISIN, or by name when a file has none."""
    k = isin or by_name.get(_key(name)) or "n:" + _key(name)
    by_name.setdefault(_key(name), k)
    return k


def holdings(asset_id=None, bonds=True):
    """All the companies held, across funds or inside one: [name, isin, country, sector, value, funds]."""
    tot, by_name = {}, {}
    for p, c in sorted(_load(), key=lambda x: x[1]["method"] == "upload"):  # rows with an ISIN first
        if (asset_id is not None and p["id"] != asset_id) or (not bonds and is_bond(p)):
            continue
        for name, isin, country, sector, w, _ in c["rows"]:
            k = _company(isin, name, by_name)
            t = tot.setdefault(k, [name, isin, country, sector, 0.0, []])
            t[4] += w * p["value"]
            tag = p["symbol"] or p["name"]
            if tag not in t[5]:
                t[5].append(tag)
    return sorted(tot.values(), key=lambda t: -t[4])


SAME = .95


def overlap():
    """Share of two funds invested in the same companies: sum of the smaller weight of each one."""
    by_name, label, funds = {}, {}, []
    for p, c in sorted(_load(), key=lambda x: x[1]["method"] == "upload"):  # rows with an ISIN first
        if is_bond(p) or c["method"] in ("direct", "missing", "none"):
            continue
        w = defaultdict(float)
        for name, isin, _, _, x, _ in c["rows"]:
            k = _company(isin, name, by_name)
            label.setdefault(k, name)
            w[k] += x
        funds.append((p["value"], p["symbol"] or p["name"], p["name"], w))
    funds.sort(key=lambda f: -f[0])
    common = lambda a, b: {k: min(x, b[3][k]) for k, x in a[3].items() if k in b[3]}
    matrix = [[sum(common(a, b).values()) for b in funds] for a in funds]
    # two funds on the same index are one choice bought twice: listed apart, and once in the other pairs (the larger one)
    pairs, same, twin = [], [], set()
    for i, a in enumerate(funds):
        group = [j for j in range(i + 1, len(funds)) if j not in twin and matrix[i][j] >= SAME] if i not in twin else []
        twin.update(group)
        if group:
            same.append([i, *group])
    for i, a in enumerate(funds):
        for j in range(i + 1, len(funds)):
            if matrix[i][j] >= .05 and not {i, j} & twin:
                both = common(a, funds[j])
                pairs.append({"a": i, "b": j, "share": matrix[i][j], "top": [label[k] for k in sorted(both, key=both.get, reverse=True)[:3]]})
    return {"labels": [f[1] for f in funds], "names": [f[2] for f in funds], "matrix": matrix, "pairs": sorted(pairs, key=lambda p: -p["share"]), "same": same}


def upload(asset_id, name, data):
    rows = parse(data, name)
    db.execute("INSERT OR REPLACE INTO compositions(asset_id,date,source,data) VALUES (?,?,?,?)",
               (asset_id, analytics.today(), f"file caricato ({name[:60]})", json.dumps(rows)))
    return {"count": len(rows)}
