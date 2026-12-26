"""Efficient frontier: known solutions, limits and resampling. Invented prices, no network."""
import json

import numpy as np
import pandas as pd
import pytest

from app import frontier as F, lang, prices

NO, FULL = (lambda n: np.zeros(n)), (lambda n: np.ones(n))


def solve(mu, cov, lo=None, hi=None):
    mu, cov = np.array(mu, float), np.array(cov, float)
    n = len(mu)
    return F.corners(mu[None], cov[None], NO(n) if lo is None else np.array(lo, float),
                     FULL(n) if hi is None else np.array(hi, float))[::-1, 0]


def fake(n=6, years=20, seed=3):
    """Daily prices: one common factor plus own noise, volatility and drift growing with the position."""
    days = pd.bdate_range("2004-01-01", periods=int(years * 261))
    rng = np.random.default_rng(seed)
    common = rng.normal(0, 1, (len(days), 1))
    own = rng.normal(0, 1, (len(days), n))
    k = np.linspace(.3, 1.3, n)
    r = .00015 + .0001 * k + .01 * k * (.6 * common + .8 * own)
    return pd.DataFrame(100 * np.exp(np.cumsum(r, axis=0)), index=days, columns=[f"S{i}" for i in range(n)])


@pytest.fixture
def market(monkeypatch):
    def use(df):
        monkeypatch.setattr(prices, "closes", lambda syms, adjusted=True: df.reindex(columns=syms))
        return [{"chain": [s], "label": s, "weight": 1} for s in df.columns]
    return use


def test_two_assets_match_the_formula():
    s1, s2, c = .04, .01, .002
    C = solve([.10, .05], [[s1, c], [c, s2]])
    w = (s2 - c) / (s1 + s2 - 2 * c)
    assert C[0] == pytest.approx([w, 1 - w]) and C[-1] == pytest.approx([1, 0], abs=1e-6)
    cov, mu, rf = np.array([[s1, c], [c, s2]]), np.array([.10, .05]), .02
    z = np.linalg.solve(cov, mu - rf)
    assert F.best_sharpe(C, mu, cov, rf) == pytest.approx(z / z.sum())
    x = F.at_vol(C, cov, np.array([.15]))[0]
    assert x @ cov @ x == pytest.approx(.15 ** 2) and x[0] > w


def test_uncorrelated_assets_weigh_the_inverse_of_the_variance():
    var = np.array([.01, .02, .04, .08])
    assert solve([.02, .03, .05, .09], np.diag(var))[0] == pytest.approx(1 / var / (1 / var).sum())


def test_solver_is_optimal_on_random_and_degenerate_problems():
    """Every solution is certified by the duality gap of the convex problem."""
    rng = np.random.default_rng(5)
    for k in range(400):
        n = int(rng.integers(2, 14))
        A = rng.normal(size=(n + 3, n))
        if k % 4 == 0 and n > 2:
            A[:, 1] = A[:, 0]                          # identical assets
        cov = A.T @ A / n + np.eye(n) * 1e-6
        mu = rng.normal(size=n)
        if k % 3 == 0:
            mu = np.round(mu)                          # ties
        lo, hi = np.zeros(n), np.ones(n)
        if k % 2:
            hi[:] = max(1 / (n // 2), .15) if k % 5 else min(1, 1.3 / n)
            lo[0] = min(hi[0], .05)
        if k % 7 == 0:
            lo[-1] = hi[-1] = .1                       # a fixed weight
            hi[0] = 1
        C = solve(mu, cov, lo, hi)
        assert np.allclose(C.sum(axis=1), 1, atol=1e-7) and (C >= lo - 1e-9).all() and (C <= hi + 1e-9).all()
        assert (np.diff(C @ mu) > -1e-6).all() and (np.diff(F.variance(C, cov)) > -1e-6).all()
        d = np.diff(C, axis=0)
        for t in (0, .01, .1, 1, 10):
            slope, bend = ((C[:-1] @ cov - t * mu) * d).sum(axis=1), F.variance(d, cov)
            x = np.clip(np.divide(-slope, bend, out=np.zeros(len(d)), where=bend > 1e-15), 0, 1)
            X = np.vstack([C, C[:-1] + x[:, None] * d])
            w = X[np.argmin(F.variance(X, cov) / 2 - t * X @ mu)]
            # certificate of optimality: moving towards the best allowed portfolio for this gradient gains nothing
            g = cov @ w - t * mu
            order = np.argsort(g)
            room = (hi - lo)[order]
            best = lo.copy()
            best[order] += np.clip(1 - lo.sum() - (np.cumsum(room) - room), 0, room)
            assert g @ (w - best) < 1e-6 * (1 + t)


def test_equal_returns_leave_only_the_minimum_variance():
    C = solve([.05] * 3, np.diag([.01, .02, .04]))
    assert np.allclose(C, C[0], atol=1e-3)


def test_result_respects_limits_and_is_monotone(market):
    comps = market(fake())
    r = F.frontier(comps, min_w=.05, max_w=.4, limits={"S0": (0, .2)}, n=60)
    for line in (r["frontier"], r["resampled"]):
        assert 2 <= len(line) <= 25 and line[-1]["ret"] == max(p["ret"] for p in line)
        for p in line:
            w = p["weights"]
            assert sum(w.values()) == pytest.approx(1, abs=2e-3) and w.get("S0", 0) <= .2 + 1e-4
            assert all(.05 - 1e-4 <= w[f"S{i}"] <= .4 + 1e-4 for i in range(1, 6))
    for key in ("vol", "ret"):
        assert (np.diff([p[key] for p in r["frontier"]]) >= -1e-6).all()
    assert all(b["lo"] <= b["hi"] for b in r["band"]) and len(json.dumps(r)) < 40_000


def test_same_seed_same_result(market):
    comps = market(fake())
    a, b, c = (F.frontier(comps, n=40, seed=s) for s in (1, 1, 2))
    assert a == b and a["resampled"] != c["resampled"] and a["frontier"] == c["frontier"]


def test_resampled_weights_are_more_spread(market):
    r = F.frontier(market(fake()), n=100)
    spread = lambda line: np.mean([1 / sum(x * x for x in p["weights"].values()) for p in line])
    assert spread(r["resampled"]) > 1.05 * spread(r["frontier"])


def test_portfolios_never_beat_the_frontier(market):
    comps = market(fake())
    w = np.random.default_rng(0).dirichlet(np.ones(6) * .5, 40)
    ports = [{"name": f"P{i}", "weights": dict(zip([f"S{k}" for k in range(6)], x))} for i, x in enumerate(w)]
    r = F.frontier(comps, ports, n=30)
    assert len(r["portfolios"]) == 40 and all(p["gap"] >= -1e-6 and p["within_limits"] for p in r["portfolios"])
    best = r["references"]["max_sharpe"]
    assert all(p["sharpe"] <= best["sharpe"] + 1e-4 for p in r["portfolios"] + r["frontier"] + r["resampled"])
    again = F.frontier(comps, [{"name": "ottimo", "weights": best["weights"]}], n=30)["portfolios"][0]
    assert again["gap"] == pytest.approx(0, abs=1e-4) and again["similar"]


def test_portfolio_outside_the_limits_is_flagged(market):
    comps = market(fake())
    r = F.frontier(comps, [{"name": "A", "weights": {"S0": 1}}, {"name": "B", "weights": {"altro": 1}},
                           {"name": "C", "weights": {"S1": 60, "altro": 40}}], max_w=.3, n=0)
    a, c = r["portfolios"]
    assert not a["within_limits"] and a["gap"] is None and c["weights"] == {"S1": 1}
    assert any("B: nessuno" in x for x in r["warnings"]) and any("C: 40,0%" in x for x in r["warnings"])


def test_groups_become_one_asset(market):
    comps = market(fake())
    for c, g, w in zip(comps, "AABBCC", (3, 1, 1, 1, 0, 0)):
        c.update(group=g, weight=w)
    m, _, _ = F.monthly_returns(comps)
    alone, _, _ = F.monthly_returns([{k: v for k, v in c.items() if k != "group"} for c in comps])
    assert list(m) == ["A", "B", "C"] and np.allclose(m["A"], .75 * alone["S0"] + .25 * alone["S1"])
    r = F.frontier(comps, [{"name": "x", "weights": {"A": .5, "S2": .5}}], n=0)
    assert r["portfolios"][0]["weights"] == {"A": .5, "B": .5}


def test_warnings_translate_regions_but_not_names(market):
    df = fake(3)
    df["S1"] = df["S0"] * 2
    comps = market(df)
    names = ("Europa", "Stati Uniti", "Mio")
    by_region = [{**c, "group": n} for c, n in zip(comps, names)]
    by_asset = [{**c, "label": n} for c, n in zip(comps, names)]
    ports = [{"name": n, "weights": {"altro": 1}} for n in ("Attuale", "Europa")]
    en = lang.LANGS.index("en")
    said = [" ".join(lang.each(lambda: F.frontier(c, ports, n=0))[en]["warnings"]) for c in (by_region, by_asset)]
    assert "Europe and United States" in said[0] and "Europa and Stati Uniti" in said[1]
    assert all("Current:" in x and "Europa:" in x for x in said)
    for c, want in ((by_region, "Africa, Middle East"), (by_asset, "Africa, Medio Oriente")):
        def refused():
            with pytest.raises(ValueError) as e:
                F.frontier(c, n=0, limits={"Medio Oriente": (0, 1), "Africa": (0, 1)})
            return str(e.value)
        assert lang.each(refused)[en].endswith(want)


def test_shrinkage(market):
    df = fake()
    R = np.log(df).resample("ME").last().diff().dropna().values[None]
    (mu,), (cov,), (kc,), (km,) = F.estimate(R)
    raw = R[0].mean(axis=0)
    assert 0 < km < 1 and 0 < kc <= 1 and mu.mean() == pytest.approx(raw.mean()) and np.ptp(mu) < np.ptp(raw)
    assert np.sqrt(np.diag(cov)) == pytest.approx(R[0].std(axis=0, ddof=1), rel=1e-5)
    assert np.linalg.eigvalsh(cov).min() > 0
    comps = market(df)
    a, b = F.frontier(comps, n=0), F.frontier(comps, n=0, shrink=False)
    assert a["method"]["returns"] == "shrunk" and b["method"]["returns"] == "historical"
    assert all(x["ret"] == pytest.approx(x["hist_ret"], abs=1e-5) for x in b["assets"])
    assert all(p["geo"] < p["ret"] for p in a["frontier"])
    # the pull towards one common mean moves the returns, not the weights along the frontier
    for p, q in zip(a["frontier"], b["frontier"]):
        assert all(p["weights"].get(k, 0) == pytest.approx(q["weights"].get(k, 0), abs=2e-3) for k in df)


def test_warnings_for_proxies_twins_and_short_history(market):
    df = fake(3, years=6)
    df["TWIN"] = df["S2"] * 2
    df["NEW"] = df["S1"].where(df.index >= df.index[500])
    market(df)
    comps = [{"chain": c, "label": c[0], "weight": c != ["NONE"]} for c in (["S0"], ["S2"], ["TWIN"], ["NEW", "S1"], ["NONE"])]
    r = F.frontier(comps, n=30, start="1990-01-01")
    text = " ".join(r["warnings"])
    assert [p["proxy"] for p in r["proxies"]] == ["S1"] and r["history"]["months"] < 120
    for part in ("Storico breve", "S2 e TWIN", "simili per: NEW", "Nessuno storico per NONE", "solo dal"):
        assert part in text
    comps[-1]["weight"] = 1
    with pytest.raises(ValueError, match="«NONE»"):  # an instrument held is never left out
        F.frontier(comps, n=0)


@pytest.mark.parametrize("kw, text", [
    ({"min_w": .2}, "minimi sommano"), ({"max_w": .1}, "massimi sommano"), ({"min_w": .6, "max_w": .5}, "non validi"),
    ({"limits": {"X": (0, 1)}}, "non presenti"), ({"max_w": float("nan")}, "non validi"),
    ({"start": "2023-01-01"}, "troppo breve"), ({"points": 99}, "Parametri"),
    ({"portfolios": [{"name": "P", "weights": {"S0": -1}}]}, "peso non valido")])
def test_bad_input_is_refused_in_italian(market, kw, text):
    comps = market(fake())
    with pytest.raises(ValueError, match=text):
        F.frontier(comps, n=0, **kw)


def test_limits_that_allow_one_portfolio_only(market):
    r = F.frontier(market(fake(4)), max_w=.25, n=10)
    assert all(p["weights"] == {f"S{i}": .25 for i in range(4)} for p in r["frontier"] + r["resampled"])


def test_chance_accepts_an_efficient_portfolio_and_rejects_a_bad_one():
    n, cov = 4, np.diag([.03, .04, .05, .06]) ** 2
    w = np.full(n, .25)
    fair = .004 + 8 * cov @ w  # returns that make w efficient
    lo, hi, rejected = np.zeros(n), np.ones(n), 0
    for seed in range(12):
        rng = np.random.default_rng(seed)
        for mu, bad in ((fair, False), (fair + [.02, 0, 0, -.02], True)):
            R = mu + rng.normal(size=(240, n)) @ np.sqrt(cov)
            (m,), (c,), _, _ = F.estimate(R[None], False)
            best = F.at_vol(F.corners(m[None], c[None], lo, hi)[::-1, 0], c, np.sqrt(F.variance(w[None], c)))[0]
            far = (1 + best @ m) ** 12 - (1 + w @ m) ** 12 > F.chance(R, w, lo, hi, False, 6, rng, 100)
            assert far or not bad
            rejected += far and not bad
    assert rejected <= 3  # about 5% by construction
