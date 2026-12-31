"""The Backburn Nightly benchmark: pairs of mapped wildfire perimeters about a day apart, 2022 to 2026.

python benchmark/bench.py cv       5-fold cross-validation on the development fires (2022 to 2025)
python benchmark/bench.py fit      fit every model on all development fires, write src/backburn_nightly/models.json
python benchmark/bench.py lock     write the hashes and thresholds before the test
python benchmark/bench.py test     score the 2026 test fires (compares with the first result if there is one)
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
PAIRS = [("nightly", "distance"), ("nightly", REPEAT), ("nightly", "distance+growth"), ("nightly", "distance+fire")]


def load(split, disagree=False):
    """Pairs, tonight's cells, the next map's cells and the weather. `disagree` picks the pairs whose two maps contradict each other."""
    P = json.loads((DATA / "pairs.json").read_text())
    k = [i for i, p in enumerate(P) if p["split"] == split and p["disagree"] == disagree]
    z = np.load(DATA / "masks.npz")
    m0, m1 = (np.unpackbits(z[n][k], axis=-1) for n in ("tonight", "next"))
    return [P[i] for i in k], m0, m1, np.load(DATA / "weather.npz")["hourly"][k]


def features(p, mask, w):
    return cell_features(mask, p["cell_m"], p["area_ha"], p["growth_ha_day"], w)


def sample(X, y, rng, k=1500):
    """All burned cells and k others, with weights that restore the true mix."""
    pos, neg = np.flatnonzero(y), np.flatnonzero(~y)
    pp = rng.choice(pos, k, False) if len(pos) > k else pos
    near = neg[np.argsort(X[neg, 0], kind="stable")[:4 * k]]
    a = rng.choice(near, min(k, len(near)), False)
    far = np.setdiff1d(neg, near, assume_unique=True)
    b = rng.choice(far, min(k // 4, len(far)), False) if len(far) else far
    i = np.concatenate([pp, a, b])
    w = np.concatenate([np.full(len(pp), len(pos) / max(len(pp), 1)), np.full(len(a), len(near) / max(len(a), 1)), np.full(len(b), len(far) / max(len(b), 1))])
    return X[i], y[i], w


def fit_one(S, pw, name):
    from sklearn.linear_model import LogisticRegression

    from backburn_nightly.core import terms
    B, y = terms(np.concatenate([s[0] for s in S]), TERMS[name]), np.concatenate([s[1] for s in S])
    w = np.concatenate([s[2] * q for s, q in zip(S, pw)])
    mu, sd = B.mean(0), B.std(0) + 1e-6
    m = LogisticRegression(C=1e-3 * len(y), max_iter=2000, tol=1e-7).fit((B - mu) / sd, y, sample_weight=w / w.sum())
    coef = m.coef_[0] / sd
    return dict(coef=[float(c) for c in coef], intercept=float(m.intercept_[0] - (coef * mu).sum()))


def fit_all(S, pw, P):
    adv = [p["growth_ha_day"] * 1e4 / (4 * np.sqrt(p["area_ha"] * 1e4)) for p in P if p["growth_ha_day"] is not None]
    return {**{n: fit_one(S, pw, n) for n in TERMS}, REPEAT: dict(metres_a_day=float(np.median(adv)))}


def grid(model, name, mask, X, p):
    if name != REPEAT:
        return full_grid(name, model[name], mask, X)
    adv = X[0, 2]  # no fitted part, except the median rate for fires whose last growth is not known
    adv = adv if np.isfinite(adv) else model[REPEAT]["metres_a_day"]
    q = np.ones(mask.shape, "float32")
    q[mask == 0] = np.exp(-X[:, 0] / max(adv, 30))
    return q


def by_fire(P):
    f = np.array([p["fire"] for p in P])
    return f, np.array([1 / (f == x).sum() for x in f])


def reliability(stats, fires, n=1000):
    """For each band: the average forecast, the share that burned, and a 95% interval of that share from resampling whole fires."""
    w, i, m = weights(fires)
    pos, neg, _ = stack(stats)
    pos, neg, edge = (w[:, None] * pos)[:, ::-1], (w[:, None] * neg)[:, ::-1], ((np.arange(BINS) + 0.5) / BINS) ** 2
    draws, out = np.random.default_rng(0).multinomial(m, np.full(m, 1 / m), n), []
    for a, b in zip(BANDS, BANDS[1:]):
        k = (edge >= a) & (edge < b)
        f, u = np.bincount(i, pos[:, k].sum(1), m), np.bincount(i, neg[:, k].sum(1), m)
        total = f.sum() + u.sum()
        if total:
            bs = draws @ f / np.maximum(draws @ (f + u), 1e-9)
            out.append(dict(low=a, high=min(b, 1), said=round(float(((pos + neg)[:, k].sum(0) * edge[k]).sum() / total), 4), burned=round(float(f.sum() / total), 4),
                            interval=[round(float(v), 4) for v in np.percentile(bs, [2.5, 97.5])], cells=round(float(total))))
    return out


def report(st, fires, thr, pairs):
    out = dict(pairs=len(fires), fires=len(set(fires)), methods={}, compare={}, reliability={n: reliability(st[n], fires) for n in ("distance", "distance+growth", "nightly")})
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


def training_cells(P, m0, m1, W, seed=0):
    rng = np.random.default_rng(seed)
    return [sample(features(p, a, w), b[a == 0] > 0, rng) for p, a, b, w in zip(P, m0, m1, W)]


def score(M, P, m0, m1, W, names=NAMES):
    """M gives the fitted models for a pair."""
    st = {n: [] for n in names}
    for p, a, b, w in zip(P, m0, m1, W):
        X = features(p, a, w)
        for n in names:
            st[n].append(pair_stats(grid(M(p), n, a, X, p), a, b))
    return st


def cv():
    P, m0, m1, W = load("dev")
    fires, pw = by_fire(P)
    fold, seeds = np.array([p["fold"] for p in P]), {}
    for seed in range(3):
        S = training_cells(P, m0, m1, W, seed)
        pick = lambda k: np.flatnonzero(fold != k)
        M = [fit_all([S[i] for i in pick(k)], pw[pick(k)], [P[i] for i in pick(k)]) for k in range(5)]
        st = score(lambda p: M[p["fold"]], P, m0, m1, W)
        seeds[seed] = {n: round(float(summary(st[n], fires)["ap"]), 4) for n in NAMES}
        if seed == 0:
            thr = {n: summary(st[n], fires)["thr"] for n in NAMES}
            r = report(st, fires, thr, PAIRS) | {"thresholds": thr}
    CV.write_text(json.dumps(r | {"ap_by_sampling_seed": seeds}, indent=1) + "\n")
    show(r)
    print("AP by sampling seed:", seeds)


def fit():
    P, m0, m1, W = load("dev")
    MODELS.write_text(json.dumps(fit_all(training_cells(P, m0, m1, W), by_fire(P)[1], P), indent=1) + "\n")


def sha(f):
    return hashlib.sha256((ROOT / f).read_bytes()).hexdigest()


def lock():
    assert not RESULT.exists(), "the test was scored already"
    files = ["benchmark/data/pairs.json", "benchmark/data/masks.npz", "benchmark/data/weather.npz", "benchmark/build.py", "benchmark/bench.py", "benchmark/score.py", "src/backburn_nightly/core.py", "src/backburn_nightly/models.json"]
    LOCK.write_text(json.dumps(dict(sha256={f: sha(f) for f in files}, thresholds=json.loads(CV.read_text())["thresholds"]), indent=1) + "\n")


def test():
    L = json.loads(LOCK.read_text())
    for f, h in L["sha256"].items():
        assert sha(f) == h, f"{f} differs from the lock"
    M = json.loads(MODELS.read_text())
    P, m0, m1, W = load("test")
    fires = by_fire(P)[0]
    r = report(score(lambda p: M, P, m0, m1, W), fires, L["thresholds"], PAIRS)
    Q, a, b, w = load("test", disagree=True)
    if Q:  # the same scores with the contradicting pairs added
        st = score(lambda p: M, P + Q, np.concatenate([m0, a]), np.concatenate([m1, b]), np.concatenate([W, w]))
        r["with_disagreeing_maps"] = report(st, by_fire(P + Q)[0], L["thresholds"], PAIRS)
    r = json.loads(json.dumps(r))
    if RESULT.exists():
        gap = worst(json.loads(RESULT.read_text()), r)
        print(f"Largest difference from the saved result: {gap:.5f}\n")
        assert gap <= 0.001, "this run differs from the saved result by more than 0.001"
    else:
        RESULT.write_text(json.dumps(r, indent=1) + "\n")
    show(r)


def worst(a, b):
    """The largest difference between two results. Processors round differently in the last digits. Counts are compared as a share."""
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        return max((worst(a[k], b[k]) for k in a), default=0)
    if isinstance(a, list):
        assert len(a) == len(b)
        return max((worst(x, y) for x, y in zip(a, b)), default=0)
    return abs(a - b) / max(1, abs(a))


if __name__ == "__main__":
    {"cv": cv, "fit": fit, "lock": lock, "test": test, "table": lambda: show(json.loads(RESULT.read_text()))}[sys.argv[1]]()
