"""The Backburn Nightly benchmark: 1,197 pairs of mapped perimeters from 372 US wildfires, 2022 to 2025.

python benchmark/bench.py cv       5-fold cross-validation on the development fires (2022 to 2024)
python benchmark/bench.py fit      fit every model on all development fires, write src/backburn_nightly/models.json
python benchmark/bench.py lock     write the hashes, thresholds and claims before the test
python benchmark/bench.py test     score the 2025 test fires (compares with the first result if there is one)
python benchmark/bench.py table    print the headline table from the saved result
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from backburn_nightly.core import TERMS, cell_features, full_grid
from score import BINS, compare, curves, fire_mean, pair_stats, stack, summary, weights

HERE = Path(__file__).parent
ROOT = HERE.parent
DATA, MODELS, LOCK, RESULT, CV = HERE / "data", ROOT / "src/backburn_nightly/models.json", HERE / "lock.json", HERE / "test-result.json", HERE / "cv-result.json"
REPEAT = "repeat yesterday"
NAMES = [REPEAT, *TERMS]
BANDS = [0, .01, .02, .05, .1, .2, 1.0001]
PAIRS = [("nightly", "distance"), ("nightly", REPEAT), ("nightly", "distance+fire"), ("nightly+dryness", "nightly"), ("nightly", "nightly, later weather")]


def load(split):
    P = json.loads((DATA / "pairs.json").read_text())
    k = [i for i, p in enumerate(P) if p["split"] == split]
    z, w = np.load(DATA / "masks.npz"), np.load(DATA / "weather.npz")
    m0, m1 = (np.unpackbits(z[n][k], axis=-1) for n in ("tonight", "next"))
    return [P[i] for i in k], m0, m1, {n: w[n][k] for n in w.files}


def features(p, mask, W, i, forecast=True):
    """The weather is the archived forecast where there is one (2024 and later). Otherwise it is the later HRRR analysis."""
    kind = "fcst" if forecast and W["fcst_hours"][i] else "hind"
    w = W[kind][i][:, :W[kind + "_hours"][i]]
    dry = [np.nan if x is None else x for x in p["dryness"]]
    return cell_features(mask, p["cell_m"], p["area0_ha"], p["hours"], p["growth_ha_day"], w, dry)


def sample(X, y, rng, k=1500):
    """All burned cells and k others, with weights that restore the true mix."""
    pos, neg = np.flatnonzero(y), np.flatnonzero(~y)
    pp = rng.choice(pos, k, False) if len(pos) > k else pos
    near = neg[np.argsort(X[neg, 0])[:4 * k]]
    a = rng.choice(near, min(k, len(near)), False)
    far = np.setdiff1d(neg, near, assume_unique=True)
    b = rng.choice(far, min(k // 4, len(far)), False) if len(far) else far
    i = np.concatenate([pp, a, b])
    w = np.concatenate([np.full(len(pp), len(pos) / max(len(pp), 1)), np.full(len(a), len(near) / max(len(a), 1)), np.full(len(b), len(far) / max(len(b), 1))])
    return X[i], y[i], w


def fit_one(S, pw, k):
    from sklearn.linear_model import LogisticRegression

    from backburn_nightly.core import terms
    B, y = terms(np.concatenate([s[0] for s in S]), k), np.concatenate([s[1] for s in S])
    w = np.concatenate([s[2] * q for s, q in zip(S, pw)])
    mu, sd = B.mean(0), B.std(0) + 1e-6
    m = LogisticRegression(C=1e-3 * len(y), max_iter=400).fit((B - mu) / sd, y, sample_weight=w / w.sum())
    coef = m.coef_[0] / sd
    return dict(terms=k, coef=[float(c) for c in coef], intercept=float(m.intercept_[0] - (coef * mu).sum()))


def fit_all(S, pw, P):
    adv = [p["growth_ha_day"] * 1e4 / (4 * np.sqrt(p["area0_ha"] * 1e4)) for p in P if p["growth_ha_day"] is not None]
    return {**{n: fit_one(S, pw, k) for n, k in TERMS.items()}, REPEAT: dict(metres_a_day=float(np.median(adv)))}


def grid(model, name, mask, X, p):
    if name != REPEAT:
        return full_grid(model[name], mask, X)
    adv = X[0, 4]  # no fitted part, except the median rate for fires whose last growth is not known
    adv = adv if np.isfinite(adv) else model[REPEAT]["metres_a_day"] * p["hours"] / 24
    q = np.ones(mask.shape, "float32")
    q[mask == 0] = np.exp(-X[:, 0] / max(adv, 30))
    return q


def by_fire(P):
    f = np.array([p["fire"] for p in P])
    return f, np.array([1 / (f == x).sum() for x in f])


def reliability(stats, fires):
    w, _, _ = weights(fires)
    pos, neg, _ = stack(stats)
    pos, neg, edge = (w @ pos)[::-1], (w @ neg)[::-1], ((np.arange(BINS) + 0.5) / BINS) ** 2
    out = []
    for a, b in zip(BANDS, BANDS[1:]):
        k = (edge >= a) & (edge < b)
        n = pos[k].sum() + neg[k].sum()
        if n:
            out.append(dict(low=a, high=min(b, 1), said=round(float(((pos + neg)[k] * edge[k]).sum() / n), 4), burned=round(float(pos[k].sum() / n), 4), cells=round(float(n))))
    return out


def report(st, fires, thr, pairs):
    out = dict(pairs=len(fires), fires=len(set(fires)), methods={}, compare={}, reliability={n: reliability(st[n], fires) for n in ("distance", "nightly")})
    for n, s in st.items():
        out["methods"][n] = {k: round(float(v), 4) for k, v in summary(s, fires, thr[n]).items()} | {"best_total": round(float(fire_mean(curves(s)[1], fires)[1].mean(0).max()), 4)}
    for a, b in pairs:
        out["compare"][f"{a} minus {b}"] = compare(st[a], st[b], fires, thr[a], thr[b])
    return out


def show(r):
    print(f"{r['pairs']} pairs of maps, {r['fires']} fires. Each fire counts once.\n")
    print(f"{'method':26s}{'AP':>8s}{'growth Dice':>13s}{'total Dice':>12s}\n{'no change':26s}{'':>8s}{0:13.3f}{next(iter(r['methods'].values()))['persistence']:12.3f}")
    for n, m in r["methods"].items():
        print(f"{n:26s}{m['ap']:8.3f}{m['growth']:13.3f}{m['total']:12.3f}")
    print()
    for n, c in r["compare"].items():
        print(f"{n}: " + ", ".join(f"{k} {v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]" for k, v in c.items()))
    print("\nnightly, chance said and share that burned: " + ", ".join(f"{b['said']:.1%} {b['burned']:.1%}" for b in r["reliability"]["nightly"]))


def training_cells(P, m0, m1, W):
    rng = np.random.default_rng(0)
    return [sample(features(p, a, W, i, forecast=False), b[a == 0] > 0, rng) for i, (p, a, b) in enumerate(zip(P, m0, m1))]


def cv():
    P, m0, m1, W = load("dev")
    fires, pw = by_fire(P)
    S, fold = training_cells(P, m0, m1, W), np.array([p["fold"] for p in P])
    pick = lambda k: np.flatnonzero(fold != k)
    M = [fit_all([S[i] for i in pick(k)], pw[pick(k)], [P[i] for i in pick(k)]) for k in range(5)]
    st = {n: [] for n in NAMES}
    for i, p in enumerate(P):
        X = features(p, m0[i], W, i, forecast=False)
        for n in NAMES:
            st[n].append(pair_stats(grid(M[p["fold"]], n, m0[i], X, p), m0[i], m1[i]))
    thr = {n: summary(st[n], fires)["thr"] for n in NAMES}
    r = report(st, fires, thr, PAIRS[:-1]) | {"thresholds": thr}
    CV.write_text(json.dumps(r, indent=1) + "\n")
    show(r)


def fit():
    P, m0, m1, W = load("dev")
    MODELS.write_text(json.dumps(fit_all(training_cells(P, m0, m1, W), by_fire(P)[1], P), indent=1) + "\n")


def sha(f):
    return hashlib.sha256((ROOT / f).read_bytes()).hexdigest()


def lock():
    assert not RESULT.exists(), "the test was scored already"
    files = ["benchmark/data/pairs.json", "benchmark/data/masks.npz", "benchmark/data/weather.npz", "benchmark/bench.py", "benchmark/score.py", "src/backburn_nightly/core.py", "src/backburn_nightly/models.json"]
    LOCK.write_text(json.dumps(dict(sha256={f: sha(f) for f in files}, thresholds=json.loads(CV.read_text())["thresholds"]), indent=1) + "\n")


def test():
    L = json.loads(LOCK.read_text())
    for f, h in L["sha256"].items():
        assert sha(f) == h, f"{f} differs from the lock"
    M, (P, m0, m1, W) = json.loads(MODELS.read_text()), load("test")
    fires, _ = by_fire(P)
    st = {n: [] for n in [*NAMES, "nightly, later weather"]}
    for i, p in enumerate(P):
        X = features(p, m0[i], W, i)
        for n in NAMES:
            st[n].append(pair_stats(grid(M, n, m0[i], X, p), m0[i], m1[i]))
        st["nightly, later weather"].append(pair_stats(grid(M, "nightly", m0[i], features(p, m0[i], W, i, forecast=False), p), m0[i], m1[i]))
    r = report(st, fires, L["thresholds"] | {"nightly, later weather": L["thresholds"]["nightly"]}, PAIRS)
    r["pairs_with_archived_forecast"] = int((W["fcst_hours"] > 0).sum())
    r = json.loads(json.dumps(r))
    if RESULT.exists():
        old = json.loads(RESULT.read_text())
        assert old["methods"] == r["methods"] and old["compare"] == r["compare"], "this run differs from the saved result"
        print("Same as the saved result.\n")
    else:
        RESULT.write_text(json.dumps(r, indent=1) + "\n")
    show(r)


if __name__ == "__main__":
    {"cv": cv, "fit": fit, "lock": lock, "test": test, "table": lambda: show(json.loads(RESULT.read_text()))}[sys.argv[1]]()
