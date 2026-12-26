"""Cloud mode with a throwaway signing key and a fake `allowed` collection; vault.py is a stub here: no account needed."""
import io
import json
import time
import urllib.request
from urllib.parse import unquote

import httpx
import jwt
import pytest
from fastapi import HTTPException
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import cloud, db, importer, main, prices, vault

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ISIN, ISIN2 = "US0378331005", "DE000BAY0017"  # two well-known shares, only as valid codes
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(uid="u1", key=KEY, kid="k", **kw):
    now = int(time.time())
    c = {"sub": uid, "aud": "demo", "iss": "https://securetoken.google.com/demo", "iat": now, "exp": now + 3600, "auth_time": now - 60,
         "email": {"u1": "io@example.com", "u2": "due@example.com", "boss": "capo@example.com"}.get(uid, f"{uid}@example.com"), "email_verified": True, **kw}
    return jwt.encode(c, key, algorithm="RS256", headers={"kid": kid})


def entry(role="user", status="active", daily=None):
    f = {"role": {"stringValue": role}, "status": {"stringValue": status}}
    return {"fields": {**f, **({"daily": {"integerValue": str(daily)}} if daily is not None else {})}}


@pytest.fixture
def env(monkeypatch):
    docs = {"account": {"localId": None},  # what Firebase answers about the user; localId None = whoever asks
            "lookups": [], "writes": [],
            "store": 0,       # reads of a portfolio
            "allowed": {"io@example.com": entry(), "due@example.com": entry(), "capo@example.com": entry("admin")},
            "asked": [],      # requests to `allowed`
            "tickets": {}, "ticket_calls": [], "bodies": [], "version": 0,
            "data": {}}       # uid -> (tables, version)

    def google(req):
        path = unquote(req.url.raw_path.decode().split("?")[0])
        if path.endswith("accounts:lookup"):
            who = jwt.decode(json.loads(req.content)["idToken"], options={"verify_signature": False})["sub"]
            docs["lookups"].append(who)
            a = docs["account"]
            return a if isinstance(a, httpx.Response) else httpx.Response(200, json={"users": [{**a, "localId": a["localId"] or who}]})
        root = "/v1/projects/demo/databases/(default)/documents/allowed"
        who = jwt.decode(req.headers["authorization"][7:], options={"verify_signature": False})["email"].lower()
        if not path.startswith(root):
            return tickets(req, path.removeprefix(root.removesuffix("/allowed")), docs["allowed"].get(who) == entry("admin"))
        email = path[len(root) + 1:]
        docs["asked"].append((req.method, who, email))
        if docs.get("down"):
            return docs["down"]
        if not (req.method == "GET" and email == who) and docs["allowed"].get(who) != entry("admin"):  # as firestore.rules
            return httpx.Response(403)
        if not email:
            names = sorted(docs["allowed"])  # two pages
            i = int(req.url.params.get("pageToken", 0))
            return httpx.Response(200, json={"documents": [{"name": f"{root[4:]}/{n}", **docs["allowed"][n]} for n in names[i:i + 2]],
                                             **({"nextPageToken": str(i + 2)} if i + 2 < len(names) else {})})
        if req.method == "PATCH":
            docs["allowed"][email] = json.loads(req.content)
        if req.method == "DELETE":
            docs["allowed"].pop(email, None)
            return httpx.Response(200, json={})
        d = docs["allowed"].get(email)
        return httpx.Response(200, json=d) if d else missing(path)

    def missing(path):  # the real message contains the word "databases"
        return httpx.Response(404, json={"error": {"code": 404, "message": f'Document "{path[4:]}" not found.', "status": "NOT_FOUND"}})

    def tickets(req, path, admin):
        docs["ticket_calls"].append((req.method, path))
        docs["bodies"].append(req.content.decode())
        if docs.get("tickets_down"):
            return docs["tickets_down"]
        store, isin, q = docs["tickets"], path.removeprefix("/tickets").strip("/"), req.url.params
        if path == ":runAggregationQuery":
            n = sum(d["fields"]["status"]["stringValue"] == "manual" for d in store.values())
            return httpx.Response(200, json=[{"result": {"aggregateFields": {"n": {"integerValue": str(n)}}}}]) if admin else httpx.Response(403)
        assert path.startswith("/tickets")
        if not admin and not (req.method == "GET" and isin) and req.method != "POST":  # as firestore.rules
            return httpx.Response(403)
        if req.method == "GET" and not isin:
            return httpx.Response(200, json={"documents": list(store.values())} if store else {})
        if req.method == "DELETE":
            store.pop(isin, None)
            return httpx.Response(200, json={})
        if req.method == "GET":
            return httpx.Response(200, json=store[isin]) if isin in store else missing("/v1/" + path)
        fields = json.loads(req.content)["fields"]
        docs["version"] += 1
        if req.method == "POST":
            isin = q["documentId"]
            assert set(fields) == {"status", "tries", "created"}
            if isin in store:
                return httpx.Response(409, json={"error": {"status": "ALREADY_EXISTS"}})
        else:
            if isin not in store:
                return missing("/v1/" + path)
            if q.get("currentDocument.updateTime", store[isin]["updateTime"]) != store[isin]["updateTime"]:
                return httpx.Response(400, json={"error": {"status": "FAILED_PRECONDITION"}})
            mask = q.get_list("updateMask.fieldPaths")
            assert set(fields) <= set(mask)
            fields = {**{k: v for k, v in store[isin]["fields"].items() if k not in mask}, **fields}
        store[isin] = {"name": f"projects/demo/databases/(default)/documents/tickets/{isin}", "fields": fields, "updateTime": str(docs["version"])}
        return httpx.Response(200, json=store[isin])

    def same_user(uid, tok):
        assert jwt.decode(tok, options={"verify_signature": False})["sub"] == uid

    def load(uid, tok):
        same_user(uid, tok)
        docs["store"] += 1
        return docs["data"].get(uid, ({}, None))

    def save(uid, tok, tables, state):
        same_user(uid, tok)
        if state != docs["data"].get(uid, ({}, None))[1]:
            raise HTTPException(409, "cambiato")
        docs["data"][uid] = (tables, time.time_ns())
        docs["writes"].append(uid)

    monkeypatch.setattr(vault, "load", load)
    monkeypatch.setattr(vault, "save", save)
    monkeypatch.setattr(cloud, "PROJECT", "demo")
    monkeypatch.setattr(cloud, "API_KEY", "x")
    for table in ("_checked", "_by_address", "_by_user", "_members", "_seen"):
        monkeypatch.setattr(cloud, table, {})
    monkeypatch.setattr(cloud, "_manual", (0, None))
    monkeypatch.setattr(cloud, "_http", httpx.Client(transport=httpx.MockTransport(google)))
    monkeypatch.setattr(cloud._jwks, "get_signing_key_from_jwt", lambda t: type("K", (), {"key": KEY.public_key()}))
    return TestClient(main.app, base_url="https://app.example"), docs


def h(*a, **k):
    return {"Authorization": "Bearer " + token(*a, **k)}


@pytest.mark.parametrize("kw,code", [
    ({}, 200), ({"key": OTHER}, 401), ({"aud": "altro"}, 401), ({"iss": "https://evil"}, 401), ({"exp": 1}, 401),
    ({"email": "altri@example.com"}, 403), ({"email_verified": False}, 403), ({"email_verified": "true"}, 403), ({"email": None}, 403), ({"email": "io/x@example.com"}, 403),
    ({"email": "IO@Example.com"}, 200), ({"auth_time": int(time.time()) - 31 * 86400}, 401), ({"auth_time": None}, 401)])
def test_who_may_enter(env, kw, code):
    assert env[0].get("/api/assets", headers=h(**kw)).status_code == code


def test_every_data_route_needs_login(env, monkeypatch):
    monkeypatch.setattr(cloud, "PER_STRANGER", 1000)
    monkeypatch.setattr(cloud, "PER_STRANGER_DAY", 1000)
    for r in main.api.routes + main.admin.routes:
        for m in r.methods:
            res = env[0].request(m, r.path.replace("{aid}", "1").replace("{tid}", "1").replace("{date}", "2026-01-01").replace("{email}", "due@example.com").replace("{isin}", ISIN))
            assert res.status_code == 401, r.path
    assert env[0].get("/api/me").status_code == env[0].get("/api/altro").status_code == env[0].post("/api/tickets", json={"isin": ISIN}).status_code == 401
    assert env[1]["store"] == 0 and env[1]["asked"] == env[1]["ticket_calls"] == []


def test_data_is_saved_per_user_and_reads_do_not_write(env):
    cl, docs = env
    assert cl.post("/api/assets", json={"name": "Mio"}, headers=h()).json()["id"] == 1
    assert [a["name"] for a in cl.get("/api/assets", headers=h()).json()] == ["Mio"]
    assert cl.get("/api/assets", headers=h("u2")).json() == []
    assert docs["writes"] == ["u1"]


def test_concurrent_change_is_not_overwritten(env, monkeypatch):
    cl, docs = env
    cl.post("/api/assets", json={"name": "Uno"}, headers=h())
    real = vault.save
    monkeypatch.setattr(vault, "save", lambda u, t, d, v: real(u, t, d, "vecchia"))
    assert cl.post("/api/assets", json={"name": "Due"}, headers=h()).status_code == 409
    assert len(cl.get("/api/assets", headers=h()).json()) == 1


def test_incomplete_settings_stop_the_server(monkeypatch):
    monkeypatch.setattr(cloud, "PROJECT", "demo")
    monkeypatch.setattr(cloud, "API_KEY", "")
    with pytest.raises(RuntimeError):
        cloud.check_config()


@pytest.mark.parametrize("account,code", [
    ({"localId": None, "disabled": True}, 401), ({"localId": None, "validSince": str(int(time.time()))}, 401), ({"localId": "altro"}, 401),
    (httpx.Response(400, json={"error": {"message": "USER_DISABLED"}}), 401), (httpx.Response(400, json={"error": {"message": "API key not valid"}}), 503),
    (httpx.Response(403, json={}), 503), ({"localId": None, "validSince": str(int(time.time()) - 3600)}, 200)])
def test_disabled_or_revoked_account_is_out(env, account, code):
    env[1]["account"] = account
    assert env[0].get("/api/assets", headers=h()).status_code == code


def test_account_is_rechecked_every_five_minutes(env, monkeypatch):
    cl, docs = env
    head = h()
    for _ in range(3):
        assert cl.get("/api/assets", headers=head).status_code == 200
    assert docs["lookups"] == ["u1"]
    monkeypatch.setattr(cloud, "RECHECK", 0)
    docs["account"] = {"localId": None, "disabled": True}
    assert cl.get("/api/assets", headers=head).status_code == 401


def test_income_is_confirmed_online_without_local_files(env, monkeypatch, tmp_path):
    cl, docs = env
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "x" / "p.db"))
    db.init(local=False)
    a = cl.post("/api/assets", json={"name": "Mio", "price_source": "fixed", "manual_price": 100}, headers=h()).json()["id"]
    assert cl.post("/api/income/confirm", json=[{"asset_id": a, "key": "2026-01-05", "date": "2026-01-07", "net": 7.5}], headers=h()).json() == {"added": 1}
    cl.post("/api/income/skip", json={"asset_id": a, "key": "2026-04-05"}, headers=h())
    assert cl.get("/api/income/due", headers=h()).json()["skipped"] == 1
    assert cl.get("/api/portfolio", headers=h()).json()["totals"]["income"] == 7.5
    assert docs["writes"] == ["u1"] * 3 and not (tmp_path / "x").exists()


def test_backup_moves_from_local_to_online(env):
    cl, docs = env
    data = {"assets": [{"id": 5, "name": "Vecchio", "ter": .2}], "transactions": [{"asset_id": 5, "date": "2026-01-05", "kind": "BUY", "quantity": 2, "price": 10}]}
    assert cl.post("/api/restore", json=data, headers=h()).status_code == 200
    assert cl.get("/api/export", headers=h()).json()["assets"][0]["ter"] == .2 and cl.get("/api/assets", headers=h("u2")).json() == []


@pytest.fixture
def clock(monkeypatch):
    """A clock for the limiter only, stopped 10 seconds into a day."""
    now = [20_000 * 86400 + 10]
    monkeypatch.setattr(cloud, "time", type("T", (), {"time": staticmethod(lambda: now[0])}))
    return now


def _is_429(res, wait):
    return (res.status_code == 429 and res.headers["retry-after"] == str(wait) and str(wait) in res.json()["detail"]
            and "content-security-policy" in res.headers and res.headers["x-content-type-options"] == "nosniff"
            and "strict-transport-security" in res.headers)


def test_limit_per_address(env, clock, monkeypatch):
    cl, docs = env
    monkeypatch.setattr(cloud, "PER_ADDRESS", 2)
    a = {"CF-Connecting-IP": "203.0.113.1"}
    for path in ("/", "/static/it/index.html"):
        assert cl.get(path, headers=a).status_code == 200
    assert _is_429(cl.get("/", headers={**a, "X-Forwarded-For": "198.51.100.9"}), 51)  # a forged entry changes nothing
    assert cl.get("/healthz", headers=a).status_code == 200 and cl.get("/api/config", headers=a).status_code == 429
    assert cl.get("/", headers={"CF-Connecting-IP": "203.0.113.2"}).status_code == 200
    clock[0] += 51
    assert cl.get("/", headers=a).status_code == 200


def test_address_without_login_has_few_api_calls(env, clock):
    cl, docs = env
    a = {"CF-Connecting-IP": "203.0.113.1"}
    assert [cl.get("/api/altro", headers=a).status_code for _ in range(9)] == [401] * 9
    assert cl.get("/api/assets", headers=a).status_code == 401
    for path in ("/api/assets", "/api/altro"):
        assert _is_429(cl.get(path, headers=a), 51)
    for _ in range(9):
        clock[0] += 60
        assert [cl.get("/api/altro", headers=a).status_code for _ in range(10)] == [401] * 10
    clock[0] += 60
    assert _is_429(cl.get("/api/altro", headers=a), 86400 - 609)
    assert docs["store"] == 0 and docs["asked"] == []


def test_a_login_works_from_an_address_that_ran_out(env):
    cl, docs = env
    for _ in range(12):
        cl.get("/api/assets")
    assert cl.get("/api/assets").status_code == 429 and cl.get("/api/assets", headers=h()).status_code == 200


def test_ipv6_addresses_of_one_network_count_together(env, clock, monkeypatch):
    monkeypatch.setattr(cloud, "PER_ADDRESS", 1)
    get = lambda ip: env[0].get("/", headers={"CF-Connecting-IP": ip}).status_code
    assert [get("2001:db8::1"), get("2001:db8::2"), get("2001:db8:0:1::1")] == [200, 429, 200]


def test_tables_are_bounded_and_addresses_never_evict_users(env, clock, monkeypatch):
    monkeypatch.setattr(cloud, "MAX_ADDRESSES", 5)
    cloud._limit_user("io@example.com", False)
    for i in range(50):
        cloud.limit_address(f"203.0.113.{i}")
        cloud._remember(f"n{i}@example.com", None, 0)
    assert len(cloud._by_address) == len(cloud._members) == 5 and len(cloud._by_user) == 2


@pytest.fixture
def slow(monkeypatch):
    """Like clock, but the token check keeps the true time."""
    now, real = [20_000 * 86400 + 10], cloud._verify
    monkeypatch.setattr(cloud, "time", type("T", (), {"time": staticmethod(lambda: now[0])}))

    def verify(header):
        with monkeypatch.context() as m:
            m.setattr(cloud, "time", time)
            return real(header)
    monkeypatch.setattr(cloud, "_verify", verify)
    return now


def test_limit_per_user_whatever_the_address(env, slow, monkeypatch):
    cl, docs = env
    head = h()
    monkeypatch.setattr(cloud, "PER_USER", 2)
    monkeypatch.setattr(cloud, "PER_USER_DAY", 3)
    get = lambda i, who=head: cl.get("/api/assets", headers={**who, "CF-Connecting-IP": f"203.0.113.{i}"})
    assert [get(1).status_code, get(2).status_code] == [200, 200]
    assert _is_429(get(3), 51) and docs["store"] == 2
    assert get(4, h("u2")).status_code == 200
    slow[0] += 51
    assert get(5).headers["x-quota-used"] == "3"
    slow[0] += 3600  # the cached entry of `allowed` has expired: still no read
    asked = len(docs["asked"])
    res = get(6)
    assert res.status_code == 429 and "amministratore" in res.json()["detail"] and res.headers["retry-after"] == str(86400 - 3660)
    assert (res.headers["x-quota-used"], res.headers["x-quota-limit"]) == ("3", "3")
    assert docs["store"] == 4 and len(docs["asked"]) == asked
    slow[0] += 86400
    assert get(7).headers["x-quota-used"] == "1"


def test_a_daily_limit_of_its_own_survives_the_cache(env, slow, monkeypatch):
    cl, docs = env
    monkeypatch.setattr(cloud, "PER_USER_DAY", 2)
    docs["allowed"]["io@example.com"] = entry(daily=4)
    docs["allowed"]["due@example.com"] = entry(daily=0)
    codes = []
    for _ in range(5):
        codes.append(cl.get("/api/assets", headers=h()).status_code)
        slow[0] += 301
    assert codes == [200] * 4 + [429]
    assert cl.get("/api/assets", headers=h("u2")).status_code == 429


def test_quota_headers_also_on_errors(env):
    cl, docs = env
    assert cl.get("/api/assets", headers=h()).headers["x-quota-limit"] == "1000"
    r = cl.put("/api/transactions/99", json={"asset_id": 1, "date": "x", "kind": "BUY"}, headers=h())
    assert r.status_code == 400 and r.headers["x-quota-used"] == "2"
    assert "x-quota-used" not in cl.get("/api/config").headers and "x-quota-used" not in cl.get("/api/assets").headers


def test_membership_is_cached_also_for_refusals(env, slow):
    cl, docs = env
    for who, code in (("u1", 200), ("altri", 403)):
        docs["asked"].clear()
        assert [cl.get("/api/assets", headers=h(who)).status_code for _ in range(3)] == [code] * 3
        assert len(docs["asked"]) == 1
    slow[0] += 301
    docs["allowed"]["io@example.com"] = entry(status="blocked")
    before = docs["store"]
    assert cl.get("/api/assets", headers=h()).status_code == 403 and docs["store"] == before


@pytest.mark.parametrize("doc", [{}, {"fields": {}}, entry(status="Active"), entry(role="root"), {"fields": {"role": {"stringValue": "admin"}}}])
def test_malformed_entry_is_refused(env, doc):
    env[1]["allowed"]["io@example.com"] = doc
    assert env[0].get("/api/assets", headers=h()).status_code == 403 and env[1]["store"] == 0


@pytest.mark.parametrize("answer", [httpx.Response(403), httpx.Response(429), httpx.Response(500), httpx.Response(200, text="?"),
                                    httpx.Response(404, json={"error": {"message": "The database (default) does not exist"}})])
def test_unreadable_membership_is_refused(env, answer):
    env[1]["down"] = answer
    assert env[0].get("/api/assets", headers=h()).status_code == 503 and env[1]["store"] == 0


# ------------------------------------------------------------------ admin
def test_normal_users_get_nothing_from_admin(env):
    cl, docs = env
    for r in main.admin.routes:
        for m in r.methods:
            res = cl.request(m, r.path.replace("{email}", "io@example.com").replace("{isin}", ISIN), headers=h(), json={"role": "admin", "status": "active", "symbol": "ABC.MI"})
            assert res.status_code == 403, r.path
    assert docs["asked"] == [("GET", "io@example.com", "io@example.com")] and docs["allowed"]["io@example.com"] == entry()
    assert docs["ticket_calls"] == []


def test_admin_list_has_no_portfolio_data(env):
    cl, docs = env
    cl.post("/api/assets", json={"name": "Segreto"}, headers=h())
    n = docs["store"]
    r = cl.get("/api/admin/users", headers=h("boss"))
    users = {u["email"]: u for u in r.json()}
    assert list(users) == ["capo@example.com", "due@example.com", "io@example.com"] and "Segreto" not in r.text and docs["store"] == n
    seen = users["io@example.com"].pop("last_seen")
    assert users["io@example.com"] == {"email": "io@example.com", "role": "user", "status": "active", "daily": None, "limit": 1000, "used": 1, "at_limit": False}
    assert seen.endswith("+00:00") and users["due@example.com"]["last_seen"] is None


def test_admin_changes_apply_at_once(env):
    cl, docs = env
    boss, new, url = h("boss"), h("nuovo"), "/api/admin/users/Nuovo@example.com"
    get = lambda: cl.get("/api/assets", headers=new)
    assert get().status_code == 403
    r = cl.put(url, json={"role": "user", "status": "active", "daily": 2}, headers=boss)
    assert r.json()["email"] == "nuovo@example.com" and r.json()["limit"] == 2 and docs["allowed"]["nuovo@example.com"] == entry(daily=2)
    assert [get().status_code, get().status_code] == [200, 429]  # the refused call counted too
    assert [u["at_limit"] for u in cl.get("/api/admin/users", headers=boss).json() if u["email"] == "nuovo@example.com"] == [True]
    assert cl.post(url + "/reset", headers=boss).json() == {"ok": True} and get().status_code == 200
    cl.put(url, json={"role": "user", "status": "blocked"}, headers=boss)
    assert get().status_code == 403
    cl.put(url, json={"role": "user", "status": "active"}, headers=boss)
    assert get().status_code == 200
    assert cl.delete(url, headers=boss).json() == {"ok": True} and get().status_code == 403 and "nuovo@example.com" not in docs["allowed"]


def test_change_during_a_read_is_not_lost(env, monkeypatch):
    real = cloud._allowed

    def blocked_meanwhile(method, token, email="", **kw):
        d = real(method, token, email, **kw)
        env[1]["allowed"][email] = entry(status="blocked")
        cloud._remember(email, {"role": "user", "status": "blocked", "daily": None}, 0)
        return d
    monkeypatch.setattr(cloud, "_allowed", blocked_meanwhile)
    env[0].get("/api/assets", headers=h())
    assert env[0].get("/api/assets", headers=h()).status_code == 403


def test_admin_cannot_lock_himself_out(env):
    cl, docs = env
    url, boss = "/api/admin/users/CAPO@example.com", h("boss")
    for body in ({"role": "user", "status": "active"}, {"role": "admin", "status": "blocked"}):
        assert cl.put(url, json=body, headers=boss).status_code == 400
    assert cl.delete(url, headers=boss).status_code == 400 and docs["allowed"]["capo@example.com"] == entry("admin")


def test_admin_without_calls_left_unlocks_himself(env, monkeypatch):
    cl, docs = env
    monkeypatch.setattr(cloud, "PER_USER_DAY", 1)
    boss = h("boss")
    assert [cl.get("/api/assets", headers=boss).status_code for _ in range(2)] == [200, 429]
    assert cl.get("/api/me", headers=boss).json() == {"email": "capo@example.com", "role": "admin", "quota": {"used": 1, "limit": 1}, "tickets": 0}
    assert cl.post("/api/admin/users/capo@example.com/reset", headers=boss).status_code == 200
    assert cl.get("/api/assets", headers=boss).status_code == 200


def test_admin_calls_have_their_own_limit(env, monkeypatch):
    monkeypatch.setattr(cloud, "PER_CONTROL", 2)
    assert [env[0].get("/api/me", headers=h()).status_code for _ in range(3)] == [200, 200, 429]
    assert env[0].get("/api/assets", headers=h()).status_code == 200


@pytest.mark.parametrize("email,body", [
    ("senza-chiocciola", {}), ("è@example.com", {}), ("a b@example.com", {}), ("x@example.com", {"daily": 0}),
    ("x@example.com", {"daily": 5001}), ("x@example.com", {"role": "root"}), ("x@example.com", {"status": ""}), ("a%2Fb@example.com", {})])
def test_admin_input_is_checked(env, email, body):
    r = env[0].put(f"/api/admin/users/{email}", json={"role": "user", "status": "active", **body}, headers=h("boss"))
    assert r.status_code in (400, 404, 422) and len(env[1]["allowed"]) == 3


def test_local_mode_has_no_admin():
    cl = TestClient(main.app, base_url="http://localhost")
    assert cl.get("/api/me").json() == {"email": None, "role": "user", "quota": None}
    assert cl.get("/api/admin/users").status_code == cl.delete("/api/admin/users/io@example.com").status_code == 404


def test_local_mode_has_no_limit(monkeypatch):
    monkeypatch.setattr(cloud, "PER_ADDRESS", 0)
    monkeypatch.setattr(cloud, "PER_USER", 0)
    cl = TestClient(main.app, base_url="http://localhost")
    assert cl.get("/").status_code == cl.get("/api/assets").status_code == 200


def test_strangers_never_reach_the_vault(env):
    cl, docs = env
    for head in ({}, {"Authorization": "Bearer x"}, h(key=OTHER), h(email_verified=False), h(exp=1)):
        assert cl.get("/api/assets", headers=head).status_code in (401, 403)
    assert docs["asked"] == []
    assert cl.get("/api/assets", headers=h("altri")).status_code == 403  # a real Google account nobody allowed
    assert docs["store"] == 0 and docs["lookups"] == []


def test_unknown_key_ids_do_not_download_keys_every_time(env, monkeypatch):
    jwk = {**jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True), "kid": "k", "use": "sig"}
    downloads = []
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda self, *a, **k: downloads.append(1) or io.BytesIO(json.dumps({"keys": [jwk]}).encode()))
    monkeypatch.setattr(cloud, "_jwks", jwt.PyJWKClient(cloud._jwks.uri, lifespan=3600))
    assert [env[0].get("/api/assets", headers=h(kid=f"x{i}")).status_code for i in range(10)] == [401] * 10
    assert env[0].get("/api/assets", headers=h()).status_code == 200 and len(downloads) == 1


# ------------------------------------------------------------------ tickets
def report(cl, isin=ISIN, who="u1"):
    return cl.post("/api/tickets", json={"isin": isin}, headers=h(who))


@pytest.fixture
def quotes(monkeypatch):
    """Symbols with a quote; `found` is what the search by ISIN answers."""
    q = type("Q", (), {"known": set(), "found": {}, "searched": []})
    monkeypatch.setattr(prices, "_load_quote", lambda s, force=False: {"last": 1.0, "currency": "EUR"} if s in q.known else None)
    monkeypatch.setattr(prices, "resolve", lambda i: q.searched.append(i) or [{"symbol": s} for s in q.found.get(i, [])])
    monkeypatch.setattr(prices, "bond_candidates", lambda *a: [])
    return q


def test_a_ticket_is_created_once_and_says_nothing_about_who_asked(env, quotes):
    cl, docs = env
    assert report(cl, " us0378331005 ").json() == {"isin": ISIN, "status": "open", "symbol": None, "new": True}
    first = json.dumps(docs["tickets"])
    for who in ("u1", "u2"):  # asked again by the same person and by another: same answer, same single ticket
        assert report(cl, who=who).json() == {"isin": ISIN, "status": "open", "symbol": None, "new": False} and json.dumps(docs["tickets"]) == first
    fields = docs["tickets"][ISIN]["fields"]
    assert set(fields) == {"status", "tries", "created"} and len(fields["created"]["stringValue"]) == 10  # a day, not a time
    cl.post("/api/admin/tickets/retry", headers=h("boss"))
    everything = json.dumps(docs["tickets"]) + "".join(docs["bodies"]) + cl.get("/api/admin/tickets", headers=h("boss")).text
    assert not any(x in everything for x in ("example.com", "u1", "u2", "boss"))
    assert docs["store"] == 0  # no portfolio opened


@pytest.mark.parametrize("isin", ["", "US0378331006", "US037833100", "US03783310055", "U$0378331005", "../allowed/x", "US037833100\u0665"])
def test_a_wrong_isin_is_refused(env, isin):
    assert report(env[0], isin).status_code == 400 and env[1]["ticket_calls"] == []
    assert env[0].put("/api/admin/tickets/US0378331006", json={"symbol": None}, headers=h("boss")).status_code == 400


def test_who_may_not_enter_never_reaches_the_tickets(env):
    cl, docs = env
    docs["allowed"]["io@example.com"] = entry(status="blocked")
    assert report(cl).status_code == report(cl, who="altri").status_code == 403 and docs["ticket_calls"] == []


def test_tickets_per_user_and_day(env, monkeypatch):
    cl, docs = env
    monkeypatch.setattr(cloud, "PER_USER_TICKETS", 2)
    assert [report(cl).status_code for _ in range(3)] == [200, 200, 429]
    assert report(cl, who="u2").status_code == 200


def test_two_users_create_the_same_ticket_together(env, monkeypatch):
    cl, docs = env
    real, seen = cloud.get_ticket, []

    def late(token, isin):
        seen.append(isin)
        if len(seen) > 1:
            return real(token, isin)
        cloud._firestore("POST", token, "/tickets", params={"documentId": isin}, json={"fields": {
            "status": {"stringValue": "open"}, "tries": {"integerValue": "0"}, "created": {"stringValue": "2026-01-01"}}})
        return None
    monkeypatch.setattr(cloud, "get_ticket", late)
    r = report(cl).json()
    assert (r["status"], r["new"]) == ("open", False) and docs["tickets"][ISIN]["fields"]["created"]["stringValue"] == "2026-01-01"


def retry(cl):
    return cl.post("/api/admin/tickets/retry", headers=h("boss"))


def test_retry_solves_a_ticket_and_the_user_gets_the_symbol(env, quotes):
    cl, docs = env
    report(cl), report(cl, ISIN2)
    quotes.found[ISIN] = ["ABC.MI"]
    quotes.known.add("BIT:" + ISIN2)
    out = {t["isin"]: t for t in retry(cl).json()}
    assert set(out[ISIN]) == {"isin", "status", "tries", "created", "last_try", "symbol"}
    assert (out[ISIN]["status"], out[ISIN]["symbol"], out[ISIN]["tries"]) == ("done", "ABC.MI", 1)
    assert out[ISIN2]["symbol"] == "BIT:" + ISIN2 and quotes.searched == [ISIN]
    assert report(cl).json() == {"isin": ISIN, "status": "done", "symbol": "ABC.MI", "new": False}


def test_third_failure_goes_to_the_admin(env, quotes, slow):
    cl, docs = env
    boss = h("boss")
    me = lambda: cl.get("/api/me", headers=boss).json()["tickets"]
    report(cl)
    assert me() == 0
    for tries, status in ((1, "open"), (2, "open"), (3, "manual")):
        for _ in range(2):  # at once again: nothing is tried
            t = cl.post("/api/admin/tickets/retry", headers=boss).json()[0]
            assert (t["tries"], t["status"], t["symbol"]) == (tries, status, None)
        assert len(quotes.searched) == tries
        slow[0] += 20 * 3600 + 1
    cl.post("/api/admin/tickets/retry", headers=boss)
    assert len(quotes.searched) == 3 and me() == 1
    assert "tickets" not in cl.get("/api/me", headers=h()).json()


def test_retry_tries_ten_at_most_and_stops_when_slow(env, quotes, slow, monkeypatch):
    cl, docs = env
    fields = {"status": {"stringValue": "open"}, "tries": {"integerValue": "0"}, "created": {"stringValue": "2026-01-01"}}
    for i in range(14):
        docs["tickets"][f"XX{i:010d}"] = {"name": f"x/tickets/XX{i:010d}", "fields": fields, "updateTime": "0"}
    assert len(retry(cl).json()) == 14 and len(quotes.searched) == 10
    retry(cl)
    assert len(quotes.searched) == len(set(quotes.searched)) == 14  # the ones left out come first
    slow[0] += 21 * 3600
    monkeypatch.setattr(importer, "find_symbol", lambda i: slow.__setitem__(0, slow[0] + 25) or quotes.searched.append(i) or "")
    retry(cl)
    assert len(quotes.searched) == 14 + 3


def test_retry_never_undoes_what_the_admin_did_meanwhile(env, quotes, monkeypatch):
    cl, docs = env
    report(cl), report(cl, ISIN2)
    boss = token("boss")

    def find(isin):
        cloud.set_ticket(boss, ISIN, "ABC.MI") if isin == ISIN else cloud.remove_ticket(boss, ISIN2)
        return ""
    monkeypatch.setattr(importer, "find_symbol", find)
    assert [(t["isin"], t["status"], t["symbol"]) for t in retry(cl).json()] == [(ISIN, "done", "ABC.MI")] and set(docs["tickets"]) == {ISIN}
    with cloud._retrying:  # another window is at it: only the list
        assert len(retry(cl).json()) == 1


def test_admin_closes_reopens_and_removes(env, quotes):
    cl, docs = env
    boss, url = h("boss"), "/api/admin/tickets/" + ISIN
    put = lambda s: cl.put(url, json={"symbol": s}, headers=boss)
    quotes.known.add("ABC.MI")
    assert put("ABC.MI").status_code == 404  # no such ticket
    report(cl)
    retry(cl)
    assert put("NIENTE.MI").status_code == put("").status_code == put("A/B").status_code == 422 and "quotazione" in put("X").json()["detail"]
    assert cl.put(url, json={}, headers=boss).status_code == 422 and docs["tickets"][ISIN]["fields"]["status"]["stringValue"] == "open"
    assert (put(" abc.mi ").json()["status"], put("ABC.MI").json()["symbol"]) == ("done", "ABC.MI")
    t = put(None).json()
    assert (t["status"], t["tries"], t["symbol"], t["last_try"]) == ("open", 0, None, None)  # it can be tried at once
    assert cl.delete(url, headers=boss).json() == {"ok": True} and docs["tickets"] == {}


def test_list_order(env):
    cl, docs = env
    for isin, status, day in (("A", "done", "03"), ("B", "open", "01"), ("C", "open", "02"), ("D", "manual", "01")):
        docs["tickets"][isin] = {"name": "x/tickets/" + isin, "updateTime": "0", "fields": {
            "status": {"stringValue": status}, "tries": {"integerValue": "1"}, "created": {"stringValue": "2026-01-" + day}}}
    assert [t["isin"] for t in cl.get("/api/admin/tickets", headers=h("boss")).json()] == ["D", "C", "B", "A"]


def test_badge_is_cached_refreshed_after_a_change_and_never_blocks_the_login(env, quotes):
    cl, docs = env
    boss = h("boss")
    me = lambda: cl.get("/api/me", headers=boss).json()
    report(cl)
    docs["tickets"][ISIN]["fields"]["status"] = {"stringValue": "manual"}
    n = len(docs["ticket_calls"])
    assert [me()["tickets"], me()["tickets"]] == [1, 1] and len(docs["ticket_calls"]) == n + 1
    cl.put("/api/admin/tickets/" + ISIN, json={"symbol": None}, headers=boss)
    assert me()["tickets"] == 0
    cl.delete("/api/admin/tickets/" + ISIN, headers=boss)
    docs["tickets_down"] = httpx.Response(403)  # rules not published yet
    assert me()["role"] == "admin" and "tickets" not in me()


def solved(docs, isin, symbol):
    docs["tickets"][isin] = {"name": "x/tickets/" + isin, "updateTime": "0", "fields": {
        "status": {"stringValue": "done"}, "tries": {"integerValue": "1"}, "symbol": {"stringValue": symbol}}}


def test_new_asset_uses_the_solved_ticket(env):
    cl, docs = env
    add = lambda **k: cl.post("/api/assets", json={"name": "X", "isin": ISIN, **k}, headers=h()).json()
    assert add()["symbol"] == ""
    solved(docs, ISIN, "ABC.MI")
    assert add()["symbol"] == "ABC.MI"
    n = len(docs["ticket_calls"])
    assert add(symbol="MIO.DE")["symbol"] == "MIO.DE" and add(price_source="manual", manual_price=5)["symbol"] == "" and len(docs["ticket_calls"]) == n
    solved(docs, ISIN, "BIT:" + ISIN)
    assert add()["price_mult"] == 0.01
    docs["tickets_down"] = httpx.Response(403)
    assert add()["symbol"] == ""


def test_import_uses_the_solved_ticket(env, quotes, monkeypatch):
    cl, docs = env
    row = dict(name="X", instrument="ETF", currency="EUR", price=10.0, accrued=None, broker_symbol="", market="")
    solved(docs, ISIN, "ABC.MI"), solved(docs, ISIN2, "BIT:" + ISIN2)
    known = lambda i: main._ticket_symbol(type("R", (), {"state": type("S", (), {"caller": cloud.Caller("u1", token(), "io@example.com", "user")})}), i)
    share, bond = (importer._guess_asset({**row, "isin": i}, known) for i in (ISIN, ISIN2))
    assert (share["symbol"], share["price_source"], share["price_mult"]) == ("ABC.MI", "yahoo", 1.0)
    assert (bond["symbol"], bond["asset_class"], bond["price_mult"]) == ("BIT:" + ISIN2, "Obbligazionario", 0.01)
    n = len(docs["ticket_calls"])
    quotes.found[ISIN] = ["ALTRO.MI"]
    assert importer._guess_asset({**row, "isin": ISIN}, known)["symbol"] == "ALTRO.MI" and len(docs["ticket_calls"]) == n
    # a whole import: an order for an unknown title added as new
    csv = f"Titolo;ISIN;Segno;Quantità eseguita;Prezzo medio;Data\nX;{ISIN};A;2;10;05/01/2026\n"
    r = cl.post("/api/import", data={"text": csv, "mapping": '{"X": "new"}', "preview": "false"}, headers=h())
    assert r.status_code == 200, r.text
    assert [(a["symbol"], a["price_source"]) for a in cl.get("/api/assets", headers=h()).json()] == [("ABC.MI", "yahoo")]


def test_local_mode_has_no_tickets():
    cl = TestClient(main.app, base_url="http://localhost")
    assert cl.post("/api/tickets", json={"isin": ISIN}).status_code == cl.post("/api/tickets", json={}).status_code == 404
    for r in main.admin.routes:
        for m in r.methods:
            assert cl.request(m, r.path.replace("{email}", "io@example.com").replace("{isin}", ISIN), json={"symbol": None}).status_code == 404
