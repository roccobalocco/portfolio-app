"""Language of each visitor, and the build that writes one site per language."""
import ast
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pandas as pd
import pytest
from fastapi import HTTPException
from starlette.testclient import TestClient

from app import analytics, cloud, countries, db, demo, exposure, insights, lang, main, prices
from test_cloud import env  # noqa: F401 (fixture)
from test_guest import Browser, web  # noqa: F401
from test_import import cl  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
PAGES = {"/": "index.html", "/informazioni": "informazioni.html", "/condizioni": "condizioni.html"}


@pytest.fixture
def four(monkeypatch):
    monkeypatch.setattr(lang, "LANGS", ("it", "de", "en", "es"))


# ------------------------------------------------------------------ choice
@pytest.mark.parametrize("header, want", [
    ("de-AT,de;q=0.9,en;q=0.8", "de"), ("fr-FR,es;q=0.5,en;q=0.4", "es"), ("en;q=0.5,it;q=0.9", "it"),
    ("fr", "en"), ("", "en"), (None, "en"), ("*", "en"), ("de;q=0,es", "es"), ("ES-mx", "es"), ("de;q=x,;;", "en"),
    ("de ; q=0.3 , es; q=0.4", "es"), ("es,de", "es"), ("den,it;q=0.1", "it")])
def test_pick(four, header, want):
    assert lang.pick(header) == want


def test_italian_until_english_exists(monkeypatch):
    monkeypatch.setattr(lang, "LANGS", ("it",))
    assert lang.pick("fr") == lang.pick("en") == lang.pick(None) == "it"


def test_words(monkeypatch):
    monkeypatch.setattr(lang, "WORDS", {"en": {"Riga {0} di {1}": "{1} rows, this is {0}"}})
    assert lang.T("Riga {0} di {1}", 2, "{0}") == "Riga 2 di {0}"
    token = lang.current.set("en")
    try:
        assert lang.T("Riga {0} di {1}", 2, "{0}") == "{0} rows, this is 2"
        assert lang.T("Manca {0} {1}", 1) == "Manca 1 {1}"
    finally:
        lang.current.reset(token)


def test_only_two_small_letters_are_a_language(tmp_path):
    for name in ("de", "it", "EN", "e1", "labels"):
        (tmp_path / f"{name}.json").write_text("{}", "utf-8")
    assert list(lang.read(tmp_path)) == ["de"] and lang.read(tmp_path / "none") == {}


# ------------------------------------------------------------------ labels: values stored in Italian, translated only where they are shown
def test_every_stored_label_is_translated():
    html = (ROOT / "web/index.html").read_text("utf-8")
    fields = "".join(re.search(f'id="af-{k}">(.*?)</select>', html)[1] for k in ("class", "area"))
    names = {x for c in countries.COUNTRIES.values() for x in c.values()} | {*exposure.SECTORS, exposure.NO_SECTOR, *exposure.NO_COMPANY.values()} \
        | {x for _, found in prices.FUND_WORDS for x in found} | set(prices.TYPES.values()) - {"ETF"} | {"Altro", "Criptovalute", "Stati Uniti", "Obbligazione"} \
        | {x[0] for x in analytics.SCENARIOS} | {a[k] for a in demo.DATA["assets"] for k in ("asset_class", "area", "region")} | set(re.findall('value="(.*?)"', fields)) \
        | {"n/d", "Attuale", "Attuale senza obbligazioni", "Laboratorio"} | {"importato dal broker", "Esempio", "Incasso netto", "Saldo iniziale (calcolato)", "Rettifica da estratto (calcolata)"}
    labels = json.loads((ROOT / "app/words/labels.json").read_text("utf-8"))
    assert names - set(labels) == set() and len(labels) == len(set(labels))
    assert [(code, x) for code, words in lang.WORDS.items() for x in labels if not words.get(x)] == []


# ------------------------------------------------------------------ pages
@pytest.mark.parametrize("path", PAGES)
@pytest.mark.parametrize("code", lang.LANGS)
def test_page_follows_browser(path, code):
    cl = TestClient(main.app, base_url="http://localhost")
    r = cl.get(path, headers={"Accept-Language": code})
    assert r.status_code == 200 and f'<html lang="{code}">' in r.text and "set-cookie" not in r.headers
    again = cl.get(path, headers={"Accept-Language": code, "If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    for x in (r, again):
        assert sorted(x.headers["vary"].split(", ")) == ["Accept-Encoding", "Accept-Language"]


RULES = ("Le regole restano quelle italiane in ogni lingua: imposte (26%, 12,5% sui titoli di Stato), formati dei file dei broker e fonti dei prezzi. "
         "Se paghi le tasse in un altro Paese, le stime al netto non valgono per te.")
TRANSLATION = "Questa è una traduzione: vale il testo italiano."


def said(code, text, *args):
    token = lang.current.set(code)
    try:
        s = lang.T(text, *args)
    finally:
        lang.current.reset(token)
    known = code == "it" or text in lang.WORDS[code]
    assert known, f"{code}: {text}"
    return s


@pytest.mark.parametrize("code", lang.LANGS)
def test_rules_are_italian_in_every_language(code):
    cl = TestClient(main.app, base_url="http://localhost")
    pages = {path: cl.get(path, headers={"Accept-Language": code}).text for path in PAGES}
    notice = said(code, RULES)
    assert f'id="kpis"></dl>\n  <p class="note" id="rules">{notice}</p>' in pages["/"]  # under the estimated net and taxes
    for path in ("/informazioni", "/condizioni"):
        assert f"<p>{notice}</p>" in pages[path]
        opening = pages[path].split("<section>")[0]
        assert f'<p class="note translated">{said(code, TRANSLATION)}</p>' in opening
        if code == "en":
            assert "This is a translation: the Italian text prevails." in opening
    assert said(code, "La lingua del tuo browser serve solo a scegliere la lingua dell'app. Se accedi con un account la passiamo anche a Google, per la finestra di accesso e le email. Non la salviamo: solo i nomi del portafoglio di esempio restano nella lingua in cui lo carichi.") in pages["/informazioni"]


@pytest.mark.parametrize("controller", [("", ""), ("Pinco", "pinco@example.com")])
@pytest.mark.parametrize("path", PAGES)
def test_each_language_has_its_own_etag(env, four, monkeypatch, tmp_path, path, controller):  # noqa: F811
    for code in ("it", "en"):
        (tmp_path / code).mkdir()
        for name in PAGES.values():
            (tmp_path / code / name).write_text(f'<html lang="{code}"><!-- titolare --><!-- /titolare -->', "utf-8")
            os.utime(tmp_path / code / name, (1e9, 1e9))  # same size and time: the language alone tells them apart
    monkeypatch.setattr(main, "STATIC", str(tmp_path))
    monkeypatch.setattr(cloud, "CONTROLLER", controller)
    cl, _ = env
    first = cl.get(path, headers={"Accept-Language": "it"}).headers
    tag = first["etag"]
    other = cl.get(path, headers={"Accept-Language": "fr", "If-None-Match": tag})
    assert other.status_code == 200 and '<html lang="en"' in other.text
    for known in (tag, f"W/{tag}", f'"x", W/{tag}'):
        assert cl.get(path, headers={"Accept-Language": "it", "If-None-Match": known}).status_code == 304
    if "last-modified" in first:  # a date says nothing about the language
        assert cl.get(path, headers={"Accept-Language": "en", "If-Modified-Since": first["last-modified"]}).status_code == 200


def test_messages_follow_the_request(env, four, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lang, "WORDS", {"en": {"Troppe": "Too many"}, "es": {"Troppe": "Demasiadas"}})
    cl, _ = env
    monkeypatch.setattr(cloud, "guests_allowed", lambda: lang.T("Troppe"))  # called by a sync endpoint, in another thread
    said = {code: cl.get("/api/config", headers={"Accept-Language": code}).json()["guest"] for code in ("en", "it", "es")}
    assert said == {"en": "Too many", "it": "Troppe", "es": "Demasiadas"}

    def full(addr):
        raise HTTPException(429, lang.T("Troppe"))
    monkeypatch.setattr(cloud, "limit_address", full)  # called by the middleware
    r = cl.get("/", headers={"Accept-Language": "es"})
    assert r.status_code == 429 and r.json()["detail"] == "Demasiadas" and "Accept-Language" in r.headers["vary"]


# ------------------------------------------------------------------ texts of the server
def _calls():
    for f in sorted((ROOT / "app").glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Call):
                yield f"{f.name}:{n.lineno}", getattr(n.func, "id", getattr(n.func, "attr", "")), n.args


def _holes(text):
    return set(re.findall(r"\{\d+\}", text))


def test_every_server_text_is_translated():
    bad, n = [], 0
    for at, name, args in _calls():
        if name in ("HTTPException", "ReadError", "Bad", "LedgerError") and any(isinstance(x, ast.Constant) and re.search("[a-z]", str(x.value)) for a in args for x in [a, *getattr(a, "values", [])]):
            bad.append(f"{at} not in T()")
        if name != "T":
            continue
        n += 1
        text = args[0].value if args and isinstance(args[0], ast.Constant) else None
        if not isinstance(text, str) or _holes(text) != {f"{{{i}}}" for i in range(len(args) - 1)}:
            bad.append(f"{at} wants one literal text and a value for each hole")
            continue
        bad += [f"{at} {code}: {text}" for code, words in lang.WORDS.items() if not words.get(text) or _holes(words[text]) != _holes(text)]
    assert n > 100 and not bad, "\n".join(bad)


def test_two_languages_at_once(web, monkeypatch):  # noqa: F811
    """The same wrong calls, also through the door of the guests and from a calculation in another thread."""
    texts = {"titolo inesistente": "no such security", "Nessuna modifica: {0}": "Nothing changed: {0}", "un simbolo contiene caratteri non ammessi": "bad symbol",
             "Calcolo non possibile. {0}": "Cannot calculate. {0}", "Questa funzione richiede un account": "Needs an account"}
    monkeypatch.setattr(lang, "LANGS", ("it", "en"))
    monkeypatch.setattr(lang, "WORDS", {"en": texts})
    monkeypatch.setattr(cloud, "PER_GUEST", 1000)
    wrong, gate = [], threading.Barrier(4)

    def one(i):
        code = ("it", "en")[i % 2]
        b = Browser(address=f"198.51.100.{i}")
        b.cl.headers["Accept-Language"] = code
        gate.wait()
        for _ in range(5):
            for r, text in ((b.post("/api/transactions", json={"asset_id": 9, "date": "2026-01-02", "kind": "BUY", "quantity": 1, "price": 1}), "titolo inesistente"),
                            (b.post("/api/assets", json={"name": "x", "symbol": "a b"}), "Nessuna modifica: {0}"), (b.get("/api/me"), "Questa funzione richiede un account"),
                            (b.post("/api/frontier", json={"components": [{"chain": [], "weight": 1, "label": "x"}]}), "Calcolo non possibile. {0}")):
                want = texts[text] if code == "en" else text
                if not r.json()["detail"].startswith(want.split("{")[0]):
                    wrong.append((code, r.text))
    ts = [threading.Thread(target=one, args=(i,)) for i in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert not wrong


@pytest.mark.parametrize("word", ["fino al", "until", "bis", "hasta", "FINO AL", "bis zum", "hasta el"])
@pytest.mark.parametrize("day", ["15/06/2029", "15.06.2029", "15-6-2029"])
def test_coupon_steps(word, day):
    assert insights.coupon_steps(f"2 {word} {day}; 3") == insights.coupon_steps("2 fino al 15/06/2029; 3") != []


def in_language(code, f):
    return dict(zip(lang.LANGS, lang.each(f)))[code]


def test_percentages_and_names_in_the_language(monkeypatch):
    assert lang.each(lambda: lang.percent(.754)) == ["75\u00a0%" if x in ("de", "es") else "75%" for x in lang.LANGS]
    assert in_language("de", lambda: lang.percent(.4, 1)) == "40,0\u00a0%" and in_language("en", lambda: lang.percent(.4, 1)) == "40.0%"
    assert in_language("en", lambda: [lang.label(x) for x in ("Europa", "Mio", "Pesi uguali")]) == ["Europe", "Mio", "Pesi uguali"]
    assert in_language("en", lambda: [lang.portfolio(x) for x in ("Attuale", "Attuale senza obbligazioni", "Laboratorio", "Pesi uguali", "Europa", "Attuale 2")]) == \
        ["Current", "Current without bonds", "Lab", "Equal weights", "Europa", "Attuale 2"]
    monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: pd.DataFrame(columns=syms, dtype=float))
    port = lambda n: {"name": n, "components": [{"chain": ["A"], "weight": 1, "label": "Europa"}]}
    error = in_language("en", lambda: analytics.backtest([port("Attuale"), port("Europa")])["error"])
    assert "Current, Europa." in error and "Attuale" not in error and "«Europa»" in error.replace("“", "«").replace("”", "»")
    texts = [lang.WORDS[c][args[0].value] for _, name, args in _calls() if name == "T" and isinstance(args[0], ast.Constant) for c in ("de", "es")]
    assert len(texts) > 100 and not [x for x in texts if re.search(r"[\d}] ?%", x)]


def test_strategy_names_reserved_in_every_language(cl):  # noqa: F811
    put = lambda *names: cl.put("/api/strategies", json=[{"name": n, "targets": {"Europa": 100}} for n in names])
    for name in ("Attuale", "current", "Lab", "Labor", "Aktuell ohne Anleihen", "Actual"):
        assert put(name).status_code == 400, name
    with_old = json.dumps([{"name": "Current", "targets": {"Europa": 100}}])
    c = db.open_local()
    c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES ('strategies',?)", (with_old,))
    c.commit()
    c.close()
    assert put("Current", "Nuova").status_code == 200 and put("Current").status_code == 200  # saved before: still there
    assert put("Current", "current").status_code == 400 and put("Current", "Lab").status_code == 400
    assert put("Altra").status_code == 200 and put("Current").status_code == 400


def test_sample_in_the_language_of_who_loads_it(cl, monkeypatch):  # noqa: F811
    monkeypatch.setattr(lang, "LANGS", ("it", "en"))
    monkeypatch.setattr(lang, "WORDS", {"en": {"{0} (esempio)": "{0} (sample)", "Esempio 60/20/20": "Sample 60/20/20"}})
    en = {"Accept-Language": "en"}
    assert cl.post("/api/demo", headers=en).status_code == 200
    assert [a["name"].endswith("ETF (sample)") or a["name"].endswith("1C (sample)") or a["name"].endswith("1D (sample)") for a in cl.get("/api/assets").json()] == [True] * 3
    assert [s["name"] for s in cl.get("/api/settings").json()["strategies"]] == ["Sample 60/20/20"]
    assert {t["note"] for t in cl.get("/api/transactions").json()} == {"Esempio"}
    assert cl.delete("/api/demo").status_code == 200  # by somebody who reads Italian
    assert cl.get("/api/settings").json()["strategies"] == []
    cl.post("/api/demo")
    assert {a["name"] for a in cl.get("/api/assets").json()} == {a["name"] for a in demo.DATA["assets"]}


# ------------------------------------------------------------------ build: build.mjs on a tiny site of its own
HEAD = '<!DOCTYPE html>\n<html lang="it">\n<script src="{{head.ts}}"></script>\n<!-- preload -->\n<script src="{{main.ts}}"></script>\n'


@pytest.fixture
def site(tmp_path):
    if not shutil.which("node") or not (ROOT / "node_modules/esbuild").exists():
        pytest.skip("needs node and npm ci")

    def build(main_ts, page="", **words):
        files = {"web/src/main.ts": "import {LANG, LOCALE, t} from './lib/lang';\n" + main_ts, "web/src/head.ts": "", "web/style.css": "", "web/versions.json": '{"terms": "2026-12-24"}',
                 "web/src/lib/lang.ts": (ROOT / "web/src/lib/lang.ts").read_text("utf-8"), **{"web/" + p: HEAD + page for p in PAGES.values()},
                 **{f"app/words/{k}.json": json.dumps(w) for k, w in words.items()}}
        for name, text in files.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(text, "utf-8")
        return subprocess.run(["node", ROOT / "build.mjs"], cwd=tmp_path, capture_output=True, encoding="utf-8")

    def read(code):
        """(the page, what its script prints)"""
        page = (tmp_path / f"static/{code}/index.html").read_text("utf-8")
        script = tmp_path / re.search(r'/(static/dist/main-[^"]+)', page)[1]
        return page.split("</script>\n")[-1], subprocess.run(["node", script], capture_output=True, encoding="utf-8", check=True).stdout.splitlines()
    return build, read


def test_build_translates_scripts(site):
    build, read = site
    r = build(r"""const n = Number('3'), set = (s: string) => s, o = {t: (s: string) => s};
console.log(t('L\'app "vede" {0} di {1}', n, 'A\\B{0}')); console.log(`<b>${t('Ciao')} ${n > 2 ? `${t('Uno {0}', t('Ciao'))}` : ''}</b>`);
console.log(t(
  'Ciao'), set('Ciao'), o.t(set('Ciao')), LANG, LOCALE);""",
              en={'L\'app "vede" {0} di {1}': 'Of {1}, the app\'s "eye" \\ sees `${0}`', "Ciao": "Hi\n</script>", "Uno {0}": "One {0}"})
    assert r.returncode == 0, r.stderr
    assert read("it")[1] == ['L\'app "vede" 3 di A\\B{0}', "<b>Ciao Uno Ciao</b>", "Ciao Ciao Ciao it it-IT"]
    assert read("en")[1] == ['Of A\\B{0}, the app\'s "eye" \\ sees `$3`', "<b>Hi", "</script> One Hi", "</script></b>", "Hi", "</script> Ciao Ciao en en-GB"]


def test_build_translates_pages(site):
    build, read = site
    page = '<p>{{t Prima <b>riga</b>\n  e seconda}}</p><p>{{t Versione del {{date terms}}.}}</p><a title="{{t Di\' "no" & basta}}">x</a>'
    r = build("", page, en={"Prima <b>riga</b> e seconda": "First <b>line</b> isn't \"last\"", "Versione del {{date terms}}.": "{{date terms}} version.", "Di' \"no\" & basta": "Say \"no\" &amp; <go>"})
    assert r.returncode == 0, r.stderr
    day = '<time datetime="2026-12-24">'
    assert read("it")[0] == f'<p>Prima <b>riga</b>\n  e seconda</p><p>Versione del {day}24 dicembre 2026</time>.</p><a title="Di&#39; &quot;no&quot; &amp; basta">x</a>'
    assert read("en")[0] == f'<p>First <b>line</b> isn\'t "last"</p><p>{day}24 December 2026</time> version.</p><a title="Say &quot;no&quot; &amp; &lt;go&gt;">x</a>'


def test_build_escapes_after_a_raw_bracket(site):
    build, read = site
    r = build("", """<a data-x="a > b" title="{{t Di' "no"}}" data-y='>"' aria-label="{{t Ciao}}">{{t L'<b>app</b>}}</a>""", en={"Di' \"no\"": 'Say "no"', "Ciao": 'A "b"', "L'<b>app</b>": 'The "<b>app</b>"'})
    assert r.returncode == 0, r.stderr
    assert read("en")[0] == """<a data-x="a > b" title="Say &quot;no&quot;" data-y='>"' aria-label="A &quot;b&quot;">The "<b>app</b>"</a>"""


def test_build_knows_the_languages_from_the_files(site, tmp_path):
    old = ["static/fr", "static/fonts", "static/e1"]
    for d in old:
        (tmp_path / d).mkdir(parents=True)
        (tmp_path / d / "x").write_text("x", "utf-8")
    (tmp_path / "static/xx").write_text("a file", "utf-8")
    r = site[0]("t('Uno');", en={"Uno": "One"}, it={"Uno": "no"}, labels=[], e1={})
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in (tmp_path / "static").iterdir()) == ["dist", "e1", "en", "fonts", "it", "xx"]


def test_build_embeds_the_labels_of_one_language(site):
    build, read = site
    code = """import {label, stored} from './lib/lang';
console.log(['Fondo', 'Mio', 'constructor'].map(label).join()); console.log(JSON.stringify([stored(' fund', ''), stored('Mine ', ''), stored('Bonds', ''), stored('Bonds', 'Obbligazionario'), stored('Fund', 'Fund'), stored('Fund ', '', ['Fund'])]));"""
    words = {"Fondo": "Fund", "Obbligazioni": "Bonds", "Obbligazionario": "Bonds"}
    r = build(code, en=words, labels=[*words])
    assert r.returncode == 0, r.stderr
    assert read("en")[1] == ["Fund,Mio,constructor", '["Fondo","Mine ","Obbligazioni","Obbligazionario","Fund","Fund"]']
    assert read("it")[1] == ["Fondo,Mio,constructor", '[" fund","Mine ","Bonds","Bonds","Fund","Fund"]']
    r = build(code, en={"Fondo": "Fund"}, labels=["Fondo", "Africa"])
    assert r.returncode == 1 and "en: app/words/labels.json: Africa" in r.stderr


def test_build_lists_every_missing_text(site):
    build, _ = site
    r = build("t('Uno');\nt('Due {0}', 1); t('Tre');", "{{t Quattro}}", en={"Tre": "Three", "Due {0}": "Two {1}"}, de={"Uno": "Eins", "Due {0}": "Zwei {0}"})
    assert r.returncode == 1
    assert [x for x in ("en: web/src/main.ts:2: Uno", "en: web/src/main.ts:3: Due {0}", "de: web/src/main.ts:3: Tre", "en: web/index.html:6: Quattro", "de: web/condizioni.html:6: Quattro") if x not in r.stderr] == []
    assert "de: web/src/main.ts:2" not in r.stderr and "en: web/src/main.ts:3: Tre" not in r.stderr


@pytest.mark.parametrize("call", ["t(s)", 't("Ciao")', "t(`Ciao`)", "t('Ci' + 'ao')", "t(s ? 'a' : 'b')", "t('\\x41')"])
def test_build_refuses_a_text_it_cannot_read(site, call):
    r = site[0](f"const s = String(1);\n{call};")
    assert r.returncode == 1 and "web/src/main.ts:3" in r.stderr


def test_build_wants_the_import(site, tmp_path):
    (tmp_path / "web/src").mkdir(parents=True)
    (tmp_path / "web/src/other.ts").write_text("const o = {f: (t: (n: number) => number) => t(1)};\nconsole.log(o, t('Ciao'))", "utf-8")
    r = site[0]("import './other';")
    assert r.returncode == 1 and "web/src/other.ts:2" in r.stderr and "other.ts:1" not in r.stderr


@pytest.mark.parametrize("source, good", [
    ("import {t} from \"./lib/lang\";\nconsole.log(t('Ciao'))", True), ("import {t} from \"./lib/lang\";\nconsole.log(t(\"Ciao\"))", False),
    ("import {t as tr} from './lib/lang';\nconsole.log(tr('Ciao'))", False), ("import * as l from './lib/lang';\nconsole.log(l.t('Ciao'))", False),
    ("const t = String;\nconsole.log(t(\"Ciao\"))", False)])
def test_build_never_skips_a_text(site, tmp_path, source, good):
    (tmp_path / "web/src").mkdir(parents=True)
    (tmp_path / "web/src/other.ts").write_text(source, "utf-8")
    r = site[0]("import './other';", en={"Ciao": "Hi"})
    assert (r.returncode == 0 and site[1]("en")[1] == ["Hi"]) if good else (r.returncode == 1 and "web/src/other.ts:" in r.stderr)
