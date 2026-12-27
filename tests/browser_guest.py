"""Browser check of the use without an account, with invented prices and a fake Firebase. Not run by pytest: it needs Playwright.

    python tests/browser_guest.py [python with the app's packages] [folder for the pictures] [part of a check's name]

It starts two servers on ports 8861 and 8862, or TEST_PORT and the next (the second without a data controller) and stops them at the end."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("TEST_PORT", 8861))  # another one for each part run at the same time
BASE, OFF = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{PORT + 1}"


# ------------------------------------------------------------------ server (python with the app's packages)
def serve(port):
    sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
    import datetime as dt

    import numpy as np
    import pytest
    import test_cloud
    import uvicorn
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    from app import cloud, exposure, main, prices
    _, docs = test_cloud.env.__pytest_wrapped__.obj(pytest.MonkeyPatch()) if hasattr(test_cloud.env, "__pytest_wrapped__") else test_cloud.env._get_wrapped_function()(pytest.MonkeyPatch())
    first = dt.date(2006, 1, 2)
    days = [d for i in range((dt.date.today() - first).days + 1) if (d := first + dt.timedelta(i)).weekday() < 5]

    def series(s):
        return 60 * np.exp(np.cumsum(np.random.default_rng(sum(map(ord, s))).normal(.0003, .008, len(days))))
    prices._fetch_one = lambda s, start: ([(s, d.isoformat(), float(p), float(p)) for d, p in zip(days, series(s))], "EUR")
    prices._quote_one = lambda s: {"symbol": s, "last": float(series(s)[-1]), "prev": float(series(s)[-2]), "currency": "EUR", "time": int(time.time())}
    prices.bond_list, prices.resolve = (lambda: []), (lambda q, strict=False: [] if q.startswith(("NULLA", "IE00")) else [{"symbol": s, "last": 10.0, "currency": c} for s, c in (("USA1", "USD"), ("EUR1.MI", "EUR"))])
    prices.details = lambda s: {"name": "Fondo " + s, "instrument": "ETF", "ter": .2, "asset_class": "Azionario", "area": "Emergenti", "region": "Paesi emergenti"}
    rows = [[f"Società {i}", f"X{i}", ["USA", "JPN", "GBR", "CHN", "FRA"][i % 5], "Tecnologia", 1 / 1400, "EUR"] for i in range(1400)]
    exposure._download = lambda isin: (rows, "2026-12-22")

    async def token(r):
        return JSONResponse({"t": test_cloud.token(r.query_params["uid"], email=r.query_params["email"])})

    async def control(r):  # ?NAME=number changes a limit of cloud.py, ?reset forgets the counts, ?solve=ISIN closes a request with a symbol
        for k, v in r.query_params.items():
            if k == "solve":
                docs["tickets"][v]["fields"].update(status={"stringValue": "done"}, symbol={"stringValue": "EUR1.MI"})
                continue
            if k == "reset":
                cloud._by_address.clear(), cloud._guests.clear()
            else:
                setattr(cloud, k, int(v))
        return JSONResponse({"writes": docs["writes"], "reads": docs["store"], "asked": len(docs["asked"]), "tickets": list(docs["tickets"])})
    main.app.router.routes[:0] = [Route("/__token", token), Route("/__control", control)]
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning")


# ------------------------------------------------------------------ browser (python with Playwright)
FIREBASE = """const K='fakeuser';let cb=()=>{};const auth={currentUser:null,authStateReady:async()=>{}};
const mk=e=>({email:e,emailVerified:true,providerData:[{providerId:'google.com'}],reload:async()=>{},getIdTokenResult:async()=>({signInProvider:'google.com',claims:{email_verified:true}}),
  getIdToken:async()=>(await(await fetch(`/__token?uid=${e[0]}&email=${e}`)).json()).t});
export class GoogleAuthProvider{setCustomParameters(){}} export class EmailAuthProvider{}
export const indexedDBLocalPersistence={},browserSessionPersistence={},setPersistence=async()=>{};
export const getAuth=()=>{const e=localStorage.getItem(K);auth.currentUser=e?mk(e):null;return auth};
export const onAuthStateChanged=(a,f)=>{cb=f;setTimeout(()=>f(auth.currentUser),30)};
export const signInWithPopup=async()=>{const e=window.who||'io@example.com';localStorage.setItem(K,e);auth.currentUser=mk(e);cb(auth.currentUser)};
export const signOut=async()=>{localStorage.removeItem(K);auth.currentUser=null;cb(null)};"""
STORED = """() => new Promise(ok => { const o = indexedDB.open('portafoglio-ospite'); o.onupgradeneeded = () => o.transaction.abort(); o.onerror = () => ok(null);
  o.onsuccess = () => { const r = o.result.transaction('dati').objectStore('dati').get('portafoglio'); r.onsuccess = () => { o.result.close(); ok(r.result || null) } } })"""
PICS = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] != "serve" else Path(tempfile.mkdtemp())


def control(q=""):
    return json.loads(urllib.request.urlopen(f"{BASE}/__control?{q}").read())


def open_page(b, w=1366, scheme="light", base=BASE, ctx=None):
    c = ctx or b.new_context(locale="it-IT", viewport={"width": w, "height": {1366: 860}.get(w, 844)}, color_scheme=scheme, has_touch=w < 900, accept_downloads=True, reduced_motion="reduce")
    pg = c.new_page()
    pg.outside, pg.errors = [], []
    if not ctx:
        for name, body in (("app", "export const initializeApp = c => c"), ("auth", FIREBASE)):
            c.route(f"**/firebase-{name}.js", lambda r, _, body=body: r.fulfill(body=body, content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}))
        c.route("https://cdn.plot.ly/**", lambda r: r.abort())
    pg.on("request", lambda r: r.url.startswith((base, "blob:", "data:")) or pg.outside.append(r.url))
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: "Content Security Policy" in m.text and pg.errors.append(m.text))
    pg.set_default_timeout(15000)
    pg.goto(base)
    return pg


def shot(pg, name):
    pg.wait_for_timeout(300)
    pg.screenshot(path=PICS / f"{name}.png")
    assert pg.evaluate("document.documentElement.scrollWidth") <= pg.viewport_size["width"], name + ": wider than the screen"


def enter(pg):
    pg.click("[data-w=guest]")
    pg.check("[name=privacy]")
    pg.check("[name=terms]")
    pg.click("#step-head .primary")
    pg.wait_for_selector("main", state="visible")
    pg.wait_for_selector("#dlg-welcome[open]")


def add_asset(pg, name):
    pg.evaluate("location.hash = 'movimenti'")
    pg.click("#a-new")
    pg.fill("#af-name", name)
    pg.select_option("#af-source", "manual")
    pg.fill("#af-mprice", "12")
    pg.click("#af-save")
    pg.wait_for_selector(f"#a-table >> text={name}")


def google_free(pg):
    bad = [u for u in pg.outside if not u.startswith("https://cdn.plot.ly/")]
    assert not bad and not pg.errors, (bad, pg.errors)


def check_first_page(b):
    for w in (1366, 390):
        for scheme in ("light", "dark"):
            pg, n = open_page(b, w, scheme), f"{'telefono' if w < 900 else 'computer'}-{'chiaro' if scheme == 'light' else 'scuro'}"
            pg.wait_for_selector("[data-w=guest]")
            shot(pg, "1-inizio-" + n)
            pg.click("[data-w=guest]")
            assert pg.evaluate("document.activeElement.className") == "says"
            shot(pg, "2-ospite-" + n)
            pg.click("#step-head .primary")
            assert not pg.is_visible("main") and pg.evaluate("[...document.querySelectorAll('#step-head input')].every(i => !i.checked)")
            for t in pg.query_selector_all("#step-head button, #step-head label, .gate .links a"):
                assert t.bounding_box()["height"] >= 44, t.inner_html()
            pg.check("[name=privacy]")
            pg.click("#step-head .primary")  # one box is not enough
            assert not pg.is_visible("main") and pg.evaluate(STORED) is None and pg.evaluate("localStorage.length") == 0
            pg.click("[data-back]")
            assert pg.evaluate("document.activeElement.dataset.w") == "guest"
            google_free(pg)
            pg.click("[data-w=google]")
            assert pg.locator("#lg-google").count() == 0
            shot(pg, "3-google-" + n)
            assert not pg.outside and pg.evaluate("localStorage.length") == 0
            pg.context.close()


def check_guest_day(b):
    control("reset=1&PER_GUEST=1000")
    pg = open_page(b)
    enter(pg)
    google_free(pg)
    shot(pg, "4-benvenuto")
    pg.click("#ob-demo")
    pg.wait_for_selector("#demo-bar:not([hidden])")
    for v in ("dashboard", "andamento", "analisi", "esposizione", "simulazioni", "movimenti"):
        pg.evaluate("v => { location.hash = v }", v)
        pg.wait_for_selector(f"#v-{v}.on:not(.wait)")
        pg.wait_for_timeout(900)
    pg.evaluate("location.hash = 'simulazioni'")
    with pg.expect_response("**/api/guest"):
        pg.click("#mc-go")
    pg.evaluate("location.hash = 'dashboard'")
    pg.evaluate("scrollTo(0, 0)")
    shot(pg, "5-riepilogo-ospite")
    assert not pg.is_visible("#guest-bar")
    pg.reload()
    pg.wait_for_selector("#demo-bar:not([hidden])")  # no question the second time, the sample is still there
    pg.click("#demo-end")
    pg.click("#dm-yes")
    pg.click("#dlg-welcome [data-skip] >> visible=true")
    add_asset(pg, "Titolo inventato")
    pg.fill("#tx-qty", "10")
    pg.fill("#tx-price", "11")
    pg.click("#tx-save")
    pg.wait_for_selector("#tx-table tbody tr")
    pg.reload()
    pg.wait_for_selector("#guest-bar:not([hidden])")
    shot(pg, "6-promemoria-backup")
    assert "120" in pg.inner_text("#h-value")
    with pg.expect_download() as d:
        pg.click("#guest-bar [data-save]")
    copy = json.loads(Path(d.value.path()).read_text(encoding="utf-8"))
    assert d.value.suggested_filename == "portafoglio-backup.json" and copy["assets"][0]["name"] == "Titolo inventato" and not pg.is_visible("#guest-bar")
    # a file of the broker, then the backup again
    pg.evaluate("location.hash = 'movimenti'")
    pg.set_input_files("#imp-files", {"name": "ordini.csv", "mimeType": "text/csv", "buffer": b"Titolo;Segno;Quantita eseguita;Prezzo medio;Data\nTitolo inventato;Acquisto;3;11,5;10/03/2026\n"})
    pg.click("#imp-go:not([disabled])")
    pg.wait_for_selector("#imp-out >> text=Importazione completata")
    assert len(pg.evaluate(STORED)["tables"]["transactions"]) == 2
    pg.set_input_files("#restore", {"name": "b.json", "mimeType": "application/json", "buffer": json.dumps(copy).encode()})
    pg.wait_for_timeout(1500)
    assert len(pg.evaluate(STORED)["tables"]["transactions"]) == 1
    # own window, by keyboard
    pg.focus("#tools-open")
    pg.keyboard.press("Enter")
    pg.click("#account")
    shot(pg, "7-i-tuoi-dati")
    google_free(pg)
    pg.click("#gu-wipe")
    pg.click("#gu-wipe")
    pg.wait_for_selector("[data-w=guest]")
    assert pg.evaluate("indexedDB.databases().then(d => d.length)") == 0 and pg.evaluate("localStorage.length + sessionStorage.length") == 0
    google_free(pg)
    assert control()["writes"] == [] and control()["asked"] == 0


def check_two_windows(b):
    one = open_page(b)
    enter(one)
    one.click("#dlg-welcome [data-skip] >> visible=true")
    two = open_page(b, ctx=one.context)
    two.wait_for_selector("main", state="visible")
    two.wait_for_timeout(600)
    for pg, name in ((one, "Dalla prima"), (two, "Dalla seconda")):
        pg.evaluate("location.hash = 'movimenti'")
        pg.click("#a-new")
        pg.fill("#af-name", name)
        pg.select_option("#af-source", "manual")
        pg.fill("#af-mprice", "12")
    one.evaluate("document.getElementById('af-save').click()")  # both at once
    two.evaluate("document.getElementById('af-save').click()")
    one.wait_for_timeout(2500)
    assert sorted(a["name"] for a in one.evaluate(STORED)["tables"]["assets"]) == ["Dalla prima", "Dalla seconda"]
    one.click("#tools-open")
    one.click("#account")
    one.click("#gu-wipe")
    one.click("#gu-wipe")
    one.wait_for_selector("[data-w=guest]")
    two.click("#refresh")
    two.wait_for_selector("[data-w=guest]")  # the other window does not bring the data back
    assert two.evaluate(STORED) is None


def check_errors_keep_the_data(b):
    control("reset=1")
    pg = open_page(b, 390)
    enter(pg)
    pg.click("#dlg-welcome [data-skip] >> visible=true")
    add_asset(pg, "Titolo inventato")
    before = pg.evaluate(STORED)
    pg.route("**/api/guest", lambda r: r.abort("internetdisconnected"))  # set_offline also stops the download of a file made in the page
    pg.click("#tools-open")
    with pg.expect_download():
        pg.click("#tools [data-dl='/api/export']")
    pg.fill("#tx-qty", "10")
    pg.fill("#tx-price", "11")
    pg.click("#tx-save")
    pg.wait_for_selector("#toast >> text=ancora in questo browser")
    pg.unroute("**/api/guest")
    pg.route("**/api/guest", lambda r: r.fulfill(status=500, body="boom"))
    pg.click("#tx-save")
    pg.wait_for_timeout(500)
    assert pg.evaluate(STORED)["tables"] == before["tables"]
    pg.unroute("**/api/guest")
    control("GUESTS_DAY=0")
    pg.click("#tx-save")
    pg.wait_for_selector("#quota >> text=ancora in questo browser")
    shot(pg, "8-limite-telefono")
    pg.reload()
    pg.wait_for_selector("#login-save button")
    shot(pg, "8-limite-avvio-telefono")
    with pg.expect_download():
        pg.click("#login-save [data-a]")
    control("GUESTS_DAY=4000")
    pg.click("#login-go")
    pg.wait_for_selector("main", state="visible")
    assert pg.evaluate(STORED)["tables"] == before["tables"]


def check_new_texts_ask_again(b):
    pg = open_page(b)
    enter(pg)
    pg.evaluate("localStorage.setItem('portafoglio.start.v1', JSON.stringify({...JSON.parse(localStorage.getItem('portafoglio.start.v1')), terms: '2000-01-01'}))")
    pg.reload()
    pg.wait_for_selector("#step-head >> text=I testi sono cambiati")
    assert not pg.is_visible("main")
    pg.check("[name=privacy]")
    pg.check("[name=terms]")
    pg.click("#step-head .primary")
    pg.wait_for_selector("main", state="visible")


def check_google(b):
    pg = open_page(b)
    pg.evaluate("localStorage.setItem('fakeuser', 'io@example.com')")  # signed in before the texts existed: asked once
    pg.reload()
    pg.click("[data-w=google]")
    assert not pg.outside
    pg.check("[name=privacy]")
    pg.check("[name=terms]")
    pg.wait_for_selector("main", state="visible")
    pg.reload()
    pg.wait_for_selector("main", state="visible")
    pg.wait_for_selector("#dlg-welcome[open]")
    pg.keyboard.press("Escape")
    pg.click("#tools-open")
    assert pg.inner_text("#account") == "Account"
    pg.click("#account")
    pg.click("#ac-out")
    pg.wait_for_selector("#lg-google")
    # somebody who was not invited
    pg.evaluate("window.who = 'zio@example.com'")
    pg.click("#lg-google")
    pg.wait_for_selector("text=Accesso non autorizzato")
    assert not pg.is_visible("main") and not pg.is_visible("#step-head")
    shot(pg, "9-non-invitato")
    assert pg.locator("summary", has_text="Elimina questo login").count() == 1
    pg.click("[data-guest]")
    pg.wait_for_selector("#step-head .primary")
    pg.click("#step-head .primary")
    pg.wait_for_selector("main", state="visible")
    assert pg.evaluate("localStorage.getItem('fakeuser')") is None and pg.evaluate(STORED)["tables"] == {}
    assert not pg.errors, pg.errors


def check_exit_is_at_hand(b):
    for w in (1366, 390):
        pg = open_page(b, w)
        enter(pg)
        pg.keyboard.press("Escape")
        add_asset(pg, "Titolo inventato")
        pg.click("#tools-open")
        shot(pg, f"10-esci-{w}")
        pg.click("[data-out]:visible")
        pg.wait_for_selector("text=Il tuo portafoglio è ancora in questo browser")
        assert not pg.is_visible("main")
        shot(pg, f"11-uscito-{w}")
        pg.click("[data-w=guest]")
        pg.wait_for_selector("main", state="visible")
        assert pg.evaluate(STORED)["tables"]["assets"][0]["name"] == "Titolo inventato"
        google_free(pg)
    pg = open_page(b)
    pg.evaluate("localStorage.setItem('fakeuser', 'io@example.com')")
    pg.click("[data-w=google]")
    pg.check("[name=privacy]")
    pg.check("[name=terms]")
    pg.wait_for_selector("main:not(.wait)", state="visible")
    pg.wait_for_timeout(500)
    pg.keyboard.press("Escape")  # the welcome, if this account has not closed it yet
    pg.click("#tools-open")
    assert pg.inner_text("#me-note") == "io@example.com" and pg.inner_text("#me-name") == "io"
    pg.click("#tools [data-out]")
    pg.wait_for_selector("#lg-google")
    assert pg.evaluate("localStorage.getItem('fakeuser')") is None and not pg.errors, pg.errors


def check_menu_is_personal(b):
    for w, scheme in ((1366, "light"), (390, "dark")):
        pg = open_page(b, w, scheme)
        enter(pg)
        pg.click("#ob-demo")
        pg.wait_for_selector("#dlg-welcome:not([open])", state="attached")
        pg.wait_for_selector("#me-sign path:nth-child(3):last-child", state="attached")  # one slice for each holding
        pg.click("#tools-open")
        assert pg.inner_text("#me-name") == "Ospite"
        shot(pg, f"14-menu-{w}")
        pg.focus("#me-color [value=giallo]")
        pg.keyboard.press("ArrowRight")
        assert pg.evaluate("document.documentElement.dataset.accent") == "menta" and pg.is_visible("#tools")
        pg.click("#custom")
        shot(pg, f"15-personalizza-{w}")
        pg.fill("#cz-name", "<b>Zoe</b> con un nome lunghissimo ")
        pg.press("#cz-name", "Tab")
        assert pg.text_content("#me-name").startswith("<b>Zoe</b>") and pg.text_content(".who").startswith("<b>Zoe</b>")  # text, never markup
        pg.select_option("[data-pref=sign]", "iniziale")
        pg.fill("#cz-name", "Zoe")
        pg.press("#cz-name", "Tab")
        pg.click("#cz-close")
        assert pg.text_content("#me-sign") == "Z"
        pg.click("#tools-open")
        shot(pg, f"16-menu-zoe-{w}")
        pg.reload()
        pg.wait_for_selector("#me-name:text-is('Zoe')", state="attached")
        google_free(pg)


def check_search_fills_the_form(b):
    pg = open_page(b)
    enter(pg)
    pg.keyboard.press("Escape")
    pg.evaluate("location.hash = 'movimenti'")
    pg.click("#a-new")
    pg.fill("#af-region", "Scritta da me")
    pg.fill("#af-search", "prova")
    pg.click("#af-resolve")
    pg.click("#af-cands [data-s=USA1]")
    pg.wait_for_selector("#af-auto:has-text('controllale')")
    assert [pg.input_value("#af-" + k) for k in ("name", "symbol", "cur", "area", "region", "ter")] == ["Fondo USA1", "USA1", "USD", "Emergenti", "Scritta da me", "0.2"]
    assert "Quotato in USD" in pg.inner_text("#af-fx")
    shot(pg, "17-titolo")
    pg.click("#af-cands [data-s='EUR1.MI']")
    pg.wait_for_selector("#af-auto:has-text('controllale')")
    assert pg.input_value("#af-name") == "Fondo EUR1.MI" and pg.inner_text("#af-fx") == ""
    pg.click("#af-save")
    pg.wait_for_selector("#a-table >> text=Fondo EUR1.MI")
    google_free(pg)


def search_nothing(pg, q):
    pg.evaluate("location.hash = 'movimenti'")
    pg.click("#a-new")
    pg.fill("#af-search", q)
    pg.click("#af-resolve")
    pg.wait_for_selector("#af-cands >> text=Nessun risultato per " + q)


def check_nothing_found_asks_the_admins(b):
    isin, go, out = "IE00BK5BQT80", "#af-ask-go button", "#af-ask-go [role=status]"
    for w, who in ((1366, "io@example.com"), (390, "due@example.com")):  # two people ask for the same title
        pg = open_page(b, w)
        pg.evaluate("who => localStorage.setItem('fakeuser', who)", who)
        pg.click("[data-w=google]")
        pg.check("[name=privacy]")
        pg.check("[name=terms]")
        pg.wait_for_selector("main:not(.wait)", state="visible")
        pg.wait_for_timeout(500)
        pg.keyboard.press("Escape")
        search_nothing(pg, "NULLA")  # a ticker: the ISIN is asked, and checked
        assert pg.input_value("#af-ask") == "" and not pg.is_visible("#af-report")
        shot(pg, f"18-nessun-risultato-{w}")
        pg.fill("#af-ask", isin[:-1] + "4")
        pg.press("#af-ask", "Enter")
        pg.wait_for_selector(out + ":has-text('ISIN non valido')")
        assert pg.is_visible("#dlg-asset") and control()["tickets"] == ([] if w > 900 else [isin])
        pg.fill("#af-ask", isin.lower())
        assert pg.inner_text(out) == "" and pg.input_value("#af-isin") == isin
        pg.fill("#af-ask", "")
        pg.fill("#af-isin", isin)  # the other way round
        assert pg.input_value("#af-ask") == isin
        pg.click(go)
        pg.wait_for_selector(out + (":has-text('Richiesta inviata')" if w > 900 else ":has-text('Già chiesto')"))
        shot(pg, f"19-richiesta-{w}")
        pg.fill("#af-search", isin)  # again, now by ISIN: already written in the field
        pg.click("#af-resolve")
        pg.wait_for_selector("#af-cands >> text=Nessun risultato per " + isin)
        assert pg.input_value("#af-ask") == isin
        pg.click(go)
        pg.wait_for_selector(out + ":has-text('Già chiesto')")
        assert control()["tickets"] == [isin] and not pg.errors, pg.errors
    control("solve=" + isin)
    pg.click("#af-resolve")
    pg.wait_for_selector(go + ":not([disabled])")
    pg.click(go)
    pg.click(go + ":has-text('Usa EUR1.MI')")
    pg.wait_for_selector("#af-auto:has-text('controllale')")
    assert [pg.input_value("#af-" + k) for k in ("symbol", "isin", "name")] == ["EUR1.MI", isin, "Fondo EUR1.MI"]
    pg.click("#af-save")
    pg.wait_for_selector("#a-table >> text=Fondo EUR1.MI")
    for w in (1366, 390):
        pg = open_page(b, w)
        enter(pg)
        pg.keyboard.press("Escape")
        search_nothing(pg, isin)
        assert "serve un account" in pg.inner_text("#af-cands") and "Manuale" in pg.inner_text("#af-cands")
        assert pg.locator("#dlg-asset [data-report]").count() == 0
        shot(pg, f"20-nessun-risultato-ospite-{w}")
        google_free(pg)


def check_chart_forms_overview(b):
    forms = {"dashboard": {"ribbon": ("striscia .rib", "barre .rib-bars", "torta .rib-pie path", "mappa .blocks"), "al-area": ("barre .r", "torta .pie path", "tabella td"),
                           "al-region": ("barre .r", "torta .pie path", "mappa .blocks > div", "tabella td"), "al-class": ("barre .r", "torta .pie path", "tabella td")},
             "andamento": {"p-value": ("linee", "area", "colonne"), "p-ret": ("linee", "area"), "p-dd": ("area", "colonne"), "p-heat-plot": ("tabella", "colonne"), "p-years-plot": ("tabella", "colonne")},
             "esposizione": {"x-shape": ("tabella", "torta .pie path", "mappa .blocks > div")}}
    for w, scheme in ((1366, "light"), (390, "dark")):
        pg = open_page(b, w, scheme)
        enter(pg)
        pg.click("#ob-demo")
        pg.wait_for_selector("#dlg-welcome:not([open])", state="attached")
        pg.wait_for_selector("#ribbon .rib")
        for view, charts in forms.items():
            pg.evaluate(f"location.hash = '{view}'")
            pg.wait_for_selector(f"[data-forms={list(charts)[-1]}]", state="attached")
            for x in pg.query_selector_all(f"#v-{view} .top > button[aria-expanded=false]"):
                x.click()
            for hidden in (False, True):
                if hidden:
                    pg.click("#hide")
                    pg.wait_for_selector({"dashboard": "#h-value", "andamento": "#p-kpis", "esposizione": "#x-title"}[view] + ":has-text('•••')")  # drawn again
                for chart, names in charts.items():
                    for name in names:  # the last one stays chosen
                        name, _, inside = name.partition(" ")
                        button = pg.locator(f"[data-forms={chart}] [data-f={name}]")
                        button.click()
                        assert button.get_attribute("aria-pressed") == "true" and pg.locator(f"[data-forms={chart}] [aria-pressed=true]").count() == 1
                        assert w > 900 or button.bounding_box()["height"] >= 44
                        if inside:
                            pg.wait_for_selector(f"#{chart} {inside}")
                        if view != "andamento":  # numbers and tooltips: percentages only, once hidden
                            html = pg.inner_html("#" + chart) + (pg.inner_html("#x-table") if chart == "x-shape" else "")
                            assert not hidden or not re.search(r"\d €|\d\.\d{3},", html), (chart, name)
                            assert name != "tabella" or not hidden or "•••" in html
                        if chart == "ribbon":  # a region tells its distance from the plan in every form
                            for r in pg.locator("#ribbon button").all():
                                r.click()
                                r = pg.locator("#ribbon button[aria-pressed=true]")
                                assert r.count() == 1 and pg.inner_text("#ribbon p").startswith(r.get_attribute("aria-label")) and r.evaluate("e => e === document.activeElement")
                        if chart in ("p-heat-plot", "p-years-plot"):
                            assert pg.is_visible("#" + chart) == (name == "colonne") != pg.is_visible("#" + chart[:-5])
                shot(pg, f"18-grafici-{view}-{'nascosti-' if hidden else ''}{w}")
            pg.click("#hide")
        pg.evaluate("location.hash = 'dashboard'")
        pg.reload()
        pg.wait_for_selector("#ribbon .blocks")
        assert pg.locator("#al-region td").count() and pg.get_attribute("[data-forms=ribbon] [data-f=mappa]", "aria-pressed") == "true"
        pg.click("[data-forms=ribbon] [data-f=striscia]")
        assert pg.evaluate("!('ribbon' in JSON.parse(localStorage['portafoglio.prefs.v1']).forms)")
        google_free(pg)
        pg.context.close()


def check_phone_and_own_history(b):
    pg = open_page(b, 390)
    enter(pg)
    pg.click("#ob-demo")
    pg.wait_for_selector("#ribbon .rib")
    pg.evaluate("location.hash = 'movimenti'")
    pg.wait_for_selector("#tx-table tbody tr")
    row = pg.locator("#tx-table tbody tr").first.bounding_box()
    for x in pg.locator("#tx-table tbody tr").first.locator("button").all():  # inside the screen, not behind a scroll
        assert x.bounding_box()["x"] + x.bounding_box()["width"] <= row["x"] + row["width"] + 1
    assert row["height"] < 110 and pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pg.click("#a-new")
    assert pg.is_visible("#af-save") and pg.locator("#af-save").bounding_box()["y"] < pg.viewport_size["height"]
    pg.keyboard.press("Escape")
    pg.evaluate("location.hash = 'analisi'")
    pg.wait_for_selector("#v-analisi:not(.wait)")
    pg.select_option("#v-analisi [data-past]", "own")
    pg.wait_for_selector("#b-warn >> text=senza sostituti")
    assert pg.input_value("#v-simulazioni [data-past]") == "own"
    pg.reload()
    pg.wait_for_selector("#v-analisi.on[aria-busy=false]")  # the choice comes back with the code of the page
    assert pg.input_value("#v-analisi [data-past]") == "own"
    pg.context.close()


def check_waiting_shows_the_logo(b):
    control("reset=1")  # the checks before this one used up the visits of a minute
    logo = "s => { const c = getComputedStyle(document.querySelector(s), '::after'); return c.content !== 'none' && c.backgroundImage }"
    for w in (1366, 390):
        pg = open_page(b, w, "light" if w > 900 else "dark")
        enter(pg)
        pg.keyboard.press("Escape")
        pg.emulate_media(reduced_motion="no-preference")
        add_asset(pg, "Titolo inventato")
        held, hold = [], [True]  # answers wait until the picture is taken

        def let_go():
            hold[0] = False
            while held:
                held.pop().continue_()
        pg.route("**/api/guest", lambda r: held.append(r) if hold[0] else r.continue_())
        pg.evaluate("location.hash = 'andamento'")
        pg.wait_for_selector("#v-andamento.wait")
        assert "loader.svg" in pg.evaluate(logo, "#v-andamento")
        pg.emulate_media(reduced_motion="reduce")
        assert "icon.svg" in pg.evaluate(logo, "#v-andamento")
        pg.emulate_media(reduced_motion="no-preference")
        pg.wait_for_timeout(700)
        shot(pg, f"12-attesa-{w}")
        let_go()
        pg.wait_for_selector("#v-andamento:not(.wait)")
        hold[0] = True
        pg.reload()
        pg.wait_for_selector("main.wait")
        pg.wait_for_timeout(300)
        shot(pg, f"13-avvio-{w}")
        let_go()
        pg.wait_for_selector("main:not(.wait)")
        assert not pg.errors, pg.errors


def check_chart_forms_analysis(b):
    forms = {"analisi": {"b-growth": "linee barre", "t-plot": "linee barre", "b-dd": "linee area", "b-years": "colonne tabella punti", "r-plot": "linee colonne", "r-grid": "mappa area", "b-corr": "mappa tabella"},
             "simulazioni": {"lab-plot": "linee colonne area", "mc-fan": "area tabella", "mc-hist": "colonne linee", "fr-w": "tabella barre area"}}
    # a Plotly that only remembers what it was asked to draw; the real one needs the network
    fake = """window.Plotly = {register() {}, react(el, data, layout) { el.last = {data, layout}; el.on = () => {}; el.innerHTML = '<svg></svg>'; el._fullLayout = {_size: {w: 300, h: 300}, width: el.clientWidth, height: el.clientHeight} },
      relayout() {}, purge(el) { delete el._fullLayout }, Plots: {resize() {}}}"""
    seen = """id => { const c = document.getElementById(id).closest('.card'), all = [...c.querySelectorAll('.plot, [data-instead], #fr-w')].filter(e => !e.hidden && e.innerHTML);
      return {n: all.length, text: c.textContent, plot: all.filter(e => e.matches('.plot')).map(e => ({traces: e.last.data.length, hover: e.last.data.map(d => d.hovertemplate || '').join(), x: e.last.layout.xaxis?.showticklabels, y: e.last.layout.yaxis?.showticklabels}))[0] || null} }"""
    for w in (1366, 390):
        control("reset=1&PER_GUEST=1000")
        pg = open_page(b, w, "light" if w > 900 else "dark")
        pg.route("https://cdn.plot.ly/**", lambda r: r.fulfill(body=fake, content_type="text/javascript", headers={"Access-Control-Allow-Origin": "*"}))
        pg.add_init_script("Object.defineProperty(HTMLScriptElement.prototype, 'integrity', {set() {}})")
        pg.reload()
        enter(pg)
        pg.click("#ob-demo")
        pg.wait_for_selector("#demo-bar:not([hidden])")
        pg.evaluate("""() => { const k = 'portafoglio.prefs.v1', p = JSON.parse(localStorage.getItem(k) || '{}');
          p.ctl = {...p.ctl, 'b-init': 20000, 'more:analisi/rolling': true, 'more:analisi/grid': true, 'more:analisi/corr': true}; localStorage.setItem(k, JSON.stringify(p)) }""")
        pg.reload()
        for hidden in (False, True):
            asked = []
            for v, charts in forms.items():
                pg.evaluate("v => { location.hash = v }", v)
                pg.wait_for_selector(f"[data-forms={list(charts)[0]}]")
                if v == "simulazioni":
                    pg.wait_for_selector("[data-forms=mc-hist]")
                    pg.click("#fr-go")
                    pg.wait_for_selector("#fr-out:not([hidden]):not(.wait)")
                else:
                    pg.wait_for_selector("[data-forms=b-corr]")
                pg.wait_for_selector(f"#v-{v}:not(.wait)")
                pg.wait_for_load_state("networkidle")
                if hidden:  # the last choice of the first round is still there, after the reload
                    for i, names in charts.items():
                        assert pg.get_attribute(f"[data-forms={i}] [aria-pressed=true]", "data-f") == names.split()[-1], i
                pg.on("request", lambda r: "/api/" in r.url and asked.append(r.url))
                before = len(asked)
                for i, names in charts.items():
                    for f in names.split():
                        pg.focus(f"[data-forms={i}] [data-f={f}]")
                        pg.keyboard.press("Enter")
                        got = pg.evaluate(seen, i)
                        assert got["n"] == 1 and (not got["plot"] or got["plot"]["traces"]), (i, f, got)
                        assert pg.evaluate("document.activeElement.dataset.f") == f
                        if hidden and i in ("b-growth", "t-plot", "mc-fan", "mc-hist"):
                            assert not re.search(r"\d\.\d{3}(,\d+)? ?€", got["text"]), (i, f, got["text"])
                            assert not got["plot"] or (":,.0f" not in got["plot"]["hover"] and got["plot"]["x" if i == "mc-hist" else "y"] is False), (i, f, got)
                    if w < 900:
                        assert pg.locator(f"[data-forms={i}] button").first.bounding_box()["height"] >= 44
                    pg.locator(f"[data-forms={i}]").scroll_into_view_if_needed()
                assert len(asked) == before, asked
                shot(pg, f"18-grafici-{v}-{w}-{'nascosti' if hidden else 'visibili'}")
            if not hidden:
                pg.click("#hide")
                pg.reload()
        assert not pg.errors, pg.errors
        pg.context.close()


def check_back_and_untick(b):
    pg = open_page(b)
    pg.click("[data-w=google]")
    pg.check("[name=privacy]")
    pg.check("[name=terms]")
    pg.wait_for_selector("#lg-google")
    pg.uncheck("[name=terms]")
    assert not pg.is_visible("#lg-google") and "terms" not in pg.evaluate("localStorage.getItem('portafoglio.start.v1')")
    pg.check("[name=terms]")
    pg.wait_for_selector("#lg-google")
    pg.click("[data-back]")
    pg.click("[data-w=google]")
    pg.wait_for_selector("#lg-google")
    pg.reload()
    pg.wait_for_selector("#lg-google")
    assert pg.locator("[name=terms]").count() == 0


def check_without_controller(b):
    pg = open_page(b, base=OFF)
    pg.wait_for_selector("[name=privacy]")
    assert pg.locator("[data-w=guest]").count() == 0 and pg.locator("[data-back]").count() == 0 and not pg.outside


def check_texts(b):
    control("reset=1")  # the checks before this one used up the visits of a minute
    for w in (1366, 390):
        for scheme in ("light", "dark"):
            pg = open_page(b, w, scheme)
            for path, name in (("/informazioni", "informativa"), ("/condizioni", "condizioni")):
                assert pg.goto(BASE + path).status == 200 and pg.locator(".about h1").count() == 1
                n = f"{name}-{'telefono' if w < 900 else 'computer'}-{'chiaro' if scheme == 'light' else 'scuro'}"
                shot(pg, n)
                pg.screenshot(path=PICS / f"{n}-intera.png", full_page=True)
            assert not pg.outside and not pg.errors
            pg.context.close()


def run(python):
    from playwright.sync_api import sync_playwright
    PICS.mkdir(parents=True, exist_ok=True)
    servers = []
    for port in (PORT, PORT + 1):
        tmp = tempfile.mkdtemp()
        env = {**os.environ, "PORTFOLIO_DB": f"{tmp}/p.db", "PRICE_CACHE_DB": f"{tmp}/c.db", "FIREBASE_PROJECT_ID": "demo", "FIREBASE_API_KEY": "x", "DATA_KEY": "A" * 43 + "=",
               "PRIVACY_NAME": "Nome Inventato" if port == PORT else "", "PRIVACY_EMAIL": "titolare@example.com"}
        servers.append(subprocess.Popen([python, __file__, "serve", str(port)], cwd=ROOT, env=env))
    try:
        for base in (BASE, OFF):
            for _ in range(150):
                try:
                    urllib.request.urlopen(base + "/healthz")
                    break
                except OSError:
                    time.sleep(.2)
        with sync_playwright() as p:
            b = p.chromium.launch()
            for name, test in list(globals().items()):
                if name.startswith("check_") and (len(sys.argv) < 4 or re.search(sys.argv[3], name)):
                    t0 = time.time()
                    control("reset")  # the requests of the check before must not use up the limits
                    test(b)
                    for c in b.contexts:
                        c.close()
                    print("ok", name, round(time.time() - t0, 1), "s", flush=True)
            b.close()
    finally:
        for s in servers:
            s.terminate()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(int(sys.argv[2]))
    else:
        run(sys.argv[1] if len(sys.argv) > 1 else sys.executable)
