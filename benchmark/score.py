"""Scores for next-day growth. All of them look only at cells outside tonight's perimeter.

A fire counts once: each pair has weight 1 / (pairs of that fire). Confidence intervals resample whole fires.
"""
from __future__ import annotations

import numpy as np

BINS = 400


def _hist(p, y):
    b = np.clip((p * BINS).astype(int), 0, BINS - 1)
    return np.bincount(b[y], minlength=BINS)[::-1], np.bincount(b[~y], minlength=BINS)[::-1]


def pair_stats(prob, m0, m1):
    """Per pair: histograms of the forecast in burned and unburned cells, and the mean Brier error. `lost` counts tonight's cells that the next map leaves out."""
    out = m0 == 0
    p, y = np.clip(prob[out], 0, 1), m1[out] > 0
    a, b = _hist(p ** 0.5, y)  # square root spacing keeps detail near zero
    return dict(pos=a, neg=b, brier=float(((p - y) ** 2).mean()), n0=int((m0 > 0).sum()), lost=int(((m0 > 0) & (m1 == 0)).sum()))


def ap(pos, neg):
    tp, fp = np.cumsum(pos), np.cumsum(neg)
    if tp[-1] == 0:
        return np.nan
    prec = tp / np.maximum(tp + fp, 1e-12)
    return float((prec * pos).sum() / tp[-1])


def weights(fires):
    u, i, c = np.unique(fires, return_inverse=True, return_counts=True)
    return 1.0 / c[i], i, len(u)


def stack(stats):
    return np.stack([s["pos"] for s in stats]).astype(float), np.stack([s["neg"] for s in stats]).astype(float), np.array([s["brier"] for s in stats])


def curves(stats):
    """Per pair and threshold: Dice on new growth and Dice on the whole perimeter. Index 0 is the strictest threshold; row -1 is persistence."""
    P, N, B = stack(stats)
    n0 = np.array([s["n0"] for s in stats], float)[:, None]
    tp, fp, np_ = np.cumsum(P, 1), np.cumsum(N, 1), P.sum(1, keepdims=True)
    growth = 2 * tp / np.maximum(tp + fp + np_, 1e-12)
    kept = n0 - np.array([s["lost"] for s in stats], float)[:, None]  # the next map as published, with the cells that it dropped
    total = 2 * (kept + tp) / (n0 + kept + tp + fp + np_)
    return growth, total, (2 * kept / (n0 + kept + np_))[:, 0], (np_ / n0)[:, 0]


def growing(stats):
    """Pairs that really grew: at least 3% and at least 5 cells."""
    return np.array([s["pos"].sum() >= max(5, 0.03 * s["n0"]) for s in stats])


def fire_mean(x, fires, keep=None):
    keep = np.ones(len(x), bool) if keep is None else keep
    u = [k for k in dict.fromkeys(fires) if (keep & (fires == k)).any()]
    return u, np.array([x[keep & (fires == k)].mean(0) for k in u])


def choose(stats, fires):
    """The threshold that maximises the mean of growth Dice (growing pairs) and total Dice (all pairs). Use on dev only."""
    g, t, _, _ = curves(stats)
    return int(np.argmax(fire_mean(g, fires, growing(stats))[1].mean(0) + fire_mean(t, fires)[1].mean(0)))


def summary(stats, fires, thr=None):
    w, _, _ = weights(fires)
    P, N, B = stack(stats)
    k = choose(stats, fires) if thr is None else thr
    g, t, pers, _ = curves(stats)
    gr = growing(stats)
    return dict(growth=fire_mean(g[:, k], fires, gr)[1].mean(), total=fire_mean(t[:, k], fires)[1].mean(),
                persistence=fire_mean(pers, fires)[1].mean(), ap=ap(w @ P, w @ N), brier=float(w @ B / w.sum()), thr=k)


def compare(a, b, fires, thr_a, thr_b, n=2000, seed=0):
    """Difference a minus b with a 95% interval from resampling fires. b may be "persistence"."""
    gr, rng = growing(a), np.random.default_rng(seed)
    ga, ta, pers, _ = curves(a)
    gb, tb = (np.zeros_like(ga), np.repeat(pers[:, None], ga.shape[1], 1)) if isinstance(b, str) else curves(b)[:2]
    thr_b = 0 if isinstance(b, str) else thr_b
    out = {}
    for name, x, y, keep in (("growth", ga, gb, gr), ("total", ta, tb, None)):
        d = fire_mean(x[:, thr_a] - y[:, thr_b], fires, keep)[1]
        bs = d[rng.integers(0, len(d), (n, len(d)))].mean(1)
        out[name] = tuple(round(float(v), 4) for v in (d.mean(), *np.percentile(bs, [2.5, 97.5]))) + (len(d),)
    if not isinstance(b, str):
        w, i, m = weights(fires)
        X = [np.stack([np.bincount(i, w * M[:, j], m) for j in range(M.shape[1])], 1) for M in (*stack(a)[:2], *stack(b)[:2])]
        f = lambda c: ap(c @ X[0], c @ X[1]) - ap(c @ X[2], c @ X[3])
        bs = [f(np.bincount(rng.integers(0, m, m), minlength=m).astype(float)) for _ in range(min(n, 1000))]
        out["ap"] = tuple(round(float(v), 4) for v in (f(np.ones(m)), *np.nanpercentile(bs, [2.5, 97.5])))
    return out
