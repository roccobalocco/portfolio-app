"""One's own portfolio as a CSV table for another person.

Weights without amounts are whole percentages on purpose. ETFs are bought in whole units at public prices, so with one or
two decimals often only one total value gives exactly those weights: from them anybody could work out the amounts."""
import csv
import io
import math

from . import analytics, readers

FIELDS = {"name": "Titolo", "isin": "ISIN", "symbol": "Simbolo", "asset_class": "Classe", "area": "Area", "region": "Regione", "instrument": "Strumento"}
WEIGHT, AMOUNTS = "Peso %", ["Quantità", "Valore €", "Costo €"]  # right after the name: the preview must show them without scrolling
FORMULA = tuple("=+-@＝＋－＠")  # Excel runs a cell that starts like this (tabs and new lines are already gone)


def _text(v):
    s = " ".join(str(v or "").split())
    return "'" + s if s.startswith(FORMULA) else s


def _num(x, digits):
    return f"{x:.{digits}f}".replace(".", ",")


def _shares(values, digits):
    """Percentages that add up to exactly 100: what rounding down leaves over goes to the largest remainders."""
    total = math.fsum(values)
    if total <= 0:
        return [0.0] * len(values)
    unit = 10 ** digits
    exact = [v / total * 100 * unit for v in values]
    out = [math.floor(x + 1e-9) for x in exact]
    for i in sorted(range(len(out)), key=lambda i: out[i] - exact[i])[:100 * unit - sum(out)]:
        out[i] += 1
    return [x / unit for x in out]


def table(amounts=False):
    held = [p for p in analytics.portfolio()["positions"] if p["qty"] > 0]
    digits = 2 if amounts else 0
    rows = []
    # sorted by the weight as written: the order of equal weights must not say which one is larger
    for w, p in sorted(zip(_shares([p["value"] for p in held], digits), held), key=lambda x: (-x[0], x[1]["name"])):
        notes = []
        if p["no_price"]:
            notes.append("prezzo mancante: stimato dal costo di acquisto")
        if not w:
            notes.append(f"peso inferiore a {_num(10 ** -digits, digits)}%")
        name, *codes = [_text(p[k]) for k in FIELDS]
        rows.append([name, _num(w, digits)]
                    + ([_num(p["qty"], 6).rstrip("0").rstrip(","), _num(p["value"], 2), _num(p["cost"], 2)] if amounts else [])
                    + codes + [", ".join(notes)])
    name, *codes = FIELDS.values()
    rows.insert(0, [name, WEIGHT, *(AMOUNTS if amounts else []), *codes, "Avviso"])
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerows(rows)
    return {"name": "portafoglio-con-importi.csv" if amounts else "composizione-portafoglio.csv",
            "rows": rows, "csv": "\ufeff" + out.getvalue()}  # the mark tells Excel that the text is UTF-8


def is_shared(rows):
    return bool(rows) and {readers.norm(c) for c in (WEIGHT, *FIELDS.values())} <= {readers.norm(c) for c in rows[0]}
