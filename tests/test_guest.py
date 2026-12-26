"""Guests: people without an account, whose portfolio stays in their browser. Every name and number here is invented."""
import json
import logging
import sys
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from test_cloud import ISIN, env, h  # noqa: F401
from test_import import HEAD, POS, order, position, xlsx

from app import analytics, cloud, db, exposure, guest, main, prices, vault

SECRET = "Zanzibarotto"
OWN = {"name": SECRET, "price_source": "fixed", "manual_price": 100}
HOST = "https://app.example"


class Browser:
    """What web/src/guest.ts does: keeps the tables, sends them with every call, saves the ones that come back."""

    def __init__(self, tables=None, address="198.51.100.1"):
        self.cl, self.tables, self.address = TestClient(main.app, base_url=HOST), tables or {}, address

    def raw(self, content, **headers):
        return self.cl.post("/api/guest", content=content, headers={"Origin": HOST, "CF-Connecting-IP": self.address, **headers})

    def call(self, method, url, **kw):
        r = httpx.Request(method, HOST + url, **kw)
        first = {"method": method, "url": url, "type": r.headers.get("content-type", "")}
        res = self.raw(b"\n".join([json.dumps(first).encode(), json.dumps(self.tables).encode(), r.read()]))
        if "x-changed" in res.headers:
            assert res.status_code == 200
            line, _, res._content = res.content.partition(b"\n")
            self.tables |= json.loads(line)
        return res

    def get(self, url):
        return self.call("GET", url)

    def post(self, url, **kw):
        return self.call("POST", url, **kw)


@pytest.fixture
def web(env, monkeypatch):  # noqa: F811
    """The online server with guests allowed. Anything sent to Firebase or Firestore for a guest is an error."""
    cl, docs = env

    def forbidden(*a, **k):
        raise AssertionError("a guest reached the storage of the accounts")
    monkeypatch.setattr(cloud, "CONTROLLER", ("Nome <Inventato>", "titolare@example.com"))
    monkeypatch.setattr(cloud, "_guests", {})
    monkeypatch.setattr(prices, "_quote_one", lambda s: {"symbol": s, "last": 120.0, "prev": 119.0, "currency": "EUR", "time": 0})
    monkeypatch.setattr(prices, "_fetch_one", lambda s, st: ([(s, "2025-12-31", 100.0, 100.0), (s, "2026-12-14", 120.0, 120.0)], "EUR"))
    monkeypatch.setattr(prices, "bond_list", lambda: [])
    monkeypatch.setattr(prices, "resolve", lambda q, strict=False: [])
    monkeypatch.setattr(exposure, "_download", lambda i: (_ for _ in ()).throw(OSError()))
    prices._quotes.clear()
    prices._tables.clear()
    for f in ("load", "save", "delete"):
        monkeypatch.setattr(vault, f, forbidden)
    monkeypatch.setattr(cloud, "_verify", forbidden)
    monkeypatch.setattr(cloud, "_http", httpx.Client(transport=httpx.MockTransport(forbidden)))
    return monkeypatch


def full(b):
    a = b.post("/api/assets", json=OWN).json()["id"]
    assert b.post("/api/transactions", json={"asset_id": a, "date": "2026-02-03", "kind": "BUY", "quantity": 7, "price": 91.37}).status_code == 200
    return a


# ------------------------------------------------------------------ what works
def test_a_guest_uses_the_app(web):
    b = Browser()
    assert b.get("/api/settings").json()["welcome"] is True and b.tables == {}  # reading changes nothing
    a = full(b)
    assert b.tables["assets"][0]["name"] == SECRET and len(b.tables["transactions"]) == 1
    assert b.get("/api/portfolio").json()["totals"]["value"] == 700
    assert SECRET in b.get("/api/transactions.csv").text and b.get("/api/export").json() == b.tables
    assert b.call("DELETE", f"/api/assets/{a}").status_code == 200 and b.tables["transactions"] == b.tables["assets"] == []


def test_only_the_changed_tables_come_back(web):
    b = Browser()
    full(b)
    r = Browser.raw(b, b"\n".join([b'{"method":"POST","url":"/api/welcome","type":""}', json.dumps(b.tables).encode(), b""]))
    assert list(json.loads(r.content.split(b"\n")[0])) == ["settings"]


def test_sample_strategy_backup_and_restore(web):
    b = Browser()
    assert b.post("/api/demo").status_code == 200 and len(b.get("/api/portfolio").json()["positions"]) == 3
    assert b.post("/api/assets", json=OWN).headers["x-demo"] == "1"
    assert b.call("DELETE", "/api/demo").status_code == 200
    full(b)
    assert b.call("PUT", "/api/strategies", json=[{"name": "Mia", "targets": {"n/d": 100}}]).status_code == 200
    copy, other = b.get("/api/export").json(), Browser()
    assert other.post("/api/restore", json=copy).status_code == 200 and other.tables == b.tables
    assert other.post("/api/restore", json={"assets": 3}).status_code == 400 and other.tables == b.tables


def test_import_keeps_big_files_in_memory(web, monkeypatch):
    b, files = Browser(), [("files", ("a.xlsx", xlsx(POS, position(5, 100.0, name=SECRET)))), ("files", ("b.csv", b"Titolo;Segno\n" + b" " * 1_500_000))]
    import tempfile
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", lambda self: pytest.fail("the file went to the disk"))
    r = b.post("/api/import", files=files, data={"date": "2026-12-15", "preview": "true"})
    assert r.status_code == 200 and b.tables == {}
    r = b.post("/api/import", files=files[:1], data={"date": "2026-12-15", "preview": "false"})
    assert r.status_code == 200 and b.tables["assets"][0]["name"] == SECRET and b.tables["statements"][0]["qty"] == 5
    r = b.post("/api/import", files=[("files", ("c.xlsx", xlsx(HEAD, order(name=SECRET))))], data={"date": "2026-12-16", "preview": "false"})
    assert r.json()["orders"][0]["state"] == "new" and len(b.tables["transactions"]) == 2


def test_every_analysis_answers(web):
    prices._hist_failed.clear()
    with db.cache() as c:  # other tests leave symbols without prices
        c.execute("DELETE FROM price_cache")
        c.execute("DELETE FROM cache_meta")
    days = [f"{y}-{m:02}-{d:02}" for y in range(2014, 2027) for m in range(1, 13) for d in range(1, 28, 2)]
    web.setattr(prices, "_fetch_one", lambda s, st: ([(s, d, 100 + i % 9 + i / 40, 100 + i % 9 + i / 40) for i, d in enumerate(days)], "EUR"))
    b = Browser()
    b.post("/api/demo")
    comps = b.get("/api/components").json()
    for method, url, body in (("GET", "/api/exposure", None), ("GET", "/api/exposure/holdings?bonds=false", None), ("GET", "/api/exposure/overlap", None),
                              ("GET", "/api/performance?benchmark=IWDA.AS", None), ("GET", "/api/income?months=24", None), ("GET", "/api/income/due", None),
                              ("GET", "/api/correlation", None), ("GET", "/api/share?amounts=true", None), ("GET", "/api/benchmarks", None),
                              ("POST", "/api/invest", {"amount": 500, "targets": {"Mondo sviluppato": 100}}), ("POST", "/api/refresh", None),
                              ("POST", "/api/backtest", {"portfolios": [{"name": "Attuale", "components": comps}]}),
                              ("POST", "/api/montecarlo", {"years": 5}), ("POST", "/api/frontier", {"n": 1000})):
        r = b.call(method, url, **({"json": body} if body else {}))
        assert r.status_code == 200, (url, r.text)
        assert not isinstance(r.json(), dict) or not r.json().get("error"), url
    assert not prices._tables  # the list of symbols held is not kept


# ------------------------------------------------------------------ nothing stays, nothing leaks
def _watch(event, args):
    if _writes is None:
        return
    if event == "open" and (isinstance(args[1], str) and set(args[1]) & set("wax+") or isinstance(args[2], int) and args[2] & 3):
        _writes.append(str(args[0]))
    if event == "sqlite3.connect" and args[0] != ":memory:":
        _writes.append(str(args[0]))


_writes = None
sys.addaudithook(_watch)


def test_no_file_is_written_except_public_prices(web):
    global _writes
    b, _writes = Browser(), []
    try:
        full(b)
        b.post("/api/assets", json={"name": SECRET, "symbol": "ABC.MI"})
        b.get("/api/portfolio"), b.get("/api/performance"), b.get("/api/exposure"), b.post("/api/restore", json=b.tables)
        seen = set(_writes)
    finally:
        _writes = None
    assert seen <= {db.CACHE_PATH}
    with db.cache() as c:
        kept = "\n".join(c.iterdump())
    assert SECRET not in kept and "91.37" not in kept and "'ABC.MI'" in kept
    assert SECRET not in repr((prices._quotes, prices._tables, exposure._failed, cloud._by_address, cloud._guests, vault._cache))


def test_nothing_personal_in_the_logs(web, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    web.setattr(analytics, "correlation", lambda *a: float(SECRET))  # a message that quotes the data
    b = Browser()
    full(b)
    assert b.get("/api/portfolio").status_code == 200
    r = b.get("/api/correlation")
    assert r.status_code == 500 and SECRET not in r.text and "strict-transport-security" in r.headers
    assert b.post("/api/assets", json={"name": SECRET, "ter": "91.37x"}).status_code == 422
    assert Browser({"assets": [{"id": 1, "name": [SECRET]}]}).get("/api/portfolio").status_code == 400
    assert Browser({"assets": [{"id": 1, "name": SECRET}] * 2}).get("/api/portfolio").status_code == 400
    out = "\n".join(caplog.messages) + "".join(capfd.readouterr())
    assert "ValueError in test_guest.py" in out and SECRET not in out and "91.37" not in out and "/api/correlation" not in out


def test_two_guests_at_once_see_only_their_data(web):
    web.setattr(cloud, "PER_GUEST", 1000)
    wrong, gate = [], threading.Barrier(6)

    def one(i):
        b = Browser(address=f"198.51.100.{i}")
        gate.wait()
        for n in range(8):
            r = b.post("/api/assets", json={**OWN, "name": f"Persona{i}"})
            names = {a["name"] for a in b.get("/api/assets").json()}
            if r.status_code != 200 or names != {f"Persona{i}"} or len(b.tables["assets"]) != n + 1:
                wrong.append((i, r.text, names))
    ts = [threading.Thread(target=one, args=(i,)) for i in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert not wrong and guest._room == 24_000_000


def test_guest_and_account_do_not_mix(env, monkeypatch):  # noqa: F811
    cl, docs = env
    monkeypatch.setattr(cloud, "CONTROLLER", ("Nome Inventato", "titolare@example.com"))
    cl.post("/api/assets", json={"name": "Del conto"}, headers=h())
    b = Browser()
    b.post("/api/assets", json=OWN)
    assert [a["name"] for a in b.get("/api/assets").json()] == [SECRET]
    assert [a["name"] for a in cl.get("/api/assets", headers=h()).json()] == ["Del conto"] and docs["writes"] == ["u1"]


# ------------------------------------------------------------------ what guests cannot do
@pytest.mark.parametrize("method,url", [
    ("GET", "/api/me"), ("DELETE", "/api/account"), ("POST", "/api/tickets"), ("GET", "/api/config"), ("POST", "/api/guest"), ("GET", "/healthz"), ("GET", "/"), ("GET", "/api/altro"),
    ("GET", "//api/me"), ("GET", "/api/assets/../me"), ("GET", "/static/it/index.html"), ("PATCH", "/api/assets")])
def test_other_addresses_are_closed(web, method, url):
    assert Browser().call(method, url, json={"isin": ISIN}).status_code in (400, 403)


def test_admin_is_closed(web):
    for r in main.admin.routes:
        for m in r.methods:
            assert Browser().call(m, r.path.replace("{email}", "io@example.com").replace("{isin}", ISIN), json={}).status_code == 403


def test_a_solved_ticket_is_not_read_for_a_guest(web):
    assert Browser().post("/api/assets", json={"name": "Senza simbolo", "isin": ISIN}).json()["symbol"] == ""  # web fails on any call


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": ""}])
def test_only_the_pages_of_the_app(web, headers):
    assert Browser().raw(b'{"method":"GET","url":"/api/assets","type":""}\n{}\n', **headers).status_code == 403


@pytest.mark.parametrize("controller", [("", ""), ("Nome Inventato", ""), ("", "titolare@example.com"), ("Nome Inventato", "non una mail")])
def test_off_without_a_data_controller(web, controller):
    web.setattr(cloud, "CONTROLLER", controller)
    assert Browser().get("/api/assets").status_code == 403
    assert TestClient(main.app, base_url=HOST).get("/api/config").json()["guest"] is False


def test_off_in_local_mode(monkeypatch):
    monkeypatch.setattr(cloud, "CONTROLLER", ("Nome Inventato", "titolare@example.com"))
    cl = TestClient(main.app, base_url="http://127.0.0.1")
    assert cl.post("/api/guest", content=b'{"method":"GET","url":"/api/assets","type":""}\n{}\n', headers={"Origin": "http://127.0.0.1"}).status_code == 403
    assert "guest" not in cl.get("/api/config").json() and "titolare@example.com" not in cl.get("/informazioni").text


# ------------------------------------------------------------------ data changed by hand
A = {"id": 1, "name": "X"}
T = {"id": 1, "asset_id": 1, "date": "2026-01-02", "kind": "BUY", "quantity": 1, "price": 1}
C = {"asset_id": 1, "date": "2026-01-02", "source": "file"}


@pytest.mark.parametrize("tables", [
    [], 3, None, "x", {"altro": []}, {"assets": 3}, {"assets": {}, "transactions": "ab"}, {"assets": [3]}, {"assets": [[]]}, {"assets": [{"id": 1}]}, {"assets": [{**A, "id": "1"}]}, {"assets": [{**A, "id": True}]},
    {"assets": [{**A, "id": 2 ** 70}]}, {"assets": [{**A, "name": {}}]}, {"assets": [{**A, "name": "x" * 1001}]}, {"assets": [{**A, "symbol": "../x"}]}, {"assets": [{**A, "proxy_symbol": "A,b c"}]}, {"assets": [{**A, "isin": "../../x"}]},
    {"assets": [{**A, "price_source": "web"}]}, {"assets": [{**A, "price_mult": -1}]}, {"assets": [{**A, "manual_price": "10"}]}, {"assets": [{**A, "manual_price": 1e300}]}, {"assets": [{**A, "coupon": "boh"}]}, {"assets": [{**A, "coupon_freq": 0}]},
    {"assets": [A, A]}, {"assets": [{**A, "name": "\ud800"}]}, {"transactions": [T]}, {"assets": [A], "transactions": [{**T, "kind": "X"}]}, {"assets": [A], "transactions": [{**T, "date": "0001-01-01"}]}, {"assets": [A], "transactions": [{**T, "date": "2026-1-2"}]},
    {"assets": [A], "transactions": [{**T, "quantity": None}]}, {"assets": [A], "transactions": [{k: v for k, v in T.items() if k != "date"}]}, {"settings": [{"key": "altro", "value": "1"}]}, {"settings": [{"key": "demo", "value": '["a"]'}]}, {"settings": [{"key": "pages", "value": "[{}]"}]},
    {"settings": [{"key": "strategies", "value": '[{"name":"a","targets":{"b":"c"}}]'}]}, {"settings": [{"key": "opening_date", "value": "ieri"}]}, {"settings": [{"key": "welcome", "value": "NaN"}]}, {"settings": [{"key": "welcome"}]},
    {"assets": [A], "compositions": [{**C, "data": "x"}]}, {"assets": [A], "compositions": [{**C, "data": json.dumps([["a", "", "Paese mio", "Finanza", 1, "EUR"]])}]}, {"assets": [A], "compositions": [{**C, "data": json.dumps([["a", "", "ITA", SECRET, 1, "EUR"]])}]},
    {"assets": [{**A, "id": i} for i in range(1, 62)]}])
def test_tampered_tables_are_refused(web, tables):
    b = Browser()
    b.tables = tables
    r = b.get("/api/portfolio")
    assert r.status_code == 400 and r.json()["detail"].startswith("Dati salvati in questo browser")


@pytest.mark.parametrize("body", [b"", b"{}", b"{}\n{}\n", b"[]\n{}\n", b"x\ny\nz", b'{"method":"GET","url":3,"type":""}\n{}\n', b'{"method":"GET","url":"/api/\xc3\xa0","type":""}\n{}\n',
                                  b'{"method":"GET","url":"/api/assets"}\n{}\n', b"[" * 100_000 + b"\n{}\n", b'{"method":"TRACE","url":"/api/assets","type":""}\n{}\n'])
def test_broken_calls(web, body):
    assert Browser().raw(body).status_code == 400


def test_values_the_server_would_refuse_later_are_refused_at_once(web):
    b = Browser()
    full(b)
    before = json.dumps(b.tables)
    for body in ({"name": "Y", "symbol": "due parole"}, {"name": "x" * 2000}, {"name": "Y", "isin": "a/b"}):
        r = b.post("/api/assets", json=body)
        assert r.status_code == 400 and r.json()["detail"].startswith("Nessuna modifica")
    assert b.post("/api/transactions", json={"asset_id": 1, "date": "1901-01-01", "kind": "BUY", "quantity": 7, "price": 9}).status_code == 400
    assert json.dumps(b.tables) == before and b.get("/api/portfolio").status_code == 200


def test_free_words_never_reach_the_price_cache(web):
    r = Browser({"assets": [A]}).post("/api/backtest", json={"portfolios": [{"name": "x", "components": [{"chain": [SECRET + " mio"], "weight": 1}]}]})
    assert r.status_code == 400 and not any(SECRET in s for s in prices._quotes)


# ------------------------------------------------------------------ limits
@pytest.fixture
def clock(monkeypatch):
    now = [20_000 * 86400 + 10]
    monkeypatch.setattr(cloud, "time", type("T", (), {"time": staticmethod(lambda: now[0])}))
    return now


def test_limits_per_address_and_for_all(web, clock):
    for k, v in dict(PER_GUEST=2, PER_GUEST_DAY=3, GUESTS_DAY=5).items():
        web.setattr(cloud, k, v)
    b, other = Browser(), Browser(address="198.51.100.2")
    codes = lambda x, n: [x.get("/api/benchmarks").status_code for _ in range(n)]
    assert codes(b, 3) == [200, 200, 429]
    clock[0] += 60
    assert codes(b, 2) == [200, 429]
    clock[0] += 60
    assert "rete" in b.get("/api/benchmarks").json()["detail"]
    assert codes(other, 3) == [200, 200, 429] and codes(Browser(address="198.51.100.3"), 1) == [429]
    assert "account" in Browser(address="198.51.100.4").get("/api/benchmarks").json()["detail"]
    clock[0] += 86400
    assert codes(b, 1) == [200]


def test_long_calculations_have_their_own_limit(web, clock):
    web.setattr(cloud, "PER_GUEST_HEAVY", 1)
    b = Browser()
    assert [b.post("/api/montecarlo", json={}).status_code for _ in range(2)] == [200, 429] and b.get("/api/assets").status_code == 200


def test_guests_never_use_the_limits_of_an_account(env, monkeypatch):  # noqa: F811
    cl, _ = env
    monkeypatch.setattr(cloud, "CONTROLLER", ("Nome Inventato", "titolare@example.com"))
    monkeypatch.setattr(cloud, "GUESTS_DAY", 0)
    monkeypatch.setattr(cloud, "_guests", {})
    assert Browser().get("/api/assets").status_code == 429
    r = cl.get("/api/assets", headers={**h(), "CF-Connecting-IP": "198.51.100.1"})
    assert r.status_code == 200 and r.headers["x-quota-used"] == "1"


def test_downloads_for_guests_have_a_ceiling(web):
    web.setattr(cloud, "GUESTS_DOWNLOADS", 2)
    b = Browser({"assets": [{"id": i, "name": "X", "symbol": f"NEW{i}.MI"} for i in range(1, 5)]})
    assert b.get("/api/portfolio").status_code == 429
    prices._load_quotes([f"NEW{i}.MI" for i in range(1, 5)])  # an account asked for the same prices
    assert b.get("/api/portfolio").status_code == 200


def test_calculations_at_the_same_time(web):
    now, most, lock = [0], [0], threading.Lock()

    def slow():
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(.05)
        with lock:
            now[0] -= 1
        return []
    web.setattr(analytics, "assets", slow)
    codes = []
    ts = [threading.Thread(target=lambda: codes.append(Browser().get("/api/assets").status_code)) for _ in range(6)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert most[0] == 2 and codes == [200] * 6
    web.setattr(guest, "MAX_WAIT", 0)
    with guest._places, guest._places:
        assert Browser().get("/api/assets").status_code == 503


def test_sizes(web):
    big = Browser({"settings": [{"key": "pages", "value": json.dumps([{"cards": ["x" * 2_000_000]}])}]})
    assert big.get("/api/assets").status_code == 400
    assert Browser().raw(b"x" * (guest.MAX_CALL + 1)).status_code == 413
    web.setattr(guest, "_room", 10)
    assert Browser().get("/api/assets").status_code == 503
    web.setattr(guest, "_room", 24_000_000)
    many = [{"name": "x", "components": [{"chain": ["IWDA.AS"], "weight": 1}]}] * 17
    assert Browser().post("/api/backtest", json={"portfolios": many}).status_code == 400


def test_the_largest_portfolio_allowed(web):
    n = guest.MAX_ROWS["transactions"]
    b = Browser({"assets": [{**OWN, "id": i} for i in range(1, 61)], "transactions": [{**T, "id": i + 1, "asset_id": i % 60 + 1} for i in range(n)]})
    assert b.get("/api/portfolio").status_code == 200
    r = b.post("/api/transactions", json={"asset_id": 1, "date": "2026-02-03", "kind": "BUY", "quantity": 7, "price": 9})
    assert r.status_code == 400 and "3.000 movimenti" in r.json()["detail"] and len(b.tables["transactions"]) == n


def test_a_slow_connection_is_closed(web):
    import asyncio
    web.setattr(guest, "MAX_READ", .05)
    out = []

    async def run():
        async def receive():
            await asyncio.sleep(5)

        async def send(m):
            out.append(m)
        await guest.Door(None, None)({"type": "http", "path": "/api/guest", "method": "POST", "headers": [(b"host", b"a"), (b"origin", b"https://a"), (b"content-length", b"9")]}, receive, send)
    asyncio.run(run())
    assert out[0]["status"] == 408 and guest._room == 24_000_000


# ------------------------------------------------------------------ pages
def test_who_handles_the_data_is_on_the_page(web):
    cl = TestClient(main.app, base_url=HOST)
    r = cl.get("/informazioni")
    assert "Nome &lt;Inventato&gt;" in r.text and "<Inventato>" not in r.text and "mailto:titolare@example.com" in r.text
    again = cl.get("/informazioni", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304 and not again.content
    web.setattr(cloud, "CONTROLLER", ("", ""))
    assert "mailto:" not in cl.get("/informazioni").text


def test_texts_are_readable_and_dated():
    cl = TestClient(main.app, base_url="http://127.0.0.1")
    with open(main.os.path.join(db.BASE_DIR, "web", "versions.json"), encoding="utf-8") as f:
        v = json.load(f)
    for path, key in (("/informazioni", "privacy"), ("/condizioni", "terms")):
        r = cl.get(path)
        assert r.status_code == 200 and f'datetime="{v[key]}"' in r.text and "{{" not in r.text and "script-src" in r.headers["content-security-policy"]
