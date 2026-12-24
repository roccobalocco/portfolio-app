"""Rebuild app/revenue.json: where the companies of MSCI World and MSCI Emerging Markets make their sales.
Run once a year from the project folder: .venv/Scripts/python scripts/revenue.py
Sources: MetricsHour "SEC EDGAR Geographic Revenue Breakdowns" (MIT, doi.org/10.5281/zenodo.24744818), World Bank GDP
(CC BY 4.0) to split regions such as "Europe", and the pages in EXTRA for large companies that do not file with the SEC."""
import csv
import io
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path
from statistics import median

import httpx

sys.path.insert(0, ".")
from app import exposure  # noqa: E402
from app.countries import COUNTRIES, UNKNOWN, _BY_NAME, norm  # noqa: E402

LINES = "https://zenodo.org/records/25126033/files/geo_revenue_lines_filtered.csv"
NAMES = "https://zenodo.org/records/25126033/files/geo_revenue_directory.csv"
GDP = "https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.CD?format=json&mrnev=1&per_page=400"
TAIWAN_GDP = 0.8e12  # shortcut: rounded by hand, the World Bank does not publish it
STOCK = "https://stockanalysis.com/quote/"
EXTRA = [  # name in the index, year, {label: amount}, source
    ("Samsung Electronics", 2025, {"Americas": 133.27, "Europe": 53.33, "Korea": 46.64, "China": 47.31, "Other Asia and Africa": 53.05}, STOCK + "krx/005930/financials/metrics/"),
    ("SK Hynix", 2025, {"United States": 66.89, "China": 19.14, "Korea": 1.93, "Other": 9.19}, "https://en.bizhankook.com/articles/31779.html"),
    ("Roche", 2025, {"United States": 25355, "Europe": 9164, "Japan": 2882, "Asia Pacific Latin America Middle East Africa and Canada": 10268,
                     "Europe Middle East and Africa": 4965, "North America": 4444, "Asia-Pacific": 3386, "Latin America": 1052}, "https://www.roche.com/media/releases/med-cor-2026-01-29"),
    ("Novartis", 2025, {"United States": 23.33, "Europe": 16.73, "Asia Africa and Australasia": 10.80, "Canada and Latin America": 3.68, "Other": 2.14}, STOCK + "swx/NOVN/financials/metrics/"),
]
ALIAS = {"taiwansemiconductormfg": "taiwansemiconductormanufacturing", "gsk": "glaxosmithkline", "ibm": "internationalbusinessmachines",
         "marshmclennan": "marsh", "slbschlumberger": "slb", "crh": "crhpublic", "wabtec": "westinghouseairbrake", "cognizanttechnologysolns": "cognizanttechnologysolutions",
         "restaurantbrandsinternational": "restaurantsbrandsinternational", "broadridgefinancialsolns": "broadridgefinancialsolutions", "fidelitynationalinfosvcs": "fidelitynationalinformation"}
NOT = {"DE0006599905"}  # the German Merck has the same name as the American one


def region(*names):
    return {k for k, v in COUNTRIES.items() if v["region"] in names}


LATAM, EUROPE = region("America Latina"), region("Europa", "Europa emergente")
EM = {k for k, v in COUNTRIES.items() if v["area"] == "Emergenti"}
DEVELOPED = {k for k, v in COUNTRIES.items() if v["area"] == "Sviluppati"}
ASIA = region("Asia emergente", "Giappone") | {"HKG", "SGP", "MAC"}
WORDS = [("north america", {"USA", "CAN"}), ("latin america", LATAM), ("south america", LATAM), ("lacc", LATAM), ("caribbean", LATAM),
         ("americas", {"USA", "CAN"} | LATAM), ("america", {"USA", "CAN"} | LATAM), ("eastern europe", region("Europa emergente")), ("western europe", region("Europa")),
         ("europe", EUROPE), ("emea", EUROPE | region("Medio Oriente", "Africa")), ("middle east", region("Medio Oriente")), ("africa", region("Africa")),
         ("southeast asia", {"SGP", "IDN", "THA", "MYS", "PHL", "VNM"}), ("south east asia", {"SGP", "IDN", "THA", "MYS", "PHL", "VNM"}),
         ("asia pacific", ASIA | {"AUS", "NZL"}), ("apac", ASIA | {"AUS", "NZL"}), ("asia", ASIA), ("oceania", {"AUS", "NZL"}), ("australasia", {"AUS", "NZL"}),
         ("greater china", {"CHN", "HKG", "TWN", "MAC"}), ("korea", {"KOR"}), ("u s", {"USA"}), ("us", {"USA"}), ("great britain", {"GBR"}),
         # labels as single companies write them
         ("europethe", EUROPE), ("eucan", EUROPE | {"CAN"}), ("apec", ASIA | {"AUS", "NZL"}), ("atlantic", EUROPE), ("pacific", ASIA | {"AUS", "NZL"}),
         ("ssea", {"SGP", "IDN", "THA", "MYS", "PHL", "VNM", "IND", "PAK", "BGD"}), ("mea", region("Medio Oriente", "Africa")), ("ea au", {"JPN", "KOR", "TWN", "AUS"}),
         ("emerging markets", EM), ("high growth markets", EM), ("developing countries", EM), ("developed markets", DEVELOPED), ("developed countries", DEVELOPED)]


def places(text):
    """Countries named in a label, directly or through a region. Longer names win."""
    t, out = f" {text} ", set()
    for w, c in WORDS:
        if f" {w} " in t:
            t, out = t.replace(f" {w} ", " | "), out | c
    for n, c in NAMES_BY_LENGTH:
        if f" {n} " in t:
            t = t.replace(f" {n} ", " | ")
            out.add(c)
    return out


NAMES_BY_LENGTH = sorted(((re.sub(r"[^a-z]+", " ", n.lower()).strip(), c) for c, n in
                          [("USA", "United States"), ("GBR", "United Kingdom"), ("KOR", "South Korea"), ("NZL", "New Zealand"), ("SAU", "Saudi Arabia"), ("ZAF", "South Africa"),
                           ("HKG", "Hong Kong")] + [(c, n) for n, c in _BY_NAME.items() if len(n) > 4 and c != UNKNOWN]), key=lambda x: -len(x[0]))


def split(lines, home, gdp, iso):
    """[(label, amount, iso codes)] -> ({country: share}, share reported country by country)"""
    tot = sum(a for _, a, _ in lines)
    codes = lambda c: {iso.get(x, UNKNOWN) for x in c.split()}
    alone = lambda n: places(n) if len(places(n)) == 1 and not OTHER.search(n) and not BUT.search(n) else set()
    named = set().union(*(codes(c) if c else alone(clean(n)) for n, _, c in lines)) - {UNKNOWN}
    out, direct = defaultdict(float), 0
    for label, amount, code in lines:
        t = clean(label)
        inside, _, outside = BUT.sub("#", t).partition("#")
        got = codes(code) if code else places(inside) or ({home} if re.search(r"domicile|domestic", inside) else set())
        exact = bool(code) or got == {home} or len(got) == 1
        if not exact:
            if t != "north america":  # when it stands beside "United States" the two overlap: Colgate and Roche report by division
                got = ((got or set(gdp)) - named - places(outside)) or set(gdp) - named
            if re.search(r"foreign|international|non u s", t):
                got -= {home}
        w = {c: gdp.get(c, 0) for c in got} if len(got) > 1 else dict.fromkeys(got, 1)
        s = sum(w.values()) or 1
        for c, x in w.items():
            out[c] += amount / tot * x / s
        direct += amount / tot * exact
    return out, direct


BUT = re.compile(r"\b(excl\w*|other than|except|ex|non|outside\w*)\b")
OTHER = re.compile(r"\b(other|rest|remaining)\b")
clean = lambda s: re.sub(r"[^a-z]+", " ", s.lower()).strip()


def short(name):
    s = unicodedata.normalize("NFKD", name.lower().replace("'s", "s")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = exposure._LEGAL.sub(" ", re.sub(r"\bintl\b", "international", s)).strip()
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\band\b|\b(incorporated|companies|class|reit|ps|n|par|def)\b.*$", " ", s))


def match(name, held, taken):
    """ISINs of a company in the indices: same name, else a name that starts like it, plus its other share classes."""
    w = ALIAS.get(short(name), short(name))
    free = {i: h[0] for i, h in held.items() if i not in taken | NOT}
    found = [i for i, h in free.items() if h == w] or [i for i, h in free.items() if min(len(w), len(h)) > 6 and (w.startswith(h) or h.startswith(w))]
    # only in these countries the first 8 characters of an ISIN identify the issuer
    issuers = {i[:8] for i in found if i[:2] in ("US", "CA", "KR")}
    return found + [i for i in free if i[:8] in issuers and i not in found], w


def main():
    get = lambda u: httpx.get(u, timeout=60, follow_redirects=True).raise_for_status()
    wb = [r for r in get(GDP).json()[1] if r["countryiso3code"] in COUNTRIES]
    gdp = {r["countryiso3code"]: r["value"] for r in wb if r["countryiso3code"] != "RUS"} | {"TWN": TAIWAN_GDP}  # most listed companies left Russia in 2022
    iso = {r["country"]["id"]: r["countryiso3code"] for r in wb} | {"TW": "TWN"}
    held = {}
    for src in (exposure.WORLD, exposure.EMERGING):
        for name, isin, c, sector, *_ in exposure.published(src)["rows"]:
            held[isin] = (short(name), c, sector, name)
    table = defaultdict(list)
    for r in csv.DictReader(io.StringIO(get(LINES).text)):
        if r["line_type"] == "revenue" and r["amount"] and float(r["amount"]) > 0:
            table[r["ticker"], int(r["fiscal_year"])].append((r["label"], float(r["amount"]), r["iso_codes"]))
    last = {t: max(y for k, y in table if k == t) for t, _ in table}
    todo = [(r["name"], last[r["ticker"]], table[r["ticker"], last[r["ticker"]]], "") for r in csv.DictReader(io.StringIO(get(NAMES).text)) if r["ticker"] in last]
    todo += [(n, y, [(k, v, "") for k, v in d.items()], u) for n, y, d, u in EXTRA]
    todo.sort(key=lambda x: short(x[0]) not in {h[0] for h in held.values()})  # exact names choose first
    out, usa, miss, taken = [], defaultdict(list), [], set()
    for name, year, lines, url in todo:
        isins, w = match(name, held, taken)
        taken |= set(isins)
        if any(held[i][0] != w for i in isins):
            print("da controllare:", name, "=", ", ".join(held[i][3] for i in isins))
        if not isins:
            miss.append(name)
            continue
        home, sector = held[isins[0]][1:3]
        s, direct = split(lines, home, gdp, iso)
        s = {c: round(x, 4) for c, x in sorted(s.items(), key=lambda x: -x[1]) if x >= 0.002}
        t = sum(s.values())
        out.append({"name": held[isins[0]][3], "year": year, "isin": sorted(isins), "direct": round(direct, 3), "shares": {c: round(x / t, 4) for c, x in s.items()}} | ({"source": url} if url else {}))
        if home == "USA":
            usa[sector].append(s.get("USA", 0))
    t = sum(gdp.values())
    doc = {"gdp": {c: round(v / t, 5) for c, v in gdp.items()}, "us_home": {k: round(median(v), 2) for k, v in usa.items() if len(v) > 4}, "companies": sorted(out, key=lambda x: x["name"])}
    Path("app/revenue.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).replace('{"name"', '\n{"name"'), encoding="utf-8")
    print(len(out), "società,", len(miss), "senza corrispondenza:", ", ".join(miss))
    print(doc["us_home"])


if __name__ == "__main__":
    main()
