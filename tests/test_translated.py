"""No Italian left in the other languages: every page and window on the sample portfolio, with invented prices and no network. Skipped without Playwright."""
import datetime as dt
import html
import json
import re
import threading
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
import uvicorn

from app import db, exposure, lang, main, prices

sync = pytest.importorskip("playwright.sync_api")
LABELS = json.loads((Path(__file__).parent.parent / "app/words/labels.json").read_text("utf-8"))
LOCALES = {"en": "en-GB", "de": "de-DE", "es": "es-ES"}

# In place of Plotly: it keeps the texts it was asked to draw. The real one comes from another site, with a checksum
PLOTLY = """window.Plotly = {register() {}, purge() {}, Plots: {resize() {}}, async relayout(el, x) { drawn(x) }, async react(el, data, layout) {
  el._fullLayout = {_size: {w: 900, h: 500}}; el.on = () => {}; drawn([data, layout]) }};"""
START = """Object.defineProperty(HTMLScriptElement.prototype, 'integrity', {set() {}}); window.charts = [];
  window.drawn = x => { if (typeof x === 'string') charts.push(x.replace(/<[^>]*>/g, ' ')); else if (x && typeof x === 'object') Object.values(x).forEach(drawn) };"""
# All the text of the document, hidden windows included: one line for each block, because the glossary puts words of a sentence in buttons
READ = """() => { const out = charts.splice(0); let last, line = '';
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) { let e = walk.currentNode.parentElement; if (e.closest('script, style')) continue;
    while (e.matches('b, i, s, u, a, em, strong, small, span, button[data-g], time, code')) e = e.parentElement;
    if (e !== last) { out.push(line); line = ''; last = e } line += walk.currentNode.data }
  out.push(line);
  for (const e of document.querySelectorAll('*')) for (const k of ['aria-label', 'title', 'placeholder', 'aria-valuetext', 'alt']) if (e.hasAttribute(k)) out.push(e.getAttribute(k));
  return out.map(x => x.replace(/\\s+/g, ' ').trim()).filter(Boolean) }"""


@pytest.fixture
def url(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "p.db"))
    monkeypatch.setattr(db, "CACHE_PATH", str(tmp_path / "c.db"))
    days = [d for i in range((dt.date.today() - dt.date(1996, 1, 1)).days) if (d := dt.date(1996, 1, 1) + dt.timedelta(i)).weekday() < 5]

    def series(s):
        return 60 * np.exp(np.cumsum(np.random.default_rng(sum(map(ord, s))).normal(.0003, .008, len(days))))
    monkeypatch.setattr(prices, "_fetch_one", lambda s, start: ([(s, d.isoformat(), float(p), float(p)) for d, p in zip(days, series(s))], "EUR"))
    monkeypatch.setattr(prices, "_quote_one", lambda s: {"symbol": s, "last": float(series(s)[-1]), "prev": float(series(s)[-2]), "currency": "EUR", "time": int(time.time())})
    monkeypatch.setattr(prices, "bond_list", lambda: [])
    sectors = list(exposure.SECTORS)
    rows = [[f"Firm {i}", f"X{i}", ["USA", "JPN", "GBR", "CHN", "FRA", "ND"][i % 6], sectors[i % len(sectors)], 1 / 60, "EUR"] for i in range(60)]
    monkeypatch.setattr(exposure, "_download", lambda isin: (rows, "2026-12-22"))
    exposure._failed.clear()
    db.init()
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    httpx.post(base + "/api/demo", headers={"Accept-Language": "en"}).raise_for_status()
    yield base
    server.should_exit = True
    t.join(10)


def italian(code, lines):
    """The Italian texts of the app found in these lines: each whole piece of a text between its placeholders and tags, and the stored labels."""
    words, text = lang.WORDS[code], "\n".join(lines)
    plain = lambda s: re.sub(r"\s+", " ", html.unescape(s))
    known, letter, found = plain("\n".join(words.values())), "[^\\W\\d_]", set()
    for key in words:
        # not under 13 characters: words like Area, Data or Capitale are also in other languages, in names and inside longer words
        for piece in map(str.strip, re.split(r"\{\d+\}|\{\{.*?\}\}|<[^>]+>", plain(key))):
            if len(piece) > 12 and piece not in known and piece in text:
                found.add(piece)
    return sorted(found | {x for x in LABELS if words[x] != x and not re.search(rf"(?<!{letter}){re.escape(x)}(?!{letter})", known)
                           and re.search(rf"(?<!{letter}){re.escape(x)}(?!{letter})", text)})


def test_the_check_finds_italian():
    line = "Non hai titoli in Europe: quota ripartita sul resto. Paesi emergenti: 20%"
    assert italian("en", [line]) == [": quota ripartita sul resto.", "Non hai titoli in", "Paesi emergenti"]
    assert italian("en", ["Emerging countries: 20%", "MSCI World"]) == []


def test_no_italian_left(url):
    found = {code: set() for code in LOCALES}
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        pages = {}
        for code, locale in LOCALES.items():
            page = pages[code] = browser.new_page(locale=locale, reduced_motion="reduce")
            page.add_init_script(START)
            page.route(lambda u: not u.startswith(url), lambda r: r.fulfill(body=PLOTLY, content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}) if "plotly" in r.request.url else r.abort())
            page.goto(url)

        def read():
            for code, page in pages.items():
                found[code].update(page.evaluate(READ))

        def click(selector):  # some buttons are in a closed menu
            for page in pages.values():
                page.eval_on_selector(selector, "e => e.click()")

        def forms(view):  # the first form of every chart together, then the second...
            for page in pages.values():
                for i in range(4):
                    page.evaluate("([v, i]) => document.querySelectorAll(`#v-${v} [data-forms]`).forEach(x => x.children[i]?.click())", [view, i])
                    page.wait_for_load_state("networkidle")
                    found[page.evaluate("document.documentElement.lang")].update(page.evaluate(READ))

        def settle(view):
            for page in pages.values():
                sync.expect(page.locator(f"#v-{view}")).to_be_visible()
                sync.expect(page.locator(f"#v-{view}.loading, #v-{view} .wait, #v-{view}.wait")).to_have_count(0, timeout=60_000)
                page.wait_for_load_state("networkidle")
        for view in ("dashboard", "esposizione", "andamento", "analisi", "simulazioni", "movimenti"):
            for page in pages.values():
                page.evaluate("v => { location.hash = v }", view)
            settle(view)
            if view == "simulazioni":
                click("#fr-go")
                settle(view)
                read()
                for page in pages.values():
                    page.select_option("#fr-by", "asset")
                click("#fr-go")
                settle(view)
            read()
            forms(view)
            if view == "dashboard":
                click("#inv-form button")
                settle(view)
                read()
            if view == "esposizione":
                for dim in ("region", "area", "sector", "company", "ops"):
                    click(f"#x-dim [data-d={dim}]")
                    settle(view)
                    read()
            click("#custom")
            read()
            click("#cz-close")
        click("[data-gloss]")
        read()
        click("#gl-close")
        click("#a-table [data-edit]")
        for page in pages.values():
            sync.expect(page.locator("#dlg-asset")).to_be_visible()
        assert {code: (page.input_value("#af-region"), page.input_value("#af-area")) for code, page in pages.items()} == {
            code: (lang.WORDS[code]["Governativo Eurozona"], "Obbligazioni") for code in pages}
        read()
        click("#af-close")
        click("[data-share]")
        for page in pages.values():
            sync.expect(page.locator("#dlg-share")).to_be_visible()
            page.wait_for_load_state("networkidle")
        read()
        click("#sh-story")
        for code, page in pages.items():
            sync.expect(page.locator("dialog.wr[open][data-card]:not([data-card=''])")).to_be_visible()
            while True:
                found[code].update(page.evaluate(READ))
                if page.get_attribute(".wr-next", "aria-disabled") == "true":
                    break
                page.eval_on_selector(".wr-next", "e => e.click()")
    left = {code: {x: next(line for line in lines if x in line)[:160] for x in italian(code, lines)} for code, lines in found.items()}
    assert not any(left.values()), json.dumps(left, ensure_ascii=False, indent=1)
