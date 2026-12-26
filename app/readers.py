"""Read broker files (xls, xlsx, csv, pdf or pasted text) into order rows and portfolio positions."""
import csv
import datetime as dt
import io
import re
import unicodedata
import zipfile

from .lang import T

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
    if "," in s and s.rfind(".") > s.rfind(","):  # 1,234.56
        s = s.replace(",", "")
    elif "," in s:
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
    try:
        t = dt.datetime.fromisoformat(str(v).strip()).replace(tzinfo=None)
        return t.isoformat(timespec="seconds") if ":" in str(v) else t.date().isoformat()
    except ValueError:
        pass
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
MAX_CELLS, MAX_UNPACKED = 1_000_000, 60 * 1024 * 1024


def _xls(data):
    import xlrd
    wb = xlrd.open_workbook(file_contents=data)
    for sh in wb.sheets():
        for i in range(sh.nrows):
            yield [xlrd.xldate_as_datetime(c.value, wb.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value
                   for c in sh.row(i)]


def _xlsx(data, sheets=None):
    import openpyxl
    # a file of a few KB can declare billions of cells or unpack to gigabytes: stop before the memory ends
    if sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist()) > MAX_UNPACKED:
        raise ReadError(T("file troppo grande"))
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    cells = 0
    for sh in wb.worksheets[:sheets]:
        for r in sh.iter_rows(values_only=True):
            cells += len(r) or 1
            if cells > MAX_CELLS:
                raise ReadError(T("file troppo grande: togli le righe e le colonne vuote"))
            yield ["" if c is None else c for c in r]


def decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _text(data):
    return text_rows(decode(data))


def text_rows(text):
    lines = [x for x in text.splitlines() if x.strip()]
    for sep in ("\t", ";"):
        if sum(sep in x for x in lines) > len(lines) / 2:
            return list(csv.reader(lines, delimiter=sep))
    rows, commas = [re.split(r"\s{2,}", x.strip()) for x in lines], list(csv.reader(lines))
    return rows if any(len(r) > 1 for r in rows) and not _header(commas[0]) else commas  # two spaces may be inside a name


NUM = r"[+-]?[\d.,]+"
ORDER_LINE = re.compile(rf"^(?P<n>.+?)\s+(?P<st>(?:Parzialmente\s+)?Eseguit[oa])\s+(?P<k>Acquisto|Vendita)\s+{NUM}\s+(?P<q>{NUM})\s+"
                        rf"\S+\s+(?P<p>{NUM})\s+(?P<m>\S+)\s+(?P<d>\d\d/\d\d/\d{{4}}(?:\s+\d\d:\d\d(?::\d\d)?)?)", re.I)
ORDER_HEAD = ["Titolo", "Stato", "Segno", "Q.tà eseguita", "P.zo medio", "Mercato", "Data e ora"]


def _pdf(data):
    import pdfplumber
    rows, lines, loose = [], [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages[:60]:
            for t in page.extract_tables():
                rows += [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t]
            lines += (page.extract_text() or "").splitlines()
            page.close()  # frees what was read of the page
        if max(map(len, rows), default=0) < 3:  # no ruling lines: columns split where the text has wide gaps
            # shortcut: an empty cell shifts the rest of its row, align the cells to the header if such files turn up
            for page in pdf.pages[:60]:
                words = page.extract_words(keep_blank_chars=True, x_tolerance_ratio=.5)
                loose += [[w["text"].strip() for w in sorted(line, key=lambda w: w["x0"])]
                          for line in pdfplumber.utils.cluster_objects(words, "top", 3)]
    if not lines and not rows:
        raise ReadError(T("il PDF non contiene testo (è una scansione?): usa l'Excel"))
    if any(_header(r) for r in rows):
        return rows
    # tables without ruling lines: recognise the rows from the text
    found = [[m["n"], m["st"], m["k"], m["q"], m["p"], m["m"], m["d"]] for m in map(ORDER_LINE.match, lines) if m]
    if found:
        return [ORDER_HEAD] + found
    return [r for r in (_position_line(x) for x in lines) if r] or loose or rows


def _position_line(line):
    m = re.match(r"^(.+?)\s+([A-Z]{2}[A-Z0-9]{9}\d)\s+(\S+)\s+(\S+)\s+(.+?)\s+([A-Z]{3})\s+(.+)$", line)
    if not m:
        return None
    nums = m[7].split()
    return list(m.groups()[:6]) + nums if len(nums) >= 7 and all(num(x) is not None for x in nums) else None


# ------------------------------------------------------------------ rows -> orders / positions
COLS = {  # field: accepted headers, best first
    # the last ones in some rows are the headers of transactions.csv in the other languages
    "name": ["titolo", "descrizione", "strumentofinanziario", "nome", "security", "wertpapier", "titulo"],
    "isin": ["isin", "codiceisin"],
    "status": ["stato"],
    "side": ["segno", "operazione", "tipooperazione", "tipo", "type", "typ"],
    "qty": ["qtaeseguita", "quantitaeseguita", "quantita", "qta", "quantity", "menge", "cantidad"],
    "price": ["pzomedio", "prezzomedio", "prezzodieseguito", "prezzo", "pzo", "price", "kurs", "precio"],
    "when": ["dataeora", "dataoperazione", "dataesecuzione", "data", "date", "datum", "fecha"],
    "fees": ["commissioni", "commissione", "fees", "gebuhren", "comisiones"],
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


# what the user can assign to a column, by kind of file
def fields(kind):
    if kind == "orders":
        return {"name": T("Titolo"), "isin": "ISIN", "side": T("Segno (acquisto/vendita)"), "qty": T("Quantità"), "price": T("Prezzo"),
                "when": T("Data"), "fees": T("Commissioni"), "status": T("Stato")}
    return {"name": T("Titolo"), "isin": "ISIN", "qty": T("Quantità"), "avg_price": T("Prezzo medio di carico"),
            "cost": T("Valore di carico"), "last": T("Prezzo di mercato"), "accrued": T("Rateo"), "instrument": T("Strumento"),
            "currency": T("Valuta"), "market": T("Mercato"), "broker_symbol": T("Simbolo")}


REQUIRED = {"orders": ("qty", "price", "when"), "positions": ("isin", "qty", "avg_price")}


def _columns(row):
    """Map fields to column numbers."""
    names = [norm(c) for c in row]
    col = {}
    for f, opts in COLS.items():
        for o in opts:
            if o in names:
                col[f] = names.index(o)
                break
    return col


def _header(row):
    """Returns (kind, columns) or None."""
    col = _columns(row)
    if {"name", "side", "qty", "price", "when"} <= col.keys():
        return "orders", col
    if {"name", "isin", "qty", "avg_price"} <= col.keys():
        return "positions", col
    return None


def _order(get, signed=False):
    """signed: there is no buy/sell column, a negative quantity is a sale."""
    raw = {"name": str(get("name") or get("isin") or "").strip(), "isin": str(get("isin") or "").strip().upper(),
           "status": str(get("status") or "").strip()}
    side = norm(get("side"))
    kind = "BUY" if side[:3] in ("acq", "buy", "kau") or side in ("a", "compra") else "SELL" if side[:3] in ("ven", "sel", "ver") or side == "v" else None
    d, qty, price = when(get("when")), num(get("qty")), num(get("price"))
    if signed and qty:
        kind = "BUY" if qty > 0 else "SELL"
    if not raw["name"] or (d is None and kind is None):
        return None
    out = {**raw, "kind": kind, "when": d, "qty": abs(qty or 0), "price": price, "fees": abs(num(get("fees")) or 0)}
    if not out["qty"] and d and kind:
        out["skip"] = T("non eseguito ({0})", raw["status"] or T("quantità zero"))
    elif not (kind and d and price and price > 0):
        out["skip"] = T("riga non leggibile")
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


def extract(rows, manual=None):
    """manual: (kind, header row or -1, columns) chosen by the user."""
    orders, positions, head = [], [], manual and (manual[0], manual[2])
    at = manual[1] if manual else -1
    for r in rows[at + 1:]:
        r = list(r)
        h = _header(r)
        if h and manual and (at < 0 or r == list(rows[at])):
            continue  # the same header again, e.g. on the next page
        if h:
            head = h
            continue
        kind, col = head or ("positions", POS_FIXED)

        def get(f):
            i = col.get(f)
            return r[i] if i is not None and i < len(r) else None
        x = _order(get, "side" not in col) if kind == "orders" else _position(get)
        if x:
            (orders if kind == "orders" else positions).append(x)
    return orders, positions


def _cell(v):
    return (when(v) if isinstance(v, dt.date) else str(v if v is not None else "").strip())[:60]


def _table(rows, kind, at, col):
    """What the user sees to check or change the columns."""
    body = [[_cell(c) for c in r] for r in rows[at + 1:at + 40]]
    head = [_cell(c) for c in rows[at]] if 0 <= at < len(rows) else []
    width = max((i + 1 for r in [head, *body] for i, c in enumerate(r) if c), default=0)
    pad = [r[:width] + [""] * (width - len(r)) for r in [head] + [r for r in body if any(r)][:4]]
    names = fields(kind)
    return {"kind": kind, "head": at, "cols": {f: i for f, i in col.items() if f in names and i < width},
            "fields": names, "names": pad[0], "sample": pad[1:]}


def _guess(rows):
    """Unknown headers: the first row about as full as the fullest one, with the names that are known."""
    full = [sum(_cell(c) != "" for c in r) for r in rows]
    at = next((i for i, n in enumerate(full) if n >= max(full) * .6), -1)
    col = _columns(rows[at]) if rows else {}
    return "positions" if "avg_price" in col else "orders", at, col


def read_file(name, data, manual=None):
    """Returns orders, positions and the table with its columns. A readable table that is not understood
    comes back with an "error", so the user can assign the columns: manual = {kind, head, cols or None}."""
    error = None
    try:
        if data[:4] == b"%PDF":
            rows = _pdf(data)
        elif data[:4] == b"\xd0\xcf\x11\xe0":
            rows = list(_xls(data))
        elif data[:2] == b"PK":
            rows = list(_xlsx(data))
        elif b"\0" in data[:2000]:
            raise ReadError(T("formato non riconosciuto"))
        else:
            rows = _text(data)
        if manual:
            kind, at, col = manual["kind"], manual["head"], manual["cols"]
            if col is None:
                col = _columns(rows[at]) if 0 <= at < len(rows) else {}
            miss = [fields(kind)[f] for f in REQUIRED[kind] if f not in col]
            if kind == "orders" and not {"name", "isin"} & col.keys():
                miss.insert(0, T("Titolo o ISIN"))
            orders, positions = ([], []) if miss else extract(rows, (kind, at, col))
            error = T("colonne da indicare: {0}", ", ".join(miss)) if miss else None
            if not miss and not positions and all(o.get("skip") for o in orders):
                error = T("nessuna riga leggibile con queste colonne")
        else:
            orders, positions = extract(rows)
            at = next((i for i, r in enumerate(rows) if _header(r)), -1)
            if at >= 0:
                kind, col = _header(rows[at])
            elif positions:
                kind, col = "positions", POS_FIXED
            else:
                kind, at, col = _guess(rows)
        table = {"name": name, **_table(rows, kind, at, col)}
    except ReadError as e:
        raise ReadError(f"{name}: {e}")
    except Exception as e:
        raise ReadError(T("{0}: file non leggibile ({1})", name, type(e).__name__))
    if not manual and not orders and not positions:
        if len(table["names"]) > 1:
            error = T("colonne non riconosciute: indica tu cosa contengono")
        else:
            raise ReadError(T("{0}: non trovo né ordini né posizioni. Servono le colonne Titolo, Segno, Quantità, Prezzo e Data (ordini) "
                              "oppure Titolo, ISIN, Quantità e Prezzo medio di carico (portafoglio)", name))
    return orders, positions, {**table, "error": error}
