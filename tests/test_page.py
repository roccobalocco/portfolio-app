"""Opens every page in a real browser, on an empty database with one invented instrument. Skipped without Playwright."""
import re
import threading
import time

import httpx
import pandas as pd
import pytest
import uvicorn

from app import db, lang, main, prices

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
        for v in ("dashboard", "esposizione", "andamento", "simulazioni", "analisi", "movimenti"):
            page.evaluate("v => { location.hash = v }", v)
            sync.expect(page.locator(f"#v-{v}")).to_be_visible()
            sync.expect(page.locator(f"#v-{v}")).not_to_have_class(re.compile("loading"), timeout=60_000)
            for width in (390, 1366):
                page.set_viewport_size({"width": width, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth") <= width, (v, width)
        sync.expect(page.locator("#h-value")).to_contain_text("120")
        page.evaluate("location.hash = 'dashboard'")
        sync.expect(page.locator("#kpis + p")).to_be_visible()  # the rules are Italian: read with the net figures, not folded away
        ids = set(page.evaluate("[...document.querySelectorAll('[id]')].map(e => e.id)"))
    assert not errors and {"dlg-term", "x-map", "b-metrics", "fr-form"} <= ids


def test_known_labels_are_translated_only_on_screen(url):
    def call(method, path, body=None):
        return httpx.request(method, url + path, json=body, headers={"Accept-Language": "it"}).raise_for_status().json()
    typed = {"name": "Europa", "price_source": "manual", "manual_price": 10, "region": "Europe", "instrument": "azione mia"}  # words of a person, one equal to a translation
    first = call("POST", "/api/assets", typed)["id"]
    for note in ("Esempio", "Europa"):  # the first is written by the app, the second by a person
        call("POST", "/api/transactions", {"asset_id": first, "date": "2024-01-02", "kind": "BUY", "quantity": 1, "price": 10, "note": note})
    call("PUT", "/api/strategies", [{"name": "Europa", "targets": {"Europa": 100}}])
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="en-GB")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url + "/#movimenti")
        page.click("#a-new")
        page.fill("#af-name", "Mine")
        page.select_option("#af-source", "manual")
        page.fill("#af-mprice", "12")
        page.fill("#af-region", " emerging COUNTRIES")
        page.fill("#af-instr", "Fund")
        page.click("#af-save")
        row = page.locator("#a-table tr", has_text="Mine")
        sync.expect(row).to_contain_text("Stocks · Developed")
        sync.expect(row).to_contain_text("Emerging countries")

        def saved(i):
            return [call("GET", "/api/assets")[i][k] for k in ("asset_class", "area", "region", "instrument")]
        new = next(i for i, a in enumerate(call("GET", "/api/assets")) if a["name"] == "Mine")
        assert saved(new) == ["Azionario", "Sviluppati", "Paesi emergenti", "Fondo"]
        for name, i in (("Mine", new), ("Europa", 1 - new)):  # opened and saved again: nothing changes but the name
            before = saved(i)
            page.locator("#a-table tr", has=page.locator(f'b[title="{name}"]')).locator("[data-edit]").click()
            if name == "Mine":
                assert [page.input_value("#af-" + k) for k in ("class", "area", "region", "instr")] == ["Azionario", "Sviluppati", "Emerging countries", "Fund"]
            page.fill("#af-name", name + " 2")
            page.click("#af-save")
            sync.expect(page.locator("#a-table")).to_contain_text(name + " 2")
            assert saved(i) == before
        sync.expect(page.locator("#tx-table")).to_contain_text("Example")
        page.locator("#tx-table tr", has_text="Example").locator("[data-tx]").click()
        assert page.input_value("#tx-note") == "Example"
        page.fill("#tx-price", "11")
        page.click("#tx-save")
        sync.expect(page.locator("#tx-table")).to_contain_text("11.0000")
        assert sorted(x["note"] for x in call("GET", "/api/transactions")) == ["Esempio", "Europa"]
        sync.expect(page.locator("#tx-table")).to_contain_text("Europa")
        # a name already in use stays that name, also when it is the translation of a label: "Bonds" is a target, "Europe" the region of an asset
        call("PUT", "/api/strategies", [{"name": "Europa", "targets": {"Europa": 60, "Bonds": 40}}])
        call("PUT", f"/api/assets/{first}", {**typed, "instrument": "Bond"})
        page.reload()
        for name, region, instrument in (("Third", "Bonds ", "Bond"), ("Fourth", "Europe", "Stock")):
            page.click("#a-new")
            page.fill("#af-name", name)
            page.select_option("#af-source", "manual")
            page.fill("#af-mprice", "12")
            page.fill("#af-region", region)
            page.fill("#af-instr", instrument)
            page.click("#af-save")
            sync.expect(page.locator("#a-table")).to_contain_text(name)
        assert {a["name"]: (a["region"], a["instrument"]) for a in call("GET", "/api/assets") if a["name"] in ("Third", "Fourth")} == {"Third": ("Bonds", "Bond"), "Fourth": ("Europe", "Azione")}
        page.evaluate("location.hash = 'dashboard'")
        assert page.locator("#st-pick option").all_inner_texts() == ["Europa"] and page.locator("#st-table [data-target]").first.get_attribute("aria-label") == "Target weight Europe"


def test_a_page_that_loads_is_blocked_and_the_menu_is_not(url):
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT", viewport={"width": 1366, "height": 500})
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url + "/#movimenti")
        sync.expect(page.locator("#v-movimenti")).to_have_attribute("aria-busy", "false")
        page.keyboard.press("Escape")  # the welcome, when this test runs alone
        page.evaluate("scrollTo(0, 400)")
        assert page.evaluate("scrollY") > 100
        held = []
        page.route("**/api/performance*", lambda r: held.append(r))
        page.evaluate("location.hash = 'andamento'")
        sync.expect(page.locator("#v-andamento + .waiting")).to_contain_text("Di solito circa")
        assert page.evaluate("[scrollY, document.querySelector('#v-andamento').inert, getComputedStyle(document.documentElement).overflowY]") == [0, True, "hidden"]
        page.click("#nav a[href='#dashboard']")  # the menu still works, and the other page is free
        sync.expect(page.locator("#v-dashboard")).to_be_visible()
        assert page.evaluate("[document.querySelector('#v-dashboard').inert, getComputedStyle(document.documentElement).overflowY]") == [False, "visible"]
        sync.expect(page.locator(".waiting")).to_be_hidden()
        page.evaluate("location.hash = 'andamento'")
        sync.expect(page.locator(".waiting")).to_be_visible()
        for r in held:
            r.continue_()
        sync.expect(page.locator(".waiting")).to_have_count(0)
        assert page.evaluate("[document.querySelector('#v-andamento').inert, document.querySelector('#v-andamento').className]") == [False, "view on"]


def test_units_to_buy_of_a_bond_are_nominal(url):  # 1,000 at a price of 100 (% of the nominal value) is 1,000 of nominal value, not 10
    def call(method, path, body):
        return httpx.request(method, url + path, json=body, headers={"Accept-Language": "it"}).raise_for_status().json()
    for name, mult, qty in (("Stato", .01, 1000), ("Quota", 1, 30)):  # 1,000 and 3,000 euro: half and half needs +1,000 and -1,000
        i = call("POST", "/api/assets", {"name": name, "price_source": "manual", "manual_price": 100, "price_mult": mult, "region": "Zona " + name})["id"]
        call("POST", "/api/transactions", {"asset_id": i, "date": "2024-01-02", "kind": "BUY", "quantity": qty, "price": 100})
    call("PUT", "/api/strategies", [{"name": "Zone", "targets": {"Zona Stato": 50, "Zona Quota": 50}}])
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="en-GB")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url)
        sync.expect(page.locator("#st-table tr", has_text="Zona Stato")).to_contain_text("+1,000.0 Stato")
        sync.expect(page.locator("#st-table tr", has_text="Zona Quota")).to_contain_text("-10.0 Quota")
        for width in (390, 1366):  # 1,000 of 4,000: a quarter of the ribbon, whatever the text needs
            page.set_viewport_size({"width": width, "height": 844})
            w = page.evaluate("Object.fromEntries([...document.querySelectorAll('.rib button')].map(b => [b.dataset.r, b.getBoundingClientRect().width]))")
            assert w["Zona Stato"] / (w["Zona Stato"] + w["Zona Quota"]) == pytest.approx(.25, abs=.005), width


@pytest.mark.parametrize("path", ["/informazioni", "/condizioni"])
@pytest.mark.parametrize("code", lang.LANGS)
def test_only_a_translation_says_it_is_one(url, code, path):
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale=code)
        page.goto(url + path)
        sync.expect(page.locator(".translated")).to_be_visible(visible=code != "it")


def test_what_is_saved_is_what_was_asked(url):  # a reload under a half-written form, a double click, one click too many
    def call(method, path, body=None):
        return httpx.request(method, url + path, json=body, headers={"Accept-Language": "it"}).raise_for_status().json()
    ids = {n: call("POST", "/api/assets", {"name": n, "price_source": "manual", "manual_price": 10})["id"] for n in ("Alfa", "Beta")}
    call("POST", "/api/transactions", {"asset_id": ids["Beta"], "date": "2024-01-02", "kind": "BUY", "quantity": 5, "price": 10})
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url + "/#movimenti")
        page.locator("#tx-table [data-tx]").click()
        with page.expect_response("**/api/transactions"):
            page.click("#hide")
        sync.expect(page.locator("#v-movimenti")).to_have_attribute("aria-busy", "false")
        assert page.input_value("#tx-asset") == str(ids["Beta"])
        page.fill("#tx-qty", "6")
        page.click("#tx-save")
        sync.expect(page.locator("#tx-save")).to_have_text("Aggiungi")
        assert [(x["asset_id"], x["quantity"]) for x in call("GET", "/api/transactions")] == [(ids["Beta"], 6)]

        def slow(r):
            time.sleep(.3)
            r.continue_()
        page.route("**/api/transactions", slow)
        page.route("**/api/assets", slow)
        page.fill("#tx-qty", "1")
        page.fill("#tx-price", "10")
        page.dblclick("#tx-save")
        sync.expect(page.locator("#tx-table tbody tr")).to_have_count(2)
        page.click("#a-new")
        page.fill("#af-name", "Gamma")
        page.select_option("#af-source", "manual")
        page.fill("#af-mprice", "12")
        page.dblclick("#af-save")
        sync.expect(page.locator("#a-table")).to_contain_text("Gamma")
        assert len(call("GET", "/api/transactions")) == 2 and len(call("GET", "/api/assets")) == 3

        call("PUT", "/api/strategies", [{"name": x, "targets": {"Zona": 100}} for x in "PQR"])
        page.goto(url + "/#dashboard")
        page.reload()
        page.locator("#st-del").click(click_count=3)
        sync.expect(page.locator("#st-pick option")).to_have_count(2)
        page.wait_for_timeout(300)
        assert [s["name"] for s in call("GET", "/api/settings")["strategies"]] == ["Q", "R"]


def test_new_prices_and_new_transactions_reach_every_page(url):
    i = httpx.post(url + "/api/assets", json={"name": "Alfa", "price_source": "manual", "manual_price": 10}).json()["id"]
    httpx.post(url + "/api/transactions", json={"asset_id": i, "date": "2024-01-02", "kind": "BUY", "quantity": 5, "price": 10})
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        with page.expect_response("**/api/performance*"):
            page.goto(url + "/#andamento")
        with page.expect_response("**/api/performance*"):
            page.click("#refresh")
        page.evaluate("location.hash = 'movimenti'")
        sync.expect(page.locator("#tx-table tbody tr")).to_have_count(1)
        held = []
        page.route("**/api/portfolio", lambda r: held.append(r))
        page.fill("#tx-qty", "1")
        page.fill("#tx-price", "10")
        page.click("#tx-save")
        sync.expect(page.locator("#tx-save")).to_be_enabled()
        with page.expect_response("**/api/performance*"):  # the portfolio is still on its way
            page.evaluate("location.hash = 'andamento'")
        for r in held:
            r.continue_()


def test_an_old_answer_is_not_the_preview_of_the_new_file(url):
    csv = lambda name: {"name": name + ".csv", "mimeType": "text/csv", "buffer": f"Titolo;Segno;Quantità;Prezzo;Data\n{name};Acquisto;1;10;18/12/2026".encode()}
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url + "/#movimenti")
        sync.expect(page.locator("#v-movimenti")).to_have_attribute("aria-busy", "false")
        page.keyboard.press("Escape")
        held = []
        page.route("**/api/import", lambda r: held.append(r) if not held else r.continue_())
        page.set_input_files("#imp-files", csv("Primo"))
        page.set_input_files("#imp-files", csv("Secondo"))
        sync.expect(page.locator("#imp-out")).to_contain_text("Secondo")
        with page.expect_response("**/api/import"):
            held[0].continue_()
        page.wait_for_timeout(200)
        sync.expect(page.locator("#imp-out")).to_contain_text("Secondo")
        assert "Primo" not in page.inner_text("#imp-out")


def test_the_other_corrected_payments_stay(url):
    due = [{"asset_id": 1, "key": f"2026-0{i}-01", "name": f"Fondo {i}", "kind": "dividendo", "date": f"2026-0{i}-01", "gross": 10, "net": 7.4} for i in (1, 2)]
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.route("**/api/income/due", lambda r: r.fulfill(json={"items": due, "skipped": 0}))
        page.route("**/api/income/confirm", lambda r: (due.pop(0), r.fulfill(json={"added": 1})))
        page.goto(url + "/#dashboard")
        sync.expect(page.locator("[data-dn]")).to_have_count(2)
        page.keyboard.press("Escape")
        page.fill("[data-dn='1']", "6.66")
        page.fill("[data-dd='1']", "2026-02-05")
        page.click("[data-dok='0']")
        sync.expect(page.locator("[data-dn]")).to_have_count(1)
        assert [page.input_value("[data-dn]"), page.input_value("[data-dd]")] == ["6.66", "2026-02-05"]


def test_the_laboratory_shows_the_weights_of_today(url):
    ids = [httpx.post(url + "/api/assets", json={"name": n, "price_source": "fixed", "manual_price": 100}).json()["id"] for n in ("Alfa", "Beta")]
    buy = lambda i, q: httpx.post(url + "/api/transactions", json={"asset_id": i, "date": "2024-01-02", "kind": "BUY", "quantity": q, "price": 100}).raise_for_status()
    buy(ids[0], 10)
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.route(lambda u: not u.startswith(url), lambda r: r.abort())
        page.goto(url + "/#simulazioni")
        page.fill("#lab-table input", "60")
        buy(ids[1], 30)
        page.reload()
        sync.expect(page.locator("#lab-table tbody tr")).to_have_count(2)
        rows = [r.split("\t") for r in page.locator("#lab-table tbody tr").all_inner_texts()]
        assert ["25,0" in rows[0][1], "75,0" in rows[1][1]] == [True, True]
        assert [x.input_value() for x in page.locator("#lab-table input").all()] == ["60", "0"]


def test_the_grid_of_years_has_only_whole_years(url, monkeypatch):
    days = [d.date().isoformat() for d in pd.bdate_range("2014-12-31", "2025-01-15")]
    monkeypatch.setattr(prices, "_fetch_one", lambda s, start: ([(s, d, 100 + i / 100, 100 + i / 100) for i, d in enumerate(days)], "EUR"))
    monkeypatch.setattr(prices, "_quote_one", lambda s: {"symbol": s, "last": 126.0, "prev": 126.0, "currency": "EUR", "time": 0})
    i = httpx.post(url + "/api/assets", json={"name": "Fondo", "symbol": "GRIGLIA.MI"}).json()["id"]
    httpx.post(url + "/api/transactions", json={"asset_id": i, "date": "2024-01-02", "kind": "BUY", "quantity": 5, "price": 10})
    stub = "window.Plotly = {register() {}, purge() {}, relayout() {}, Plots: {resize() {}}, react(el, data) { el.on = () => {}; (window.drawn ??= {})[el.id] = data }}"
    with sync.sync_playwright() as p, p.chromium.launch() as browser:
        page = browser.new_page(locale="it-IT")
        page.add_init_script("Object.defineProperty(HTMLScriptElement.prototype, 'integrity', {set() {}})")  # for the chart library of this test
        page.route(lambda u: not u.startswith(url), lambda r: r.fulfill(body=stub, content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}) if "plotly" in r.request.url else r.abort())
        page.route("**/api/benchmarks", lambda r: r.fulfill(json=[]))
        page.goto(url + "/#analisi")
        sync.expect(page.locator("#v-analisi")).to_have_attribute("aria-busy", "false", timeout=60_000)
        page.wait_for_timeout(300)
        assert page.evaluate("drawn['r-grid'][0].x") == [str(y) for y in range(2015, 2025)]
