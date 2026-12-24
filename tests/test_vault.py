"""Encrypted storage against a fake Firestore that speaks batchGet and commit."""
import base64
import json

import httpx
import pytest
from fastapi import HTTPException

from app import cloud, vault

ROOT = "projects/demo/databases/(default)/documents/users/"
DATA = {"assets": [{"id": 1, "name": "Segretissimo"}], "transactions": [{"id": 1, "price": 10.5}], "settings": []}


class Store:
    def __init__(self):
        self.docs, self.calls, self.bodies, self.clock, self.fail, self.before_get = {}, [], [], 0, None, None

    def __call__(self, req):
        body = json.loads(req.content)
        self.bodies.append(req.content)
        if self.fail:
            return self.fail
        assert req.method == "POST" and req.url.path.startswith("/v1/projects/demo/databases/(default)/documents:")
        uid = req.headers["authorization"].removeprefix("Bearer token-")
        if req.url.path.endswith(":batchGet"):
            names = body["documents"]
            if self.before_get:
                self.before_get(names)
            self.calls.append(("get", [n.removeprefix(ROOT) for n in names]))
            if not all(self.mine(n, uid) for n in names):
                return httpx.Response(403)
            return httpx.Response(200, json=[{"found": self.docs[n]} if n in self.docs else {"missing": n} for n in reversed(names)])
        writes = body["writes"]
        self.calls.append(("commit", [w["update"]["name"].removeprefix(ROOT) for w in writes]))
        if not all(self.mine(w["update"]["name"], uid) for w in writes):
            return httpx.Response(403)
        for w in writes:
            pre, old = w.get("currentDocument", {}), self.docs.get(w["update"]["name"])
            if pre.get("exists") is False and old:
                return httpx.Response(409, json={"error": {"status": "ALREADY_EXISTS"}})
            if "updateTime" in pre and (not old or old["updateTime"] != pre["updateTime"]):
                return httpx.Response(400, json={"error": {"status": "FAILED_PRECONDITION"}})
        self.clock += 1
        for w in writes:
            self.docs[w["update"]["name"]] = {**w["update"], "updateTime": f"t{self.clock}"}
        return httpx.Response(200, json={"commitTime": f"t{self.clock}"})

    def mine(self, name, uid):
        return (name + "/").startswith(f"{ROOT}{uid}/")

    def blob(self, path):
        return self.docs[ROOT + path]["fields"]["data"]


@pytest.fixture
def store(monkeypatch):
    s = Store()
    monkeypatch.setattr(cloud, "PROJECT", "demo")
    monkeypatch.setattr(cloud, "_http", httpx.Client(transport=httpx.MockTransport(s)))
    monkeypatch.setenv("DATA_KEY", base64.b64encode(bytes(range(32))).decode())
    vault._cache.clear()
    yield s
    vault._cache.clear()


def put(uid="a", data=DATA):
    vault.save(uid, f"token-{uid}", data, vault.load(uid, f"token-{uid}")[1])


def get(uid="a"):
    return vault.load(uid, f"token-{uid}")


def fails(code, f, *a):
    with pytest.raises(HTTPException) as e:
        f(*a)
    assert e.value.status_code == code
    return e.value.detail


@pytest.mark.parametrize("key", ["", "abc", "non base64!", base64.b64encode(b"x" * 16).decode()])
def test_bad_key_stops_the_server(monkeypatch, key):
    monkeypatch.setenv("DATA_KEY", key)
    with pytest.raises(RuntimeError, match="DATA_KEY"):
        vault.check_config()


def test_new_user_and_round_trip(store):
    tables, state = get()
    assert tables == {} and state.version is None
    vault.save("a", "token-a", {"assets": [], "settings": []}, state)
    assert store.calls == [("get", ["a"])]  # nothing to store, nothing sent
    vault.save("a", "token-a", DATA, state)
    vault._cache.clear()
    assert get()[0] == {"assets": DATA["assets"], "transactions": DATA["transactions"]}


def test_only_changed_tables_are_written(store):
    put()
    tables, state = get()
    store.calls.clear()
    vault.save("a", "token-a", DATA, state)
    assert store.calls == []
    vault.save("a", "token-a", {**DATA, "transactions": []}, state)  # emptied: must be written, not skipped
    assert store.calls == [("commit", ["a", "a/data/transactions"])]
    vault._cache.clear()
    assert get()[0] == {"assets": DATA["assets"], "transactions": []}


def test_conflict_changes_nothing(store):
    new = get()[1]
    put()
    old = get()[1]
    put(data={**DATA, "assets": [{"id": 2}]})
    docs = dict(store.docs)
    for state in (new, old):
        assert "altra finestra" in fails(409, vault.save, "a", "token-a", {**DATA, "assets": []}, state)
    assert store.docs == docs and get()[0]["assets"] == [{"id": 2}]


def test_cache_avoids_reads_holds_no_plaintext_and_is_bounded(store, monkeypatch):
    put()
    store.calls.clear()
    get()
    assert store.calls == [("get", ["a"])]
    assert b"Segret" not in b"".join(b for _, b in vault._cache.values())
    vault._cache.clear()
    get(), get()
    assert [len(names) for _, names in store.calls] == [1, 1, 2, 1]
    monkeypatch.setattr(vault, "MAX_CACHE", 150)
    put("b")
    assert sum(len(b) for _, b in vault._cache.values()) <= 150 and get()[0]["assets"] == DATA["assets"]


def test_change_from_another_server_is_seen(store):
    put()
    stale = dict(vault._cache)
    put(data={**DATA, "assets": [{"id": 9}]})
    vault._cache.clear()
    vault._cache.update(stale)
    assert get()[0]["assets"] == [{"id": 9}]


def test_save_between_the_two_reads_is_retried(store):
    put()
    vault._cache.clear()

    def other_window(names):
        if len(names) > 1:
            store.before_get = None
            put(data={**DATA, "assets": [{"id": 3}]})
            vault._cache.clear()
    store.before_get = other_window
    assert get()[0]["assets"] == [{"id": 3}]


def swap_user(s):
    s.blob("a/data/assets").update(s.blob("b/data/assets"))
    s.docs[ROOT + "a"]["fields"] = s.docs[ROOT + "b"]["fields"]
    s.blob("a/data/transactions").update(s.blob("b/data/transactions"))


def swap_table(s):
    revs = s.docs[ROOT + "a"]["fields"]["revs"]["mapValue"]["fields"]
    revs["assets"] = revs["transactions"]
    s.blob("a/data/assets").update(s.blob("a/data/transactions"))


def flip(at):
    def f(s):
        raw = bytearray(base64.b64decode(s.blob("a/data/assets")["bytesValue"]))
        raw[at] ^= 1
        s.blob("a/data/assets")["bytesValue"] = base64.b64encode(raw).decode()
    return f


def rollback(s):
    old = dict(s.blob("a/data/assets"))
    put(data={**DATA, "assets": []})
    s.blob("a/data/assets").update(old)


@pytest.mark.parametrize("attack", [
    swap_user, swap_table, flip(0), flip(5), flip(-1), rollback,
    lambda s: s.docs.pop(ROOT + "a/data/assets"),
    lambda s: s.blob("a/data/assets").update(bytesValue=""),
    lambda s: s.docs[ROOT + "a"].update(fields={})],
    ids=["other user", "other table", "version", "nonce", "tag", "rollback", "missing table", "empty blob", "empty meta"])
def test_wrong_documents_fail_closed(store, attack):
    put("a"), put("b")
    attack(store)
    vault._cache.clear()
    assert "nulla è stato modificato" in fails(503, get)
    assert get("b")[0]["assets"] == DATA["assets"] and not any(uid == "a" for uid, _ in vault._cache)


def test_wrong_server_key_cannot_read(store, monkeypatch):
    put()
    monkeypatch.setenv("DATA_KEY", base64.b64encode(b"y" * 32).decode())
    fails(503, get)


def test_no_plaintext_leaves_the_server(store):
    put()
    sent = b"".join(store.bodies)
    blob = base64.b64decode(store.blob("a/data/assets")["bytesValue"])
    assert b"Segret" not in sent and b"10.5" not in sent and b"Segret" not in blob and b"\x1f\x8b\x08" not in blob[:16]
    put(data={**DATA, "assets": []})
    put()
    assert base64.b64decode(store.blob("a/data/assets")["bytesValue"])[1:13] != blob[1:13]  # a fresh nonce each time


def test_rules_keep_users_apart_even_with_a_wrong_uid(store):
    put()
    fails(503, vault.load, "a", "token-b")


@pytest.mark.parametrize("answer,load_code,save_code", [
    (httpx.Response(403), 503, 503), (httpx.Response(500), 503, 503), (httpx.Response(429), 503, 503),
    (httpx.Response(404, json=[{"error": {"message": "The database (default) does not exist for project demo"}}]), 503, 503),
    (httpx.Response(404, json={"error": {"message": f"No document to update: {ROOT}a"}}), 503, 409)])
def test_firestore_errors(store, answer, load_code, save_code):
    put()
    state = get()[1]
    store.fail = answer
    fails(load_code, get)
    fails(save_code, vault.save, "a", "token-a", {**DATA, "assets": []}, state)
    store.fail = None
    assert get()[0]["assets"] == DATA["assets"]


def test_too_large_is_refused_before_sending(store, monkeypatch):
    state = get()[1]
    monkeypatch.setattr(vault, "MAX_RAW", 5)
    fails(413, vault.save, "a", "token-a", DATA, state)
    monkeypatch.setattr(vault, "MAX_RAW", 10 ** 6)
    monkeypatch.setattr(vault, "MAX_DOC", 50)
    fails(413, vault.save, "a", "token-a", DATA, state)
    assert store.docs == {}
