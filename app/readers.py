"""Read broker files (xls, xlsx, csv, pdf or pasted text) into order rows and portfolio positions."""
import csv
import datetime as dt
import io
import re
import unicodedata

ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}\d$")


class ReadError(ValueError):
    pass


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def num(v):
    """Numbers from Excel cells or Italian text ('1.234,56'); a lone dot is thousands only in groups of 3."""
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[€%\s\u00a0]", "", str(v or ""))
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[+-]?[1-9]\d{0,2}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def when(v):
    """'15/12/2026 09:23:31' (or an Excel date) -> ISO text, with the time when present."""
    if isinstance(v, dt.datetime):
        return v.isoformat(timespec="seconds")
    if isinstance(v, dt.date):
        return v.isoformat()
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:\D+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", str(v or ""))
    if not m:
        return None
    d, mo, y, h, mi, s = m.groups()
    try:
        t = dt.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0))
    except ValueError:
        return None
    return t.isoformat() if h else t.date().isoformat()


# ------------------------------------------------------------------ files -> rows of cells
def _xls(data):
    import xlrd
    wb = xlrd.open_workbook(file_contents=data)
    for sh in wb.sheets():
        for i in range(sh.nrows):
            yield [xlrd.xldate_as_datetime(c.value, wb.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value
                   for c in sh.row(i)]


def _xlsx(data):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    for sh in wb.worksheets:
        for r in sh.iter_rows(values_only=True):
            yield ["" if c is None else c for c in r]


def _text(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    return text_rows(text)


def text_rows(text):
    lines = [x for x in text.splitlines() if x.strip()]
    for sep in ("\t", ";"):
        if sum(sep in x for x in lines) > len(lines) / 2:
            return list(csv.reader(lines, delimiter=sep))
    return [re.split(r"\s{2,}", x.strip()) for x in lines]


NUM = r"[+-]?[\d.,]+"
ORDER_LINE = re.compile(rf"^(?P<n>.+?)\s+(?P<st>(?:Parzialmente\s+)?Eseguit[oa])\s+(?P<k>Acquisto|Vendita)\s+{NUM}\s+(?P<q>{NUM})\s+"
                        rf"\S+\s+(?P<p>{NUM})\s+(?P<m>\S+)\s+(?P<d>\d\d/\d\d/\d{{4}}(?:\s+\d\d:\d\d(?::\d\d)?)?)", re.I)
ORDER_HEAD = ["Titolo", "Stato", "Segno", "Q.tà eseguita", "P.zo medio", "Mercato", "Data e ora"]


def _pdf(data):
    import pdfplumber
    rows, lines = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages[:60]:
            for t in page.extract_tables():
                rows += [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t]
            lines += (page.extract_text() or "").splitlines()
    if not lines and not rows:
        raise ReadError("il PDF non contiene testo (è una scansione?): usa l'Excel")
    if any(_header(r) for r in rows):
        return rows
    # tables without ruling lines: recognise the rows from the text
    found = [[m["n"], m["st"], m["k"], m["q"], m["p"], m["m"], m["d"]] for m in map(ORDER_LINE.match, lines) if m]
    if found:
        return [ORDER_HEAD] + found
    return [r for r in (_position_line(x) for x in lines) if r]


def _position_line(line):
    m = re.match(r"^(.+?)\s+([A-Z]{2}[A-Z0-9]{9}\d)\s+(\S+)\s+(\S+)\s+(.+?)\s+([A-Z]{3})\s+(.+)$", line)
    if not m:
        return None
    nums = m[7].split()
    return list(m.groups()[:6]) + nums if len(nums) >= 7 and all(num(x) is not None for x in nums) else None


# ------------------------------------------------------------------ rows -> orders / positions
COLS = {  # field: accepted headers, best first
    "name": ["titolo", "descrizione", "strumentofinanziario", "nome"],
    "isin": ["isin", "codiceisin"],
    "status": ["stato"],
    "side": ["segno", "operazione", "tipooperazione", "tipo"],
    "qty": ["qtaeseguita", "quantitaeseguita", "quantita", "qta"],
    "price": ["pzomedio", "prezzomedio", "prezzodieseguito", "prezzo", "pzo"],
    "when": ["dataeora", "dataoperazione", "dataesecuzione", "data"],
    "fees": ["commissioni", "commissione"],
    "market": ["mercato"],
    # positions
    "avg_price": ["pzomediodicarico", "prezzomediodicarico", "pzomedcarico"],
    "cost": ["valoredicarico"],
    "last": ["pzodimercato", "prezzodimercato"],
    "broker_symbol": ["simbolo"],
    "instrument": ["strumento"],
    "currency": ["valuta"],
    "accrued": ["rateo"],
}


def _header(row):
    """Map fields to column numbers; returns (kind, columns) or None."""
    names = [norm(c) for c in row]
    col = {}
    for f, opts in COLS.items():
        for o in opts:
            if o in names:
                col[f] = names.index(o)
                break
    if {"name", "side", "qty", "price", "when"} <= col.keys():
        return "orders", col
    if {"name", "isin", "qty", "avg_price"} <= col.keys():
        return "positions", col
    return None


def _order(get):
    raw = {"name": str(get("name") or "").strip(), "isin": str(get("isin") or "").strip().upper(),
           "status": str(get("status") or "").strip()}
    side = norm(get("side"))
    kind = "BUY" if side[:3] in ("acq", "buy") or side == "a" else "SELL" if side[:3] in ("ven", "sel") or side == "v" else None
    d, qty, price = when(get("when")), num(get("qty")), num(get("price"))
    if not raw["name"] or (d is None and kind is None):
        return None
    out = {**raw, "kind": kind, "when": d, "qty": abs(qty or 0), "price": price, "fees": abs(num(get("fees")) or 0)}
    if not out["qty"] and d and kind:
        out["skip"] = f"non eseguito ({raw['status'] or 'quantità zero'})"
    elif not (kind and d and price and price > 0):
        out["skip"] = "riga non leggibile"
    return out


def _position(get):
    isin = str(get("isin") or "").strip().upper()
    qty, avg = num(get("qty")), num(get("avg_price"))
    if not ISIN_RE.match(isin) or not qty or avg is None:
        return None
    return {"name": str(get("name") or "").strip(), "isin": isin, "broker_symbol": str(get("broker_symbol") or ""),
            "market": str(get("market") or ""), "instrument": str(get("instrument") or ""),
            "currency": str(get("currency") or "EUR"), "qty": qty, "avg_price": avg, "cost_value": num(get("cost")),
            "price": num(get("last")), "accrued": num(get("accrued")) or 0.0}


# column order of "Portafoglio di sintesi", for rows pasted without the header
POS_FIXED = {k: i for i, k in enumerate(["name", "isin", "broker_symbol", "market", "instrument", "currency", "qty",
                                         "avg_price", None, "cost", "last"]) if k} | {"accrued": 16}


def extract(rows):
    orders, positions, head = [], [], None
    for r in rows:
        r = list(r)
        h = _header(r)
        if h:
            head = h
            continue
        kind, col = head or ("positions", POS_FIXED)

        def get(f):
            i = col.get(f)
            return r[i] if i is not None and i < len(r) else None
        x = (_order if kind == "orders" else _position)(get)
        if x:
            (orders if kind == "orders" else positions).append(x)
    return orders, positions


def read_file(name, data):
    try:
        if data[:4] == b"%PDF":
            rows = _pdf(data)
        elif data[:4] == b"\xd0\xcf\x11\xe0":
            rows = list(_xls(data))
        elif data[:2] == b"PK":
            rows = list(_xlsx(data))
        elif b"\0" in data[:2000]:
            raise ReadError("formato non riconosciuto")
        else:
            rows = _text(data)
        orders, positions = extract(rows)
    except ReadError as e:
        raise ReadError(f"{name}: {e}")
    except Exception as e:
        raise ReadError(f"{name}: file non leggibile ({type(e).__name__})")
    if not orders and not positions:
        raise ReadError(f"{name}: non trovo né ordini né posizioni. Servono le colonne Titolo, Segno, Quantità, "
                        "Prezzo e Data (ordini) oppure Titolo, ISIN, Quantità e Prezzo medio di carico (portafoglio)")
    return orders, positions
