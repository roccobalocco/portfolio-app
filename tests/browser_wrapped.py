"""Browser check of "Storia in immagini" (web/src/story), with invented portfolios and prices. Not run by pytest: it needs Playwright.

    python tests/browser_wrapped.py [python with the app's packages] [folder for the pictures] [part of a check's name]

It starts one server per portfolio on ports 8831-8836, or from WRAPPED_PORT, and stops them at the end."""
import datetime as dt
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORTS = {n: int(os.environ.get("WRAPPED_PORT", 8831)) + i for i, n in enumerate(("main", "loss", "single", "empty", "short", "long"))}
TODAY = dt.date.today()
FUNDS = {  # name, isin, region, class, instrument, yearly growth
    "main": [("Azioni Mondo Inventate UCITS ETF Accumulazione EUR Hedged Classe 1C", "XX0000000001", "Globale", "Azionario", "ETF", .14),
             ("Pinco Europa ETF", "XX0000000002", "Europa", "Azionario", "ETF", .06), ("Pallino Asia Emergente ETF", "XX0000000003", "Asia emergente", "Azionario", "ETF", -.09),
             ("Officine Sempronio e Figli Costruzioni Meccaniche Internazionali S.p.A. Azioni Ordinarie", "IT0000000004", "Italia", "Azionario", "Azione", .31), ("Titolo di Stato Finto 2031", "IT0000000005", "Obbligazioni Italia", "Obbligazionario", "BTP", .02)],
}
FUNDS["loss"] = [(*f[:5], -abs(f[5]) - .08) for f in FUNDS["main"]]
FUNDS["single"] = FUNDS["main"][:1]
FUNDS["short"] = FUNDS["long"] = FUNDS["main"]
FUNDS["empty"] = []
QTY = [137, 211, 173, 419, 83]  # x 100 = 13.700, 21.100...: amounts easy to look for


# ------------------------------------------------------------------ server (python with the app's packages)
def serve(kind):
    sys.path.insert(0, str(ROOT))
    import numpy as np
    import uvicorn

    from app import analytics, db, exposure, main, prices
    years = 6 if kind == "long" else 1
    first = {"short": TODAY - dt.timedelta(12), "long": dt.date(TODAY.year - years, 3, 5)}.get(kind, dt.date(TODAY.year, 1, 1))
    begin = dt.date(TODAY.year - years - 1, 1, 1)
    days = [begin + dt.timedelta(i) for i in range((TODAY - begin).days + 1)]
    growth = {f"F{i}": f[5] for i, f in enumerate(FUNDS[kind])} | {"IWDA.AS": .11}

    def series(sym):
        rng = np.random.default_rng(sum(map(ord, sym)))
        r = rng.normal(growth.get(sym, .05) / 365, .006, len(days))
        r += growth.get(sym, .05) / 365 - r.mean()
        return 100 * np.exp(np.cumsum(r))
    prices._fetch_one = lambda s, start: ([(s, d.isoformat(), float(p), float(p)) for d, p in zip(days, series(s))], "EUR")
    prices._quote_one = lambda s: {"symbol": s, "last": float(series(s)[-1]), "prev": float(series(s)[-2]), "currency": "EUR", "time": int(time.time())}
    lands = ["USA", "JPN", "GBR", "CHN", "FRA", "DEU", "CHE", "IND", "TWN", "CAN", "BRA", "NLD", "KOR", "AUS", "ITA", "ESP", "MEX", "ZAF"]
    rows = [[f"Società Inventata {i}", f"X{i}", lands[int(i ** .5 * 1.4) % 18 if i > 8 else 0], "Tecnologia", 1 / (i + 9), "EUR"] for i in range(480)]
    tot = sum(r[4] for r in rows)
    exposure._load = lambda: [(p, {"method": "direct" if "ETF" not in p["name"] else "index", "source": "", "date": None, "rows":
                              [[*r[:4], r[4] / tot, r[5]] for r in rows] if "ETF" in p["name"] else [[p["name"], p["isin"], "ITA", "Industria", 1.0, "EUR"]]})
                              for p in analytics.portfolio()["positions"] if p["qty"] > 0]
    c = db.open_local()
    add = "INSERT INTO transactions(asset_id,date,kind,quantity,price,fees,source) VALUES (?,?,?,?,?,?,?)"
    for i, (name, isin, region, cls, instr, _) in enumerate(FUNDS[kind]):
        aid = c.execute("INSERT INTO assets(isin,name,symbol,asset_class,region,instrument) VALUES (?,?,?,?,?,?)", (isin, name, f"F{i}", cls, region, instr)).lastrowid
        at = dict(zip(days, series(f"F{i}")))
        c.execute(add, (aid, first.isoformat(), "BUY", QTY[i], at[first], 0, "opening"))
        months = [d for d in days if d > first and d.day == 5 and (d.month + i) % 3 == 0]
        for d in months:
            c.execute(add, (aid, d.isoformat(), "BUY", 7, at[d], 1.5, ""))
        for d in months[1::2]:
            c.execute(add, (aid, d.isoformat(), "DIV", 0, 47.13, 0, ""))
    c.execute("INSERT INTO settings VALUES ('welcome', 'true')")  # already greeted: the first question would cover the empty page
    c.commit()
    c.close()
    uvicorn.run(main.app, host="127.0.0.1", port=PORTS[kind], log_level="warning")


# ------------------------------------------------------------------ browser (python with Playwright)
SPY = """() => { window.drawn = []; const f = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (s, ...a) { window.drawn.push({s, x: a[0], y: a[1], w: this.measureText(s).width, al: this.textAlign, font: this.font}); return f.call(this, s, ...a) } }"""
ALL = "() => [window.drawn.map(t => t.s).join(' | '), document.querySelector('.wr').innerHTML, document.querySelector('.wr').innerText].join(' ### ')"


def run(python, out):
    from playwright.sync_api import sync_playwright
    out.mkdir(parents=True, exist_ok=True)
    servers = []
    for kind, port in PORTS.items():
        tmp = tempfile.mkdtemp()
        env = {**os.environ, "PORTFOLIO_DB": f"{tmp}/p.db", "PRICE_CACHE_DB": f"{tmp}/c.db"}
        env = {k: v for k, v in env.items() if not k.startswith("FIREBASE_") and k != "DATA_KEY"}
        servers.append(subprocess.Popen([python, __file__, "serve", kind], cwd=ROOT, env=env))
    try:
        for port in PORTS.values():
            for _ in range(150):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz")
                    break
                except OSError:
                    time.sleep(.2)
        with sync_playwright() as p:
            b = p.chromium.launch()
            for name, test in list(globals().items()):
                if name.startswith("check_") and (len(sys.argv) < 4 or sys.argv[3] in name):
                    t0 = time.time()
                    test(b, out)
                    for c in b.contexts:
                        c.close()
                    print("ok", name, round(time.time() - t0, 1), "s", flush=True)
            b.close()
    finally:
        for s in servers:
            s.terminate()


def until(pg, js, timeout=30000):
    """Like wait_for_function, which the strict CSP of the app forbids."""
    for _ in range(timeout // 100):
        if pg.evaluate(js):
            return
        pg.wait_for_timeout(100)
    raise AssertionError("never true: " + js)


PICS = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(tempfile.mkdtemp())


def tell(pg):
    pg.click("#v-movimenti [data-share]")
    if pg.viewport_size["width"] == 360:
        pg.locator("#sh-story").scroll_into_view_if_needed()
        pg.screenshot(path=PICS / "ui-dialog.png")
    pg.click("#sh-story")
    pg.wait_for_selector(".wr[open]")
    assert not pg.is_visible("#dlg-share")


def story(b, kind, w=390, h=844, scheme="light", motion="reduce", init="", **ctx):
    c = b.new_context(locale="it-IT", viewport={"width": w, "height": h}, color_scheme=scheme, reduced_motion=motion, accept_downloads=True, **ctx)
    pg = c.new_page()
    pg.errors = []
    pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.add_init_script(f"({SPY})(); {init}")
    pg.goto(f"http://127.0.0.1:{PORTS[kind]}/#movimenti")
    tell(pg)
    until(pg, "document.querySelector('.wr-text').textContent || document.querySelector('.wr-msg h2')", timeout=30000)
    return pg


def choose(pg, period=None, **ticks):
    if pg.is_visible(".wr-open"):
        pg.click(".wr-open")
    for k, v in ticks.items():
        pg.locator(f".wr [name={k}]").set_checked(v)
    if period:
        pg.select_option(".wr [name=period]", period)
    pg.wait_for_timeout(700)
    if pg.is_visible(".wr-open"):
        pg.click(".wr-open")


def cards(pg):
    pg.keyboard.press("Home")
    n = int(re.search(r"Scheda 1 di (\d+)", pg.text_content(".wr-text"))[1])
    out = [pg.get_attribute(".wr", "data-card")]
    for _ in range(n - 1):
        pg.keyboard.press("ArrowRight")
        out.append(pg.get_attribute(".wr", "data-card"))
    assert len(set(out)) == n, out
    return out


def export(pg, path=None):
    with pg.expect_download() as d:
        pg.click(".wr-save")
    data = Path(d.value.path()).read_bytes()
    if path:
        path.write_bytes(data)
    return d.value.suggested_filename, data


def amounts(kind):
    """Every amount, quantity and price of the invented portfolio, as the app would write it."""
    import json
    get = lambda path: json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORTS[kind]}{path}"))  # noqa: E731
    pf, perf, tx = get("/api/portfolio"), get("/api/performance"), get("/api/transactions")
    v = [pf["totals"][k] for k in ("value", "cost", "pnl", "income")] + [p[k] for p in pf["positions"] for k in ("value", "cost", "qty", "last")]
    v += [perf["kpi"][k] for k in ("start_value", "end_value", "flows", "gain")] + [t[k] for t in tx for k in ("quantity", "price")]
    out = set()
    for x in v:
        for d in (0, 2):
            s = f"{abs(x):,.{d}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
            if len(s) > 3:
                out.add(s)
    return out


def check_hidden_amounts_never_appear(b, out):
    known = amounts("main")
    pg = story(b, "main")
    for period in ("anno", "12-mesi", "inizio"):
        choose(pg, period)
        cards(pg)
    text = pg.evaluate(ALL)
    assert "€" not in text and "EUR " not in text.replace("EUR Hedged", ""), re.findall(".{40}€.{40}", text)
    found = [a for a in known if re.search(rf"(?<![\d.,]){re.escape(a)}(?![\d.,])", text)]
    assert len(known) > 60 and not found, found
    name, data = export(pg)
    assert re.fullmatch(r"portafoglio-inizio-\d-riepilogo\.png", name)
    assert struct.unpack(">II", data[16:24]) == (1080, 1920)
    kinds, i = set(), 8
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        kinds.add(data[i + 4:i + 8])
        i += 12 + n
    assert not kinds & {b"tEXt", b"iTXt", b"zTXt", b"eXIf"}, kinds
    choose(pg, money=False)                       # the same check must be able to fail
    cards(pg)
    text = pg.evaluate(ALL)
    assert "€" in text and any(a in text for a in known)
    for n, card in ((1, "rendimento"), (5, "costanza")):
        pg.keyboard.press("Home")
        for _ in range(n):
            pg.keyboard.press("ArrowRight")
        export(pg, out / f"amounts-{card}.png")
    pg.click(".wr-close")
    pg.wait_for_timeout(200)                     # the close event comes a moment later
    assert not pg.inner_text(".wr-text") and "€" not in pg.evaluate("document.querySelector('.wr').innerHTML")
    tell(pg)                                      # and every opening starts hidden again
    assert pg.locator(".wr [name=money]").is_checked()
    assert not pg.errors, pg.errors


def check_hidden_names(b, out):
    pg = story(b, "main")
    choose(pg, names=True)
    pg.evaluate("window.drawn = []")
    cards(pg)
    text = pg.evaluate(ALL)
    assert not [f[0] for f in FUNDS["main"] if f[0] in text] and "Inventata" not in text and "Pinco" not in text and "€" not in text


def check_the_eye_of_the_app_wins(b, out):
    pg = story(b, "main", init="localStorage.setItem('portafoglio.prefs.v1', '{\"hide\":true}')")
    pg.click(".wr-open")
    assert pg.locator(".wr [name=money]").is_disabled() and pg.is_visible(".wr-eye")


def check_cards_of_every_portfolio(b, out):
    full = ["copertina", "rendimento", "indice", "mesi", "titoli", "costanza", "mondo", "riepilogo"]
    late = TODAY.timetuple().tm_yday > 100       # early in the year there are not enough whole months yet
    for kind in ("main", "loss", "single", "long"):
        pg = story(b, kind)
        choose(pg, "inizio")
        got = cards(pg)
        if late:
            assert got == [c for c in full if not (kind == "single" and c == "titoli")], (kind, got)
        for i, c in enumerate(got):
            pg.keyboard.press("Home")
            for _ in range(i):
                pg.keyboard.press("ArrowRight")
            export(pg, out / f"{kind}-{i + 1}-{c}.png")
        if kind == "loss":
            pg.evaluate("window.drawn = []")
            cards(pg)
            text = pg.evaluate(ALL)
            assert "è in perdita" in text and "Nessun titolo su" in text
        # no words over the edge of the picture
        wide = pg.evaluate("window.drawn.filter(t => { const l = t.al === 'left' ? t.x : t.al === 'right' ? t.x - t.w : t.x - t.w / 2; return l < 20 || l + t.w > 1064 || t.y > 1880 }).map(t => t.s)")
        assert not wide, (kind, wide)
        assert not pg.errors, pg.errors
    pg = story(b, "short")
    assert cards(pg) == ["copertina", "mondo", "riepilogo"] and "30 giorni" in pg.text_content(".wr-skip")
    pg = story(b, "empty")
    assert pg.is_visible(".wr-msg a") and not pg.is_visible(".wr-save")
    pg.screenshot(path=out / "ui-empty.png")
    pg.click(".wr-msg a")
    assert "#movimenti" in pg.url and not pg.is_visible(".wr")


def check_letters_of_the_font(b, out):
    pg = story(b, "main")
    choose(pg, "inizio", money=False)
    cards(pg)
    bad = pg.evaluate("""() => { const g = document.createElement('canvas').getContext('2d'), w = (c, other) => { g.font = `700 80px Manrope, ${other}`; return g.measureText(c).width };
      return [...new Set(window.drawn.map(t => t.s).join('') + '+−%€…<°àèéìòùÀÈÉ’')].filter(c => w(c, 'monospace') !== w(c, 'serif')) }""")
    assert pg.evaluate("[...document.fonts].some(f => f.family === 'Manrope' && f.status === 'loaded')") and not bad, bad
    assert not pg.evaluate("Object.keys(localStorage).concat(Object.keys(sessionStorage)).filter(k => k !== 'portafoglio.prefs.v1')")


def check_commands(b, out):
    pg = story(b, "main", motion="no-preference", has_touch=True)
    here = lambda: int(re.search(r"Scheda (\d)", pg.text_content(".wr-text"))[1])  # noqa: E731
    assert here() == 1 and pg.is_visible(".wr-play")
    for key, at in (("ArrowRight", 2), ("End", 8), ("ArrowRight", 8), ("ArrowLeft", 7), ("Home", 1), ("ArrowLeft", 1)):
        pg.keyboard.press(key)                    # with no click before
        assert here() == at, key
    until(pg, "document.querySelector('.wr-text').textContent.startsWith('Scheda 2')", timeout=12000)  # goes on by itself
    pg.click(".wr-play")
    pg.wait_for_timeout(300)
    assert not pg.evaluate("document.querySelector('.wr').getAnimations({subtree: true}).length")
    r = pg.locator(".wr canvas").bounding_box()
    pg.mouse.click(r["x"] + r["width"] * .8, r["y"] + 300)
    assert here() == 3
    pg.mouse.click(r["x"] + r["width"] * .1, r["y"] + 300)
    assert here() == 2
    pg.mouse.move(r["x"] + 300, 400)
    pg.mouse.down()
    pg.mouse.move(r["x"] + 100, 405, steps=4)
    pg.mouse.up()
    assert here() == 3
    pg.keyboard.press("ArrowLeft")
    assert here() == 2
    for _ in range(12):                           # focus never reaches the page behind
        pg.keyboard.press("Tab")
        assert pg.evaluate("document.activeElement === document.body || !!document.activeElement.closest('.wr')")
    pg.keyboard.press("Escape")
    assert not pg.is_visible(".wr") and pg.evaluate("'share' in document.activeElement.dataset")
    assert not pg.errors, pg.errors


def check_share(b, out):
    spy = "navigator.canShare = d => d.files[0].type === 'image/png'; navigator.share = async d => { window.sent = [Object.keys(d).join(), d.files.length, d.files[0].name, d.files[0].size] };"
    pg = story(b, "main", init=spy)
    pg.screenshot(path=out / "ui-share.png")
    pg.click(".wr-send")
    until(pg, "window.sent")
    keys, n, name, size = pg.evaluate("window.sent")
    assert keys == "files" and n == 1 and name == "portafoglio-anno-1-copertina.png" and size > 10000
    pg = story(b, "main", init="navigator.canShare = undefined")
    assert not pg.is_visible(".wr-send") and pg.is_visible(".wr-save")


def check_failures(b, out):
    pg = story(b, "main", init="const f = window.fetch; window.fetch = (u, o) => String(u).includes('exposure') ? Promise.reject(new Error('rete')) : f(u, o);")
    assert "mondo" not in cards(pg) and "non disponibili adesso" in pg.text_content(".wr-skip")
    pg = story(b, "main", init="const f = window.fetch; window.fetch = (u, o) => String(u).includes('IWDA') && !window.good ? Promise.reject(new Error('rete')) : f(u, o);")
    assert pg.is_visible(".wr-again")
    pg.evaluate("window.good = 1")
    pg.click(".wr-again")
    until(pg, "document.querySelector('.wr-text').textContent")


def check_screens(b, out):
    for w, h, scheme in ((390, 844, "light"), (360, 640, "dark"), (820, 1180, "light"), (1366, 768, "light"), (1366, 768, "dark"), (740, 360, "light")):
        pg = story(b, "main", w, h, scheme)
        pg.keyboard.press("ArrowRight")
        pg.screenshot(path=out / f"ui-{w}-{scheme}.png")
        c = pg.locator(".wr canvas").bounding_box()
        assert abs(c["width"] / c["height"] - 9 / 16) < .01, (w, c)
        for s in (".wr-save", ".wr-close", ".wr-play"):
            r = pg.locator(s).bounding_box()
            assert r["x"] >= 0 and r["x"] + r["width"] <= w and r["y"] + r["height"] <= h and r["height"] >= 40, (w, s, r)
            assert r["x"] >= c["x"] + c["width"] or r["y"] >= c["y"] + c["height"] or r["y"] + r["height"] <= c["y"], (w, s, r, c)
        if pg.is_visible(".wr-open"):
            pg.click(".wr-open")
            assert pg.locator(".wr canvas").bounding_box() == c and pg.is_visible(".wr-last"), w  # the panel lies over the picture
            pg.screenshot(path=out / f"ui-{w}-{scheme}-panel.png")


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(sys.argv[2])
    else:
        run(sys.argv[1] if len(sys.argv) > 1 else sys.executable, PICS)
