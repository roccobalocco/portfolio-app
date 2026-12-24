"""First access and sample portfolio, with invented data and no network."""
import csv
import io
import json

import pytest
from test_cloud import env, h  # noqa: F401
from test_import import HEAD, cl, order, xlsx  # noqa: F401

from app import analytics, db, demo, exposure, prices

OWN = {"name": "Mio", "price_source": "fixed", "manual_price": 100}


def settings(cl, **kw):
    r = cl.get("/api/settings", **kw).json()
    return r["welcome"], r["demo"]


def test_sample_data():
    by = {a["symbol"]: a for a in demo.DATA["assets"]}
    assert len(by) == 3 and sum(demo.DATA["strategy"]["targets"].values()) == 100
    assert set(demo.DATA["strategy"]["targets"]) == {a["region"] for a in by.values()}
    for a in by.values():
        assert a["name"].endswith("(esempio)") and all(q == int(q) and p > 0 for _, _, q, p in a["transactions"])
        assert a["transactions"] == sorted(a["transactions"])
    assert "Yahoo" in demo.DATA["source"] and "consiglio" in demo.DATA["about"]


def test_load_use_and_remove(cl):
    before = cl.get("/api/export").json()
    assert settings(cl) == (True, False)
    assert cl.post("/api/demo").status_code == 200
    assert settings(cl) == (False, True)
    p = cl.get("/api/portfolio").json()
    assert p["demo"] and len(p["positions"]) == 3 and all(x["qty"] > 0 and x["cost"] > 0 for x in p["positions"]) and p["totals"]["income"] > 0
    share = cl.get("/api/share").json()
    assert share["name"].startswith("esempio-") and all("(esempio)" in r[0] for r in list(csv.reader(io.StringIO(share["csv"]), delimiter=";"))[1:])
    assert "(esempio)" in cl.get("/api/transactions.csv").text
    assert cl.post("/api/demo").status_code == 409                                     # never twice
    # what the user does meanwhile: a desired allocation of their own, a payment of the sample skipped
    mine = {"name": "Mia", "targets": {"Mondo sviluppato": 100}}
    assert cl.put("/api/strategies", json=[*cl.get("/api/settings").json()["strategies"], mine]).status_code == 200
    cl.post("/api/income/skip", json={"asset_id": p["positions"][0]["id"], "key": "2026-08-19"})
    for _ in range(2):                                                                 # another window may ask again
        assert cl.delete("/api/demo").status_code == 200
    after = cl.get("/api/export").json()
    assert {k: v for k, v in after.items() if k != "settings"} == {k: v for k, v in before.items() if k != "settings"}
    assert {s["key"]: json.loads(s["value"]) for s in after["settings"]} == {"welcome": True, "strategies": [mine]}
    assert settings(cl) == (False, False)                                              # not asked again
    assert not cl.get("/api/portfolio").json()["demo"]
    assert cl.post("/api/demo").status_code == 200                                     # but it can be loaded again


def test_refused_when_the_account_has_data(cl):
    a = cl.post("/api/assets", json=OWN).json()["id"]
    assert settings(cl) == (False, False)
    before = cl.get("/api/export").json()
    assert cl.post("/api/demo").status_code == 409
    assert cl.get("/api/export").json() == before
    cl.post("/api/transactions", json={"asset_id": a, "date": "2026-01-05", "kind": "BUY", "quantity": 2, "price": 90})
    before = cl.get("/api/export").json()
    assert cl.post("/api/demo").status_code == 409 and cl.delete("/api/demo").status_code == 200
    assert cl.get("/api/export").json() == before


def test_own_data_never_mixes_with_the_sample(cl):
    cl.post("/api/demo")
    backup = cl.get("/api/export").json()
    a, t = backup["assets"][0], backup["transactions"][0]
    calls = [lambda: cl.post("/api/assets", json=OWN), lambda: cl.put(f"/api/assets/{a['id']}", json=OWN), lambda: cl.delete(f"/api/assets/{a['id']}"),
             lambda: cl.post(f"/api/assets/{a['id']}/price", json={"date": "2026-01-05", "price": 1}),
             lambda: cl.post("/api/transactions", json={**t, "id": None}), lambda: cl.put(f"/api/transactions/{t['id']}", json=t), lambda: cl.delete(f"/api/transactions/{t['id']}"),
             lambda: cl.post("/api/import", files={"files": ("a.xlsx", xlsx(HEAD, order()))}, data={"preview": "true"}),
             lambda: cl.post("/api/restore", json={"assets": []})]
    for c in calls:
        r = c()
        assert r.status_code == 409 and r.headers["X-Demo"] and "esempio" in r.json()["detail"]
    assert cl.get("/api/export").json() == backup
    # a backup made now is still a sample when it comes back
    cl.delete("/api/demo")
    assert cl.post("/api/restore", json=backup).status_code == 200 and settings(cl) == (False, True)
    cl.delete("/api/demo")
    broken = {**backup, "settings": [{"key": "demo", "value": '["x"]'}]}
    assert cl.post("/api/restore", json=broken).status_code == 400
    assert cl.post("/api/assets", json=OWN).status_code == 200


def test_payment_of_the_sample_goes_away_with_it(cl):
    cl.post("/api/demo")
    a = cl.get("/api/assets").json()[0]["id"]
    assert cl.post("/api/income/confirm", json=[{"asset_id": a, "key": "2026-08-19", "date": "2026-08-20", "net": 5}]).status_code == 200
    cl.delete("/api/demo")
    assert cl.get("/api/transactions").json() == [] and cl.get("/api/assets").json() == []


def test_answer_is_remembered(cl):
    assert settings(cl) == (True, False)
    assert cl.post("/api/welcome").status_code == 200
    assert settings(cl) == (False, False)


def test_without_prices_the_pages_still_work(cl, monkeypatch):
    def down(*a):
        raise OSError("offline")
    monkeypatch.setattr(prices, "_quote_one", down)
    monkeypatch.setattr(prices, "_fetch_one", down)
    with db.cache() as c:
        c.execute("DELETE FROM price_cache")
        c.execute("DELETE FROM cache_meta")
    assert settings(cl) == (True, False) and cl.get("/api/portfolio").json()["totals"]["value"] == 0
    assert cl.post("/api/demo").status_code == 200
    p = cl.get("/api/portfolio").json()
    assert p["totals"]["value"] == pytest.approx(p["totals"]["cost"]) and all(x["no_price"] for x in p["positions"])
    assert cl.delete("/api/demo").status_code == 200


def test_only_from_this_computer(cl):
    for path in ("/api/demo", "/api/welcome"):
        assert cl.post(path, headers={"Origin": "https://evil.example"}).status_code == 403
    assert settings(cl) == (True, False)


def test_online_one_call_one_write_and_only_for_oneself(env):
    cl, docs = env
    assert cl.post("/api/demo").status_code == 401
    assert cl.post("/api/demo", headers=h("estraneo")).status_code == 403              # logged in, not allowed
    assert settings(cl, headers=h()) == (True, False) and not docs["writes"]
    r = cl.post("/api/demo", headers=h())
    assert r.status_code == 200 and docs["writes"] == ["u1"] and int(r.headers["X-Quota-Used"]) == 2
    assert settings(cl, headers=h()) == (False, True) and settings(cl, headers=h("u2")) == (True, False)
    # ids start again from 1 in every request: the sample of one user never names the rows of another
    mine = cl.post("/api/assets", json=OWN, headers=h("u2")).json()["id"]
    assert cl.delete("/api/demo", headers=h("u2")).status_code == 200
    assert [a["id"] for a in cl.get("/api/assets", headers=h("u2")).json()] == [mine]
    # after the removal the ids are free again: the new assets are the user's
    cl.delete("/api/demo", headers=h())
    assert cl.post("/api/assets", json=OWN, headers=h()).json()["id"] == 1
    cl.delete("/api/demo", headers=h())
    assert [a["name"] for a in cl.get("/api/assets", headers=h()).json()] == ["Mio"]


def test_sample_funds_are_known_to_exposure_and_history():
    chain = {a["symbol"]: (analytics.auto_proxies(a), exposure.index_of(a["name"])) for a in demo.DATA["assets"]}
    assert chain["XDWD.DE"][0] == ["IWDA.AS"] and chain["XDWD.DE"][1][2] == "MSCI World"
    assert chain["EIMI.MI"][0] == ["EIMI.MI"] and chain["EIMI.MI"][1][2] == "MSCI Emerging Markets"
    assert chain["X03F.DE"][0] == ["XGLE.DE"]
