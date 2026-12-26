"""Opens every page in a real browser, on an empty database with one invented instrument. Skipped without Playwright."""
import re
import threading
import time

import pytest
import uvicorn

from app import db, lang, main

sync = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def url(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "p.db"))  # an empty one for each language
    db.init()
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    t.join(10)


@pytest.mark.parametrize("code", lang.LANGS)
def test_every_page_opens(url, code):
    ids = set()
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page, errors = browser.new_page(locale=code), []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None)
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())  # no charts and fonts: the test must not depend on other sites
        page.goto(url)
        page.click("#ob-own")  # the welcome of an empty account
        page.click("[data-way=a-new]")
        page.fill("#af-name", "Titolo inventato")
        page.select_option("#af-source", "manual")
        page.fill("#af-mprice", "12")
        page.click("#af-save")
        sync.expect(page.locator("#a-table")).to_contain_text("Titolo inventato")
        page.fill("#tx-qty", "10")
        page.fill("#tx-price", "11")
        page.click("#tx-save")
        sync.expect(page.locator("#tx-table tbody tr")).to_have_count(1)
        for v in ("dashboard", "esposizione", "andamento", "simulazioni", "analisi"):
            page.evaluate("v => { location.hash = v }", v)
            sync.expect(page.locator(f"#v-{v}")).to_be_visible()
            sync.expect(page.locator(f"#v-{v}")).not_to_have_class(re.compile("loading"), timeout=60_000)
        sync.expect(page.locator("#h-value")).to_contain_text("120")
        page.evaluate("location.hash = 'dashboard'")
        sync.expect(page.locator("#kpis + p")).to_be_visible()  # the rules are Italian: read with the net figures, not folded away
        ids = set(page.evaluate("[...document.querySelectorAll('[id]')].map(e => e.id)"))
    assert not errors and {"dlg-term", "x-map", "b-metrics", "fr-form"} <= ids


@pytest.mark.parametrize("path", ["/informazioni", "/condizioni"])
@pytest.mark.parametrize("code", lang.LANGS)
def test_only_a_translation_says_it_is_one(url, code, path):
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale=code)
        page.goto(url + path)
        sync.expect(page.locator(".translated")).to_be_visible(visible=code != "it")
