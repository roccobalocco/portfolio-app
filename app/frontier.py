"""Efficient frontier on monthly EUR returns: the plain one (Markowitz) and the resampled one (Michaud).

Returns, everywhere in this module: `ret` = arithmetic, the expected growth in one year, (1 + monthly mean)^12 - 1;
`geo` = compound (geometric), what a long holding tends to: ret less the cost of volatility. `vol` is annual.
"""
import numpy as np
import pandas as pd

from . import lang, prices
from .analytics import _f, extend, no_history, refused_substitutes, spliced, symbols, used_substitutes

MIN_MONTHS, SHORT_MONTHS = 24, 120
CHUNK = 100     # resamples solved together: keeps the memory flat
STEEP = 1e5     # largest risk tolerance: assets whose means differ by less than 1/STEEP of the spread count as tied


# ====================================================================== solver
def corners(mu, cov, lo, hi):
    """Critical line algorithm for B problems at once: min w'Cw/2 - t mu'w, sum w = 1, lo <= w <= hi.

    The solution is piecewise linear in the risk tolerance t, so the corners describe the whole frontier exactly
    (no grid, no step size, no tolerance to tune). mu (B, n), cov (B, n, n). Returns (steps, B, n) weights from the
    highest return to the minimum variance; a problem that ends early repeats its last corner."""
    B, n = mu.shape
    if lo.sum() > 1 - 1e-9 or hi.sum() < 1 + 1e-9:  # the limits leave one portfolio only
        return np.tile(lo if lo.sum() > 1 - 1e-9 else hi, (1, B, 1))
    at = np.arange(B)
    cov = cov / np.trace(cov, axis1=1, axis2=2)[:, None, None] * n
    mu = mu - mu.mean(axis=1, keepdims=True)
    spread = np.abs(mu).max(axis=1, keepdims=True)
    mu = mu / np.where(spread > 1e-12, spread, 1) - np.arange(n) * 1e-9  # the last term breaks the ties
    # highest return: fill the best assets up to their limit, the last one filled is the free one
    order = np.argsort(-mu, axis=1)
    room = (hi - lo)[order]
    fill = np.clip(1 - lo.sum() - (np.cumsum(room, axis=1) - room), 0, room)
    last = n - 1 - np.argmax(fill[:, ::-1] > 1e-12, axis=1)
    state = np.full((B, n), -1)  # -1 at the lower limit, 0 free, 1 at the upper limit
    np.put_along_axis(state, order, np.where(fill > 1e-12, 1, -1), axis=1)
    state[at, order[at, last]] = 0
    t = np.full(B, np.inf)
    done = np.zeros(B, bool)
    out, used = [], []
    eye = np.eye(n)
    for _ in range(20 * n + 20):
        free = state == 0
        limit = np.where(state > 0, hi, lo)
        # free rows: Cw - v = t mu; rows at a limit: w = limit; last row: sum w = 1. Solution w = a + t b
        K = np.zeros((B, n + 1, n + 1))
        K[:, :n, :n] = np.where(free[:, :, None], cov, eye)
        K[:, :n, n] = np.where(free, -1, 0)
        K[:, n, :n] = 1
        rhs = np.zeros((B, n + 1, 2))
        rhs[:, :n, 0] = np.where(free, 0, limit)
        rhs[:, n, 0] = 1
        rhs[:, :n, 1] = np.where(free, mu, 0)
        x = np.linalg.solve(K, rhs)
        a, b = x[:, :n, 0], x[:, :n, 1]
        g = cov @ x[:, :n] - x[:, n:]  # gradient of the assets at a limit: g0 + t g1
        g0, g1 = g[..., 0], g[..., 1] - mu
        with np.errstate(divide="ignore", invalid="ignore"):
            leave = np.where(b > 0, lo - a, hi - a) / b            # a free weight reaches a limit
            enter = np.where(g1 * -state > 0, -g0 / g1, -np.inf)   # an asset at a limit wants to move
        leave = np.where(np.abs(b) > 1e-13, leave, -np.inf)
        when = np.where(free, leave, np.where(hi - lo > 1e-12, enter, -np.inf))
        when = np.minimum(np.nan_to_num(when, nan=-np.inf, posinf=np.inf), t[:, None])
        i = when.argmax(axis=1)
        nxt = np.maximum(when[at, i], 0)
        for edge in (np.minimum(t, STEEP), nxt):  # where this segment starts and ends
            out.append(np.clip(a + np.minimum(edge, STEEP)[:, None] * b, lo, hi))
            used.append(nxt < STEEP)
        done |= nxt <= 0
        if done.all():
            # segments beyond STEEP only sort out the ties: replaced by the first real corner
            row = np.maximum(np.arange(len(out))[:, None], np.argmax(used, axis=0))
            return np.array(out)[row, at]
        move = np.where(done, state[at, i], np.where(free[at, i], np.where(b[at, i] > 0, -1, 1), 0))
        state[at, i] = move
        t = np.where(done, 0, nxt)
    raise ArithmeticError("frontiera non calcolabile")


def variance(w, cov):
    return np.einsum("...i,ij,...j->...", w, cov, w, optimize=True)


def at_vol(C, cov, vol):
    """Exact efficient weights with the given monthly volatilities. C: corners of one problem, lowest risk first."""
    var = np.maximum.accumulate(variance(C, cov))
    if len(C) == 1:
        return np.repeat(C, len(vol), axis=0)
    v = np.clip(np.square(vol), var[0], var[-1])
    k = np.clip(np.searchsorted(var, v) - 1, 0, len(C) - 2)
    d = C[k + 1] - C[k]
    dc = d @ cov
    a, b, c = (dc * d).sum(axis=1), (dc * C[k]).sum(axis=1), np.maximum(v - var[k], 0)
    den = b + np.sqrt(np.maximum(b * b + a * c, 0))
    x = np.clip(np.divide(c, den, out=np.zeros_like(c), where=den > 1e-18), 0, 1)
    return C[k] + x[:, None] * d


def ladder(C, cov, points):
    """`points` portfolios at equal risk ranks, closer together near the minimum where the curve bends."""
    s = np.sqrt(variance(C[[0, -1]], cov))
    return at_vol(C, cov, s[0] + max(s[1] - s[0], 0) * np.linspace(0, 1, points) ** 2)


def best_sharpe(C, mu, cov, rf):
    """Exact tangency portfolio: best point of every segment between two corners, then the best of all."""
    d = np.diff(C, axis=0)
    e0, e1 = C[:-1] @ mu - rf, d @ mu
    dc = d @ cov
    a, b, c = (dc * d).sum(axis=1), (dc * C[:-1]).sum(axis=1), variance(C[:-1], cov)
    den = e0 * a - e1 * b
    x = np.clip(np.divide(e1 * c - e0 * b, den, out=np.zeros_like(den), where=np.abs(den) > 1e-18), 0, 1)
    W = np.vstack([C, C[:-1] + x[:, None] * d])
    return W[np.argmax((W @ mu - rf) / np.sqrt(variance(W, cov)))]


# ====================================================================== estimates
def estimate(R, shrink=True):
    """Mean and covariance of B histories (B, T, n), with their shrinkage intensities.

    Covariance: correlations pulled towards their average, volatilities untouched (Ledoit-Wolf idea with the
    Schafer-Strimmer intensity). Means: Bayes-Stein (Jorion) towards the average of the assets.
    This one changes returns, Sharpe and distances but NOT the weights along the frontier (with sum w = 1 it only
    rescales the return axis): what makes the weights less extreme is the resampling."""
    B, T, n = R.shape
    mu = R.mean(axis=1)
    X = R - mu[:, None]
    sd = np.maximum(np.sqrt((X ** 2).sum(axis=1) / (T - 1)), 1e-9)
    Z = X / sd[:, None]
    corr = Z.transpose(0, 2, 1) @ Z / (T - 1)
    off = ~np.eye(n, dtype=bool)
    Z2 = Z ** 2
    noise = (Z2.transpose(0, 2, 1) @ Z2 / T - corr ** 2)[:, off].sum(axis=1) / T
    avg = corr[:, off].mean(axis=1)
    dist = ((corr[:, off] - avg[:, None]) ** 2).sum(axis=1)
    k_cov = np.clip(np.divide(noise, dist, out=np.zeros(B), where=dist > 1e-12), 0, 1)
    k = k_cov[:, None, None]
    corr = np.where(off, (1 - k) * corr + k * avg[:, None, None], 1 + 1e-6)  # 1e-6: solvable also with identical assets
    cov = corr * sd[:, :, None] * sd[:, None, :]
    k_mu = np.zeros(B)
    if shrink:
        d = mu - mu.mean(axis=1, keepdims=True)
        far = (d * np.linalg.solve(cov, d[:, :, None])[:, :, 0]).sum(axis=1)
        k_mu = (n + 2) / (n + 2 + T * far)
        mu = mu - k_mu[:, None] * d
    return mu, cov, k_cov, k_mu


def chance(R, w, lo, hi, shrink, block, rng, n=200):
    """95th percentile of the yearly gap that `w` would show by luck alone if it were exactly efficient.

    The history is moved to the expected returns, closest to the measured ones, that make w efficient (mu = a + b Cw);
    then every resample measures its own frontier against w, with the same optimism as the real measure."""
    T, N = R.shape
    (mu,), (cov,), _, _ = estimate(R[None], False)
    X = np.column_stack([np.ones(N), cov @ w])
    Y = np.linalg.solve(cov, X)
    a, b = np.linalg.lstsq(X.T @ Y, Y.T @ mu, rcond=None)[0]
    if b <= 0:  # more risk was not paid: the closest case is equal returns for all
        a, b = (Y[:, 0] @ mu) / Y[:, 0].sum(), 0
    X = R - mu + a + b * (cov @ w)
    out = []
    for i in range(0, n, CHUNK):
        begin = rng.integers(0, T - block + 1, size=(min(CHUNK, n - i), -(-T // block)))
        m_, c_, _, _ = estimate(X[(begin[:, :, None] + np.arange(block)).reshape(len(begin), -1)[:, :T]], shrink)
        K = corners(m_, c_, lo, hi)[::-1]
        for j in range(len(begin)):
            best = at_vol(K[:, j], c_[j], np.sqrt(variance(w[None], c_[j])))[0]
            out.append((1 + best @ m_[j]) ** 12 - (1 + w @ m_[j]) ** 12)
    return float(np.quantile(out, .95))


# ====================================================================== data
def monthly_returns(components, start=None, own_only=False):
    """Monthly EUR returns of the assets over their common history. Components with the same `group` become one asset
    (mix by their weights, rebalanced monthly). Returns (DataFrame, {proxies, refused, limit}, warnings)."""
    chains = [extend(c["chain"]) for c in components]
    adj = prices.closes(symbols([{"chain": ch} for ch in chains]), adjusted=True)
    series, groups, pieces, warnings, lost = {}, {}, [], [], []
    for i, (c, chain) in enumerate(zip(components, chains)):
        label = c.get("label") or chain[0]
        notes = {}
        s = spliced(chain, adj, notes, own_only)
        if s is None:
            if c.get("weight"):
                lost.append((label, notes))
            else:
                warnings.append(lang.T("Nessuno storico per {0}: escluso dal calcolo", label))
            continue
        series[i] = s
        groups.setdefault(c.get("group") or label, []).append(i)
        pieces.append((label, notes))
    if lost:
        raise ValueError(lang.T("Calcolo non possibile. {0}", no_history(lost)))
    if len(groups) < 2:
        raise ValueError(lang.T("Servono almeno due strumenti (o regioni) con uno storico"))
    df = pd.DataFrame(series).sort_index()
    for i, s in series.items():
        if (df.index[-1] - s.index[-1]).days > 45:
            warnings.append(lang.T("{0}: prezzi fermi al {1}", components[i].get("label") or chains[i][0], f"{s.index[-1]:%d/%m/%Y}"))
    late = max(series, key=lambda i: series[i].index[0])
    df = df.ffill().dropna()
    if start:
        if pd.Timestamp(start) < df.index[0]:
            warnings.append(lang.T("Storico comune disponibile solo dal {0} (limite: {1})", f"{df.index[0]:%d/%m/%Y}", components[late].get("label") or chains[late][0]))
        df = df[df.index >= pd.Timestamp(start)]
    if len(df) and (df.index[-1] + pd.offsets.BDay()).month == df.index[-1].month:  # the current month is not over
        df = df[df.index < df.index[-1].replace(day=1)]
    m = df.resample("ME").last().pct_change().dropna()
    if len(m) < MIN_MONTHS:
        raise ValueError(lang.T("Storico comune troppo breve: {0} mesi, ne servono almeno {1}", len(m), MIN_MONTHS))
    out = {}
    for g, ids in groups.items():
        w = np.array([max(float(components[i].get("weight") or 0), 0) for i in ids])
        out[g] = m[ids].values @ (w / w.sum() if w.sum() else np.full(len(ids), 1 / len(ids)))
    return pd.DataFrame(out, index=m.index), {"proxies": used_substitutes(pieces, df.index[0]), "refused": refused_substitutes(pieces), "own_only": own_only,
                                              "limit": components[late].get("label") or chains[late][0]}, warnings


def _limits(labels, min_w, max_w, limits, shown=str):
    unknown = set(limits or {}) - set(labels)
    if unknown:
        raise ValueError(lang.T("Limiti per strumenti non presenti: {0}", ", ".join(sorted(map(shown, unknown)))))
    pairs = [(limits or {}).get(k, (min_w, max_w)) for k in labels]
    lo, hi = np.array(pairs, dtype=float).T
    if not (np.isfinite(lo) & np.isfinite(hi) & (lo >= 0) & (hi <= 1) & (lo <= hi)).all():
        raise ValueError(lang.T("Limiti non validi: ogni minimo deve stare tra 0% e il massimo, ogni massimo entro il 100%"))
    if lo.sum() > 1 + 1e-9:
        raise ValueError(lang.T("Limiti impossibili: i pesi minimi sommano a {0}, più del 100%", lang.percent(lo.sum())))
    if hi.sum() < 1 - 1e-9:
        raise ValueError(lang.T("Limiti impossibili: i pesi massimi sommano a {0}, meno del 100%", lang.percent(hi.sum())))
    return lo, hi


def _weights(p, labels, group_of, warnings):
    """Weights of a given portfolio on the assets of the frontier; keys are groups or labels of components."""
    w = np.zeros(len(labels))
    lost = 0.0
    for k, v in p["weights"].items():
        if not np.isfinite(v) or v < 0:
            raise ValueError(lang.T("{0}: peso non valido per {1}", lang.portfolio(p["name"]), k))
        g = k if k in labels else group_of.get(k)
        if g in labels:
            w[labels.index(g)] += v
        else:
            lost += v
    if not w.sum():
        warnings.append(lang.T("{0}: nessuno strumento in comune con la frontiera, non mostrato", lang.portfolio(p["name"])))
        return None
    if lost > 0:
        warnings.append(lang.T("{0}: {1} fuori dal calcolo, ripartito sul resto", lang.portfolio(p["name"]), lang.percent(lost / (lost + w.sum()), 1)))
    return w / w.sum()


# ====================================================================== frontier
def frontier(components, portfolios=None, min_w=0.0, max_w=1.0, limits=None, rf=0.02, start=None, n=300,
             shrink=True, points=25, block=6, seed=0, own_only=False):
    """components: [{chain, label, weight, group?}] as in `backtest`; portfolios: [{name, weights: {label or group: w}}]
    (default: the weights of the components). Limits are shares 0-1, `limits` = {label or group: (min, max)}."""
    if not components:
        raise ValueError(lang.T("Nessuno strumento"))
    if not (0 <= n <= 1000 and 2 <= points <= 40 and 1 <= block <= MIN_MONTHS and -0.05 <= rf <= 0.5):
        raise ValueError(lang.T("Parametri fuori dai limiti"))
    df, past, warnings = monthly_returns(components, start, own_only)
    labels, R = list(df.columns), df.values
    T, N = R.shape
    if N > 40:
        raise ValueError(lang.T("Massimo 40 strumenti"))
    shown = lang.label if any(c.get("group") for c in components) else str  # regions; without them these are names of securities
    lo, hi = _limits(labels, min_w, max_w, limits, shown)
    rf_m = (1 + rf) ** (1 / 12) - 1
    (mu,), (cov,), (k_cov,), (k_mu,) = estimate(R[None], shrink)

    def year(m, s):
        """Monthly mean and volatility -> yearly arithmetic return, compound return, volatility."""
        return (1 + m) ** 12 - 1, np.exp(12 * (np.log1p(m) - s ** 2 / (1 + m) ** 2 / 2)) - 1, s * np.sqrt(12)

    def point(w, **extra):
        m, s = w @ mu, np.sqrt(variance(w, cov))
        ret, geo, vol = year(m, s)
        return {"vol": _f(vol), "ret": _f(ret), "geo": _f(geo), "sharpe": _f((m - rf_m) / s * np.sqrt(12), 4),
                "weights": {k: _f(x, 4) for k, x in zip(labels, w) if x >= 5e-4}, **extra}

    def gap(W):
        """How much more yearly return the frontier gives at the same risk."""
        best = at_vol(C, cov, np.sqrt(variance(W, cov))) @ mu
        return (1 + best) ** 12 - (1 + W @ mu) ** 12

    C = corners(mu[None], cov[None], lo, hi)[::-1, 0]
    W = ladder(C, cov, points)
    vol = np.sqrt(variance(W, cov))
    res = {"frontier": [point(w) for w in W], "resampled": [], "band": []}

    if n:
        rng = np.random.default_rng(seed)
        nb = -(-T // block)
        sims = np.empty((n, points, N), dtype=np.float32)
        curve = np.empty((n, points))
        for i in range(0, n, CHUNK):
            begin = rng.integers(0, T - block + 1, size=(min(CHUNK, n - i), nb))  # same blocks for every asset
            pick = (begin[:, :, None] + np.arange(block)).reshape(len(begin), -1)[:, :T]
            m_, c_, _, _ = estimate(R[pick], shrink)
            K = corners(m_, c_, lo, hi)[::-1]
            for j in range(len(begin)):
                w = ladder(K[:, j], c_[j], points)
                sims[i + j] = w
                s = np.sqrt(variance(w[[0, -1]], c_[j]))
                # return of this frontier at the risks of the plain one; beyond its end, its highest return
                x = np.sqrt(np.clip((vol - s[0]) / max(s[1] - s[0], 1e-12), 0, 1)) * (points - 1)
                curve[i + j] = np.where(vol >= s[0], np.interp(x, np.arange(points), w @ m_[j]), np.nan)
        mean = sims.mean(axis=0, dtype=float)
        q = np.quantile(sims, [.1, .9], axis=0)
        res["resampled"] = [point(w, range={k: [_f(a, 3), _f(b, 3)] for k, a, b in zip(labels, *q[:, i]) if b >= 5e-4})
                            for i, w in enumerate(mean[:np.argmax(mean @ mu) + 1])]  # past its top it only adds risk
        for v, col in zip(vol, curve.T):
            ok = col[~np.isnan(col)]
            if len(ok) >= n / 2:
                a, b = np.quantile(ok, [.1, .9])
                res["band"].append({"vol": _f(v * np.sqrt(12)), "lo": _f((1 + a) ** 12 - 1),
                                    "hi": _f((1 + b) ** 12 - 1)})

    def placed(name, w):
        s = np.sqrt(variance(w, cov))
        g = float(gap(w[None])[0])
        inside = bool(((w >= lo - 1e-6) & (w <= hi + 1e-6)).all())
        if not inside and s < vol[0] - 1e-9:
            g = None  # breaks the limits and is safer than any allowed portfolio: no point at equal risk
        tol = chance(R, w, lo, hi, shrink, block, np.random.default_rng(seed), min(n, 200)) if n and g is not None else None
        return point(w, name=name, gap=_f(g), noise=_f(tol), within_limits=inside,
                     similar=None if g is None or tol is None else g <= tol)

    if portfolios is None:
        own = {}
        for c in components:
            k = c.get("label") or c["chain"][0]
            own[k] = own.get(k, 0) + float(c.get("weight") or 0)
        portfolios = [{"name": "Attuale", "weights": own}]
    group_of = {c.get("label") or c["chain"][0]: c.get("group") or c.get("label") or c["chain"][0] for c in components}
    given = [(p["name"], _weights(p, labels, group_of, warnings)) for p in portfolios]
    res["portfolios"] = [placed(name, w) for name, w in given if w is not None]
    top = best_sharpe(C, mu, cov, rf_m)
    res["references"] = {"min_variance": point(C[0]), "max_sharpe": point(top) if top @ mu > rf_m else None,
                         "equal_weight": placed("Pesi uguali", np.full(N, 1 / N))}
    if top @ mu <= rf_m:
        warnings.append(lang.T("Nessuna combinazione rende più del tasso privo di rischio: massimo Sharpe non mostrato"))
    res["assets"] = []
    for i, k in enumerate(labels):
        ret, geo, v = year(mu[i], np.sqrt(cov[i, i]))
        res["assets"].append({"label": k, "vol": _f(v), "ret": _f(ret), "geo": _f(geo),
                              "hist_ret": _f((1 + R[:, i].mean()) ** 12 - 1),
                              "hist_geo": _f(np.prod(1 + R[:, i]) ** (12 / T) - 1),
                              "min": _f(lo[i], 4), "max": _f(hi[i], 4)})

    if T < SHORT_MONTHS:
        warnings.append(lang.T("Storico breve ({0} mesi): rendimenti attesi molto incerti", T))
    with np.errstate(invalid="ignore", divide="ignore"):
        corr = np.corrcoef(R.T)
    for i, j in zip(*np.where(np.triu(corr, 1) > 0.98)):
        warnings.append(lang.T("{0} e {1} sono quasi identici: la divisione tra i due è arbitraria", shown(labels[i]), shown(labels[j])))
    if past["proxies"]:
        names = list(dict.fromkeys(p["asset"] for p in past["proxies"]))
        warnings.append(lang.T("Storico allungato con strumenti simili per: {0}", ", ".join(names)))
    return {**res, "history": {"from": f"{df.index[0]:%Y-%m}", "to": f"{df.index[-1]:%Y-%m}", "months": T},
            "method": {"returns": "shrunk" if shrink else "historical", "mean_shrinkage": _f(k_mu, 3),
                       "cov_shrinkage": _f(k_cov, 3), "resamples": n, "block": block, "rf": rf, "seed": seed},
            **past, "warnings": warnings}
