"""Cloud mode with a throwaway signing key and a fake Firestore: no account needed."""
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import cloud, main

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(uid="u1", key=KEY, **kw):
    now = int(time.time())
    c = {"sub": uid, "aud": "demo", "iss": "https://securetoken.google.com/demo", "iat": now, "exp": now + 3600,
         "email": "io@example.com", "email_verified": True, **kw}
    return jwt.encode(c, key, algorithm="RS256", headers={"kid": "k"})


@pytest.fixture
def env(monkeypatch):
    docs = {}

    def firestore(req):
        path = req.url.path
        uid = path.rsplit("/", 1)[1]
        who = jwt.decode(req.headers["authorization"][7:], options={"verify_signature": False})["sub"]
        if who != uid:
            return httpx.Response(403)
        if req.method == "GET":
            return httpx.Response(200, json=docs[uid]) if uid in docs else httpx.Response(404, json={})
        q = req.url.params
        ok = q["currentDocument.updateTime"] == docs[uid]["updateTime"] if "currentDocument.updateTime" in q else uid not in docs
        if not ok:
            return httpx.Response(400, json={"error": {"status": "FAILED_PRECONDITION"}})
        docs[uid] = {**json.loads(req.content), "updateTime": str(time.time_ns())}
        docs.setdefault("writes", []).append(uid)
        return httpx.Response(200, json=docs[uid])

    monkeypatch.setattr(cloud, "PROJECT", "demo")
    monkeypatch.setattr(cloud, "API_KEY", "x")
    monkeypatch.setattr(cloud, "ALLOWED", {"io@example.com"})
    monkeypatch.setattr(cloud, "_http", httpx.Client(transport=httpx.MockTransport(firestore)))
    monkeypatch.setattr(cloud._jwks, "get_signing_key_from_jwt", lambda t: type("K", (), {"key": KEY.public_key()}))
    return TestClient(main.app, base_url="https://app.example"), docs


def h(*a, **k):
    return {"Authorization": "Bearer " + token(*a, **k)}


@pytest.mark.parametrize("kw,code", [
    ({}, 200), ({"key": OTHER}, 401), ({"aud": "altro"}, 401), ({"iss": "https://evil"}, 401), ({"exp": 1}, 401),
    ({"email": "altri@example.com"}, 403), ({"email_verified": False}, 403)])
def test_who_may_enter(env, kw, code):
    assert env[0].get("/api/assets", headers=h(**kw)).status_code == code


def test_every_data_route_needs_login(env):
    for r in main.api.routes:
        for m in r.methods:
            res = env[0].request(m, r.path.replace("{aid}", "1").replace("{tid}", "1").replace("{date}", "2026-01-01"))
            assert res.status_code == 401, r.path


def test_data_is_saved_per_user_and_reads_do_not_write(env):
    cl, docs = env
    assert cl.post("/api/assets", json={"name": "Mio"}, headers=h()).json()["id"] == 1
    assert [a["name"] for a in cl.get("/api/assets", headers=h()).json()] == ["Mio"]
    assert cl.get("/api/assets", headers=h("u2")).json() == []
    assert docs["writes"] == ["u1"]


def test_concurrent_change_is_not_overwritten(env, monkeypatch):
    cl, docs = env
    cl.post("/api/assets", json={"name": "Uno"}, headers=h())
    real = cloud.save
    monkeypatch.setattr(cloud, "save", lambda u, t, d, v: real(u, t, d, "vecchia"))
    assert cl.post("/api/assets", json={"name": "Due"}, headers=h()).status_code == 409
    assert len(cl.get("/api/assets", headers=h()).json()) == 1


def test_incomplete_settings_stop_the_server(monkeypatch):
    monkeypatch.setattr(cloud, "PROJECT", "demo")
    monkeypatch.setattr(cloud, "ALLOWED", set())
    with pytest.raises(RuntimeError):
        cloud.check_config()
