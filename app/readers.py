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


def readings(v):
    """The values that a cell can have, by decimal separator: "12,500" -> {",": 12.5, ".": 12500}. Empty: not a number.
    Thousands may be separated by the other sign, spaces or apostrophes, always in groups of 3."""
    if isinstance(v, (int, float)):
        return {",": float(v), ".": float(v)}
    s = re.sub(r"[€%]", "", str(v or "")).strip().replace("−", "-")
    out = {}
    for dec, other in (",.", ".,"):
        m = re.fullmatch(rf"([+-]?)\s*([0-9]+|[1-9][0-9]{{0,2}}([{other}\s'’])[0-9]{{3}}(?:\3[0-9]{{3}})*)?(?:[{dec}]([0-9]*))?(e[+-]?[0-9]+)?", s, re.I)
        if m and (m[2] or m[4]):
            out[dec] = float(f"{m[1]}{re.sub('[^0-9]', '', m[2] or '0')}.{m[4] or 0}{m[5] or ''}")
    return out


def num(v):
    """A number alone, None if it is not one. "12,500" and "1.234" are read as in Italy."""
    r = readings(v)
    return r.get(",", r.get("."))


def blank(v):
    return not str("" if v is None else v).strip(" -–—\u00a0\t")


def absent(v):
    """Empty, or the "not available" that brokers and issuers write in a cell."""
    return blank(v) or norm(v) in ("na", "nd", "nan")


def not_a_number(name, row, column, v, pdf=False):
    if pdf:
        return T('{0}, riga {1}, colonna "{2}": "{3}" non è un numero. Carica l\'Excel o il CSV al posto del PDF', name, row, column, _cell(v))
    return T('{0}, riga {1}, colonna "{2}": "{3}" non è un numero. Scrivi per esempio 1234,56 oppure 1234.56', name, row, column, _cell(v))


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


class Row(list):
    """The cells of a row of Excel. The numbers of the rows start again in each sheet."""

    def __init__(self, cells, at, sheet):
        super().__init__(cells)
        self.at, self.sheet = at, sheet


def _xls(data):
    import xlrd
    wb = xlrd.open_workbook(file_contents=data)
    sheets = wb.sheets()
    for sh in sheets:
        for i in range(sh.nrows):
            yield Row([xlrd.xldate_as_datetime(c.value, wb.datemode) if c.ctype == xlrd.XL_CELL_DATE
                        else xlrd.error_text_from_code.get(c.value, "#") if c.ctype == xlrd.XL_CELL_ERROR else c.value  # its value is a number
                        for c in sh.row(i)], i + 1, sh.name if len(sheets) > 1 else "")


def _xlsx(data, sheets=None):
    import openpyxl
    # a file of a few KB can declare billions of cells or unpack to gigabytes: stop before the memory ends
    if sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(data)).infolist()) > MAX_UNPACKED:
        raise ReadError(T("file troppo grande"))
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    cells = 0
    for sh in wb.worksheets[:sheets]:
        sh.reset_dimensions()  # some programs write a wrong size, and the rows after it would be lost
        for i, r in enumerate(sh.iter_rows(values_only=True), 1):
            cells += len(r) or 1
            if cells > MAX_CELLS:
                raise ReadError(T("file troppo grande: togli le righe e le colonne vuote"))
            yield Row(("" if c is None else c for c in r), i, sh.title if len(wb.worksheets) > 1 else "")


def decode(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _text(data):
    return text_rows(decode(data))


def text_rows(text):
    lines = [x if x.strip() else "" for x in text.splitlines()]  # the empty ones count in the number of a row
    for sep in ("\t", ";"):
        if sum(sep in x for x in lines) > sum(map(bool, lines)) / 2:
            return list(csv.reader(lines, delimiter=sep))
    rows, commas = [re.split(r"\s{2,}", x.strip()) for x in lines], list(csv.reader(lines))
    return rows if any(len(r) > 1 for r in rows) and not any(map(_header, commas[:40])) else commas  # two spaces may be inside a name


ORDER_LINE = re.compile(r"^(.+?)\s+((?:Parzialmente\s+)?Eseguit[oa])\s+(Acquisto|Vendita)\s+(.*\d.*)$", re.I)
# quantity entered, quantity executed, price entered or type of order, average price, market, date. The first may be missing when the third is a word
ORDER_REST = re.compile(r"(?:(?P<all>\S+)\s+(?P<q>\S+)\s+(?P<limit>\S+)|(?P<only>\S+)\s+[A-Z]+)\s+(?P<p>\S+)\s+(?P<m>\S+)\s+(?P<d>\d\d/\d\d/\d{4}(?:\s+\d\d:\d\d(?::\d\d)?)?)", re.I)
ORDER_HEAD = ["Titolo", "Stato", "Segno", "Q.tà eseguita", "P.zo medio", "Mercato", "Data e ora"]
POS_HEAD = ["Titolo", "ISIN", "Simbolo", "Mercato", "Strumento", "Valuta", "Quantità", "P.zo medio di carico", "Cambio di carico", "Valore di carico", "P.zo di mercato",
            *[""] * 5, "Rateo"]
POS_LINE = [re.compile(rf"^(.+?)\s+({isin})\s+(\S+)\s+(\S+)\s+(.+?)\s+([A-Z]{{3}})\s+(.+)$") for isin in (r"[A-Z]{2}[A-Z0-9]{9}\d", r"(?=\S*\d)[A-Z]{2}[A-Z0-9]{7,13}")]  # the second for a mistyped ISIN


def _pdf(data):
    import pdfplumber
    rows, lines, loose = [], [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        if len(pdf.pages) > 60:
            raise ReadError(T("il PDF ha più di 60 pagine: dividilo in più file, oppure usa l'Excel o il CSV"))
        for page in pdf.pages:
            for t in page.extract_tables():
                rows += [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t]
            lines += (page.extract_text() or "").splitlines()
            page.close()  # frees what was read of the page
        if max(map(len, rows), default=0) < 3:  # no ruling lines: columns split where the text has wide gaps
            # shortcut: an empty cell shifts the rest of its row, align the cells to the header if such files turn up
            for page in pdf.pages:
                words = page.extract_words(keep_blank_chars=True, x_tolerance_ratio=.5)
                loose += [[w["text"].strip() for w in sorted(line, key=lambda w: w["x0"])]
                          for line in pdfplumber.utils.cluster_objects(words, "top", 3)]
    if not lines and not rows:
        raise ReadError(T("il PDF non contiene testo (è una scansione?): usa l'Excel"))
    if any(_header(r) for r in rows):
        return rows
    # tables without ruling lines: recognise the rows from the text
    found = [r for r in map(_order_line, lines) if r]
    if found:
        return [ORDER_HEAD] + found
    found = [r for r in map(_position_line, lines) if r]
    whole = {r[1] for r in found if len(r) > 7}
    if found and (whole or max(map(len, loose or rows), default=0) < 3):  # else it is another layout: the user can say what its columns are
        return [POS_HEAD] + [r for r in found if len(r) > 7 or r[1] not in whole]  # a dividend of a security with its own row is not a position
    return loose or rows


def _order_line(line):
    """Cells of ORDER_HEAD. A space for the thousands looks like one more column: "1 500" could be 1 entered and 500 executed.
    When the numbers do not agree, the rest of the line goes in the quantity, that is then refused with its text."""
    m = ORDER_LINE.match(line)
    if not m:
        return None
    name, status, side, rest = m.groups()
    x = ORDER_REST.match(rest)
    if x and x["q"]:
        entered, done, limit, price = map(readings, x.group("all", "q", "limit", "p"))
        a, b, c, d = (max(w.values(), default=None) for w in (entered, done, limit, price))
        if a is not None and b is not None and not {*entered.values()} & {*done.values()} and not (status[0] in "Pp" and b < a):
            x = None
        elif c and d and d > 2 * c and re.fullmatch(r"\d{1,3}", x["limit"]) and re.match(r"\d{3}(\D|$)", x["p"]):
            x = None
    return [name, status, side, x["q"] or x["only"], x["p"], x["m"], x["d"]] if x else [name, status, side, rest, "", "", rest]


def _position_line(line):
    """Cells of POS_HEAD. With fewer values than the columns nobody knows which ones they are: they go together in the quantity, that is then refused."""
    m = POS_LINE[0].match(line) or POS_LINE[1].match(line)
    nums = m[7].split() if m else []
    if len(nums) >= 7 and sum(num(x) is not None or blank(x) for x in nums) > len(nums) / 2:
        return [*m.groups()[:6], *nums]
    m = m or re.match(r"^(.+?)\s+([A-Z]{2}[A-Z0-9]{9}\d)\s", line)
    if m and any(num(x) is not None for x in line[m.end(2):].split()):
        return [m[1], m[2], "", "", "", "", line[m.start(2):]]


# ------------------------------------------------------------------ rows -> orders / positions
COLS = {  # field: accepted headers, best first
    # the last ones in some rows are the headers of transactions.csv in the other languages
    "name": ["titolo", "descrizione", "strumentofinanziario", "nome", "security", "wertpapier", "titulo"],
    "isin": ["isin", "codiceisin"],
    "status": ["stato"],
    "side": ["segno", "operazione", "tipooperazione", "tipo", "side", "type", "typ"],
    "qty": ["qtaeseguita", "quantitaeseguita", "quantita", "qta", "quantity", "menge", "cantidad"],
    "price": ["pzomedio", "prezzomedio", "prezzodieseguito", "prezzo", "pzo", "price", "kurs", "precio"],
    "when": ["dataeora", "dataoperazione", "dataesecuzione", "data", "date", "datum", "fecha"],
    "fees": ["commissioni", "commissione", "commissionieur", "commissioneeur", "commissionieuro", "commissioniespese", "speseecommissioni", "totalecommissioni",
             "spese", "comm", "commission", "commissions", "fee", "fees", "gebuhren", "comisiones"],
    "market": ["mercato"],
    # positions
    "avg_price": ["pzomediodicarico", "prezzomediodicarico", "pzomedcarico", "averagepurchaseprice", "durchschnittlicherkaufkurs", "preciomediodecompra"],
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
                "when": T("Data"), "fees": T("Commissioni"), "status": T("Stato"), "currency": T("Valuta")}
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


NUMBERS = {"orders": ("qty", "price", "fees"), "positions": ("qty", "avg_price", "cost", "last", "accrued")}


TOTAL = re.compile(r"\W*((sub|grand)[\s-]*)?(tot(al|ale|ali|ales|als)?|gesamt|summe|suma|saldo|controvalore)\b|.*\btotal[ei]\b", re.I)


DONE = re.compile(r"(parz\w*?)?(eseguit|execut|filled|complet|conclus|ausgefuhrt|ejecutad)")


def _refused(why):
    return {"skip": why, "warn": why}


def _order(get, value, bad, missing, unclear, signed=False, executed=False):
    """signed: there is no buy/sell column, a negative quantity is a sale. bad: what `value` could not read.
    executed: the quantity is the executed one, so it says more than the status."""
    raw = {"name": str(get("name") or get("isin") or "").strip(), "isin": str(get("isin") or "").strip().upper(),
           "status": str(get("status") or "").strip(), "currency": str(get("currency") or "").strip()}
    side = norm(get("side"))
    kind = "BUY" if side[:3] in ("acq", "buy", "kau") or side in ("a", "compra") else "SELL" if side[:3] in ("ven", "sel", "ver") or side == "v" else None
    d, qty = when(get("when")), value("qty")
    unread = bool(bad)
    price, fees = value("price"), value("fees")
    if signed and qty:
        kind = "BUY" if qty > 0 else "SELL"
    if d is None and (kind is None or signed) and TOTAL.match(raw["name"]):
        return None
    if d is None and kind is None:  # a note or the end of a table, unless there are the numbers of an order
        if not raw["name"] or not (qty and price or bad and re.search(r"\d", f'{get("qty")}{get("price")}')):
            return None
    elif not raw["name"] and not (bad or kind and d and qty and price):
        return None
    out = {**raw, "kind": kind, "when": d, "qty": abs(qty or 0), "price": price, "fees": abs(fees or 0)}
    if qty is None and not unread and d and (kind or signed) and (not raw["status"] or re.match(r"(parz\w*)?eseguit", norm(raw["status"]))):
        out.update(_refused(missing("qty")))
    elif not qty and not unread and d and kind:
        out["skip"] = T("non eseguito ({0})", raw["status"] or T("quantità zero"))
    elif not executed and d and kind and not blank(raw["status"]) and not DONE.match(norm(raw["status"])):
        out["skip"] = T("non eseguito ({0})", raw["status"])
    elif bad:
        out.update(_refused(". ".join(bad)))
    elif not raw["name"]:
        out.update(_refused(missing("name")))
    elif not (kind and d and price and price > 0):
        out.update(_refused(unclear([f for f, ok in (("qty" if signed else "side", kind), ("when", d), ("price", price and price > 0)) if not ok])))
    return out


def _position(get, value, bad, missing, no_isin, sure):
    """sure: these are the columns of a statement, so a row that lacks something is a position to check and not another table."""
    isin, name = str(get("isin") or "").strip().upper(), str(get("name") or "").strip()
    out = {"name": name, "isin": isin}
    qty, avg, cost, last, accrued = map(value, NUMBERS["positions"])
    empty = [missing(f) for f in ("qty", "avg_price") if blank(get(f))]
    if not ISIN_RE.match(isin):
        like = re.match(r"[A-Z]{2}\w*\d", isin)  # next to a mistyped ISIN the name "Total Return" is not a total
        cells = [f for f in NUMBERS["positions"] if re.search(r"\d", str(get(f) or ""))]  # also the ones that cannot be read
        enough = like or {"qty", "avg_price"} & {*cells} and (not blank(isin) or name and len(cells) > 1)  # one number alone is a subtotal
        if not sure or not enough or not like and TOTAL.match(name or isin):
            return None
        return {**out, **_refused(". ".join([missing("isin") if blank(isin) else no_isin(isin), *bad, *empty]))}
    if bad:
        return {**out, **_refused(". ".join(bad))}
    if qty is None or qty and avg is None:
        return {**out, **_refused(". ".join(empty))} if sure else None
    if not qty:
        return None
    return {**out, "broker_symbol": str(get("broker_symbol") or ""),
            "market": str(get("market") or ""), "instrument": str(get("instrument") or ""),
            "currency": str(get("currency") or "EUR"), "qty": qty, "avg_price": avg, "cost_value": cost,
            "price": last, "accrued": accrued or 0.0}


# column order of "Portafoglio di sintesi", for rows pasted without the header
POS_FIXED = {k: i for i, k in enumerate(["name", "isin", "broker_symbol", "market", "instrument", "currency", "qty",
                                         "avg_price", None, "cost", "last"]) if k} | {"accrued": 16}


def _written(x, sign):
    """The number with `sign` for the decimals and in no other way: written in the file, it also explains the other numbers."""
    s = f"{x:.12g}"
    s += "" if "." in s else ".00"
    return (s + "0" if len(set(readings(s).values())) > 1 else s).replace(".", sign)


def extract(rows, manual=None, name="", pdf=False):
    """manual: (kind, header row or -1, columns) chosen by the user.
    A row that cannot be trusted has "skip" with the reason. "warn": what the user should check, also in a row that is used."""
    orders, positions, found, head = [], [], [], manual and (manual[0], manual[2])
    at = manual[1] if manual else -1
    titles = rows[at] if 0 <= at < len(rows) else []
    for i, r in enumerate(rows[at + 1:], at + 2):
        h = _header(r)
        if h and manual and (at < 0 or r == rows[at]):
            continue  # the same header again, e.g. on the next page
        if h:
            head, titles = h, r
            continue
        found.append((*(head or ("positions", POS_FIXED)), titles, r, i, bool(head)))
    days = [m for kind, col, _, r, _, _ in found if kind == "orders" and col.get("when", len(r)) < len(r) and (m := re.match(r"\s*(\d{1,2})/(\d{1,2})/\d{4}", str(r[col["when"]])))]
    month_first = any(int(m[2]) > 12 for m in days) and not any(int(m[1]) > 12 for m in days)
    signs, sure = {}, False  # signs: (kind, field) -> how its numbers with one reading write the decimals

    def convert(kind, col, titles, r, i, headed):
        bad, doubt = [], []
        file, line = f"{name} ({r.sheet})" if getattr(r, "sheet", "") else name, getattr(r, "at", i)

        def get(f):
            i = col.get(f)
            return r[i] if i is not None and i < len(r) else None

        def title(f):
            return (_cell(titles[col[f]]) if col.get(f, len(titles)) < len(titles) else "") or fields(kind)[f]

        def value(f):
            v = get(f)
            if absent(v) if f in ("cost", "last", "accrued", "fees") else blank(v):
                return None
            w = readings(v)
            if not w:
                return bad.append(not_a_number(file, line, title(f), v, pdf))
            if len(set(w.values())) == 1:
                return next(iter(w.values()))
            own = signs.get((kind, f))
            seen = own or set().union(*signs.values())
            comma, dot = _written(w[","], ","), _written(w["."], ".")
            column, text = title(f), _cell(v)
            if len(seen) > 1:
                return bad.append(T('{0}, riga {1}, colonna "{2}": "{3}" può essere {4} o {5}, e gli altri numeri del file usano sia il punto sia la virgola '
                                    "per i decimali. Carica l'Excel o il CSV al posto del PDF", file, line, column, text, comma, dot) if pdf else
                                  T('{0}, riga {1}, colonna "{2}": "{3}" può essere {4} o {5}, e gli altri numeri del file usano sia il punto sia la virgola '
                                    'per i decimali. Scrivi {4} oppure {5}', file, line, column, text, comma, dot))
            sign = next(iter(seen), ",")
            used, other = (comma, dot) if sign == "," else (dot, comma)
            if not seen:
                doubt.append(T('{0}, riga {1}, colonna "{2}": "{3}" può essere {4} o {5}. Ho letto {4}: se non è giusto, '
                               "carica l'Excel o il CSV al posto del PDF", file, line, column, text, used, other) if pdf else
                             T('{0}, riga {1}, colonna "{2}": "{3}" può essere {4} o {5}. Ho letto {4}: se non è giusto, scrivi {5} nel file e caricalo di nuovo',
                               file, line, column, text, used, other))
            elif not own:
                doubt.append(T('{0}, riga {1}, colonna "{2}": "{3}" letto come {4}, perché gli altri numeri del file usano "{5}" per i decimali. Se non è giusto, '
                               "carica l'Excel o il CSV al posto del PDF", file, line, column, text, used, sign) if pdf else
                             T('{0}, riga {1}, colonna "{2}": "{3}" letto come {4}, perché gli altri numeri del file usano "{5}" per i decimali. Se non è giusto, '
                               'scrivi {6} nel file e caricalo di nuovo', file, line, column, text, used, sign, other))
            return w[sign]

        def missing(f):
            return T('{0}, riga {1}, colonna "{2}": manca il valore', file, line, title(f))

        def no_isin(v):
            return T('{0}, riga {1}, colonna "{2}": "{3}" non è un codice ISIN: servono 2 lettere, 9 lettere o cifre e una cifra finale', file, line, title("isin"), _cell(v))

        def unclear(missing):
            return T("{0}, riga {1}: riga non leggibile. Controlla {2}", file, line, ", ".join(map(title, missing)))
        if month_first and kind == "orders" and "/" in str(get("when")):
            bad.append(T('{0}, riga {1}, colonna "{2}": in questo file le date sembrano scritte con il mese prima del giorno ("{3}"). Scrivile come giorno/mese/anno oppure anno-mese-giorno', file, line, title("when"), _cell(get("when"))))
        x = _order(get, value, bad, missing, unclear, "side" not in col, "eseguit" in norm(title("qty"))) if kind == "orders" else _position(get, value, bad, missing, no_isin, headed or sure)
        if x and doubt and "skip" not in x:
            x["warn"] = ". ".join(doubt)
        return x
    # only the rows of real orders and positions say how the decimals are written: totals and notes may come from elsewhere
    good = [f for f in found if (f[-1] or not head) and (x := convert(*f)) and "skip" not in x]
    sure = not head and bool(good)
    for kind, col, _, r, _, _ in good:
        for f in NUMBERS[kind]:
            if len(w := readings(r[col[f]]) if col.get(f, len(r)) < len(r) else {}) == 1:
                signs.setdefault((kind, f), set()).update(w)
    for f in found:
        if x := convert(*f):
            (orders if f[0] == "orders" else positions).append(x)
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
    error, pdf = None, data[:4] == b"%PDF"
    try:
        if pdf:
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
            orders, positions = ([], []) if miss else extract(rows, (kind, at, col), name, pdf)
            error = T("colonne da indicare: {0}", ", ".join(miss)) if miss else None
            if not miss and all(x.get("skip") for x in orders + positions):
                error = T("nessuna riga leggibile con queste colonne")
        else:
            orders, positions = extract(rows, name=name, pdf=pdf)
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
