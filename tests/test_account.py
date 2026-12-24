"""Deleting the account: real vault.py and cloud.py against a fake Firestore that applies firestore.rules to each commit."""
import base64
import json
import re
import time

import httpx
import jwt
import pytest

from app import cloud, main, vault
from test_cloud import entry, env, h  # noqa: F401 (fixture)

REAL = vault.load, vault.save
ROOT = "projects/demo/databases/(default)/documents/"


@pytest.fixture
def fire(env, monkeypatch):
    cl, docs = env
    monkeypatch.setattr(vault, "load", REAL[0])
    monkeypatch.setattr(vault, "save", REAL[1])
    monkeypatch.setenv("DATA_KEY", base64.b64encode(bytes(range(32))).decode())
    vault._cache.clear()
    others, store = cloud._http._transport.handler, {}
    docs.update(store=store, commits=[], fail=None)

    def may_delete(name, uid, email):
        me = docs["allowed"].get(email)
        if me not in (entry(), entry("admin")):  # missing or blocked
            return False
        if name.startswith("users/"):
            return name.split("/")[1] == uid
        return name.startswith("allowed/") and (me == entry("admin")) != (name == "allowed/" + email)

    def google(req):
        if not req.url.path.endswith((":batchGet", ":commit")):
            return others(req)
        c = jwt.decode(req.headers["authorization"][7:], options={"verify_signature": False})
        uid, email, body = c["sub"], c["email"].lower(), json.loads(req.content)
        if req.url.path.endswith(":batchGet"):
            assert all((n + "/").startswith(f"{ROOT}users/{uid}/") for n in body["documents"])
            return httpx.Response(200, json=[{"found": store[n]} if n in store else {"missing": n} for n in body["documents"]])
        gone = [w["delete"].removeprefix(ROOT) for w in body["writes"] if "delete" in w]
        docs["commits"].append(gone)
        fail = docs["fail"] if gone else None
        if isinstance(fail, httpx.Response):
            return fail
        if not all(may_delete(n, uid, email) for n in gone):  # one refusal stops the whole commit
            return httpx.Response(403)
        for w in body["writes"]:
            if "updateTime" in w.get("currentDocument", {}) and store.get(w["update"]["name"], {}).get("updateTime") != w["currentDocument"]["updateTime"]:
                return httpx.Response(400, json={"error": {"status": "FAILED_PRECONDITION"}})
        for w in body["writes"]:
            if "update" in w:
                store[w["update"]["name"]] = {**w["update"], "updateTime": str(time.time_ns())}
        for n in gone:
            store.pop(ROOT + n, None)
            docs["allowed"].pop(n.removeprefix("allowed/"), None)
        if fail == "lost answer":
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json={})

    monkeypatch.setattr(cloud, "_http", httpx.Client(transport=httpx.MockTransport(google)))
    yield cl, docs
    vault._cache.clear()


def fill(cl, *who):
    for u in who:
        assert cl.post("/api/assets", json={"name": "Mio " + u}, headers=h(u)).status_code == 200


def mine(docs, uid):
    return [n for n in docs["store"] if (n + "/").startswith(f"{ROOT}users/{uid}/")]


def delete(cl, who="u1", ago=60, **kw):
    return cl.delete("/api/account", headers=h(who, auth_time=int(time.time()) - ago, **kw))


def test_user_deletes_only_their_own_data_and_entry(fire):
    cl, docs = fire
    fill(cl, "u1", "u2")
    before = {n: docs["store"][n] for n in mine(docs, "u2")}
    assert len(mine(docs, "u1")) > 1 and any(k[0] == "u1" for k in vault._cache)
    assert delete(cl).json() == {"access_removed": True}
    assert docs["store"] == before and set(docs["allowed"]) == {"due@example.com", "capo@example.com"}
    assert not any(k[0] == "u1" for k in vault._cache) and "io@example.com" not in cloud._seen
    assert all(n == "allowed/io@example.com" or n.split("/")[:2] == ["users", "u1"] for n in docs["commits"][-1])
    assert cl.get("/api/assets", headers=h()).status_code == 403  # at once, not after the five minutes of the cache
    assert [a["name"] for a in cl.get("/api/assets", headers=h("u2")).json()] == ["Mio u2"]


def test_nothing_in_the_request_can_name_another_user(fire):
    cl, docs = fire
    fill(cl, "u1", "u2")
    assert cl.request("DELETE", "/api/account?uid=u2&email=due@example.com", json={"uid": "u2", "email": "due@example.com"}, headers=h()).status_code == 200
    assert mine(docs, "u2") and not mine(docs, "u1") and "due@example.com" in docs["allowed"]
    assert cl.delete("/api/account/u2", headers=h("u2")).status_code == 404 and mine(docs, "u2")


def test_admin_keeps_the_entry_and_finds_an_empty_portfolio(fire):
    cl, docs = fire
    fill(cl, "boss", "u1")
    assert delete(cl, "boss").json() == {"access_removed": False}
    assert not mine(docs, "boss") and mine(docs, "u1") and docs["allowed"]["capo@example.com"] == entry("admin")
    assert cl.get("/api/assets", headers=h("boss")).json() == []


def test_new_user_without_data_can_leave(fire):
    assert delete(fire[0]).status_code == 200 and "io@example.com" not in fire[1]["allowed"]


def test_tables_unknown_to_this_version_are_deleted_too(fire, monkeypatch):
    cl, docs = fire
    fill(cl, "u1")
    monkeypatch.setattr(main.db, "TABLES", ("settings",))
    assert delete(cl).status_code == 200 and not mine(docs, "u1")


@pytest.mark.parametrize("change,code", [
    ({"email_verified": False}, 403), ({"email": "altri@example.com"}, 403), ({"ago": 301}, 428), ({"ago": 86400}, 428), ({"exp": 1}, 401)])
def test_who_may_not_delete(fire, change, code):
    cl, docs = fire
    fill(cl, "u1")
    store, allowed = dict(docs["store"]), dict(docs["allowed"])
    commits = len(docs["commits"])
    assert delete(cl, **change).status_code == code
    assert (docs["store"], docs["allowed"], len(docs["commits"])) == (store, allowed, commits)


def test_blocked_user_deletes_nothing(fire):
    cl, docs = fire
    fill(cl, "u1")
    docs["allowed"]["io@example.com"] = entry(status="blocked")
    # still in the cache as active: the rules refuse the whole commit, then the cache is read again
    assert [delete(cl).status_code, delete(cl).status_code] == [503, 403]
    assert mine(docs, "u1") and docs["allowed"]["io@example.com"] == entry(status="blocked")


def test_user_made_admin_a_moment_ago_does_not_lose_the_entry(fire):
    cl, docs = fire
    fill(cl, "u1")
    docs["allowed"]["io@example.com"] = entry("admin")
    assert delete(cl).status_code == 503 and mine(docs, "u1")
    assert delete(cl).json() == {"access_removed": False} and docs["allowed"]["io@example.com"] == entry("admin")


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.Response(429), httpx.Response(403)])
def test_failure_deletes_nothing_and_can_be_retried(fire, answer):
    cl, docs = fire
    fill(cl, "u1")
    before = dict(docs["store"])
    docs["fail"] = answer
    assert delete(cl).status_code == 503
    assert docs["store"] == before and "io@example.com" in docs["allowed"]
    assert len(cl.get("/api/assets", headers=h()).json()) == 1
    docs["fail"] = None
    assert delete(cl).status_code == 200 and not mine(docs, "u1")


def test_lost_answer_does_not_claim_that_nothing_happened(fire):
    cl, docs = fire
    fill(cl, "u1")
    docs["fail"] = "lost answer"
    res = delete(cl)
    assert res.status_code == 503 and "nulla" not in res.json()["detail"]
    assert delete(cl).status_code == 403 and not mine(docs, "u1")  # the page then offers to delete the login


def test_old_window_cannot_write_the_data_back(fire):
    cl, docs = fire
    fill(cl, "boss")
    who = h("boss")["Authorization"][7:]
    tables, state = vault.load("boss", who)
    assert delete(cl, "boss").status_code == 200
    with pytest.raises(main.HTTPException) as e:
        vault.save("boss", who, {**tables, "assets": []}, state)
    assert e.value.status_code == 409 and not mine(docs, "boss")


def test_delete_is_limited_apart_from_the_data_calls(fire, monkeypatch):
    cl, docs = fire
    monkeypatch.setattr(cloud, "PER_USER_DAY", 1)
    monkeypatch.setattr(cloud, "PER_CONTROL", 2)
    assert [cl.get("/api/assets", headers=h()).status_code for _ in range(2)] == [200, 429]
    assert [delete(cl, ago=999).status_code for _ in range(3)] == [428, 428, 429]
    assert cl.delete("/api/account").status_code == 401


def test_other_sessions_end_after_a_password_change(fire, monkeypatch):
    cl, docs = fire
    now = int(time.time())
    old, new = h(auth_time=now - 500), h(auth_time=now - 10)
    assert cl.get("/api/me", headers=old).status_code == 200
    docs["account"] = {"localId": None, "validSince": str(now - 10)}  # Firebase sets it when the password changes
    assert cl.get("/api/me", headers=new).status_code == 200  # login repeated in the same second
    assert cl.get("/api/me", headers=old).status_code == 401
    other = h(auth_time=now - 600)
    docs["account"] = {"localId": None}
    assert cl.get("/api/me", headers=other).status_code == 200
    docs["account"] = {"localId": None, "validSince": str(now)}
    assert cl.get("/api/me", headers=other).status_code == 200  # checked a moment ago
    monkeypatch.setattr(cloud, "RECHECK", 0)
    assert cl.get("/api/me", headers=other).status_code == 401


def test_local_mode_has_no_account_to_delete():
    from fastapi.testclient import TestClient
    assert TestClient(main.app, base_url="http://127.0.0.1").delete("/api/account").status_code == 404


def test_rules_let_only_the_owner_delete():
    rules = re.sub(r"//.*", "", open("firestore.rules", encoding="utf-8").read())
    assert re.findall(r"delete[^;]*", rules) == [
        "delete: if owner(uid)", "delete: if owner(uid)",
        "delete: if (admin() && email != me())\n                    || (member() && email == me() && myEntry().role == 'user')",
        "delete: if admin()"]


def test_page_uses_the_google_logo_and_a_strict_policy(env):
    cl, _ = env
    page = cl.get("/static/account.js")
    assert page.status_code == cl.get("/static/google-g.svg").status_code == 200
    script = next(d for d in page.headers["content-security-policy"].split("; ") if d.startswith("script-src"))
    assert "unsafe" not in script


def test_password_login_is_shown_only_on_request(env, monkeypatch):
    assert env[0].get("/api/config").json()["passwords"] is False
    monkeypatch.setattr(cloud, "PASSWORDS", True)
    assert env[0].get("/api/config").json()["passwords"] is True
