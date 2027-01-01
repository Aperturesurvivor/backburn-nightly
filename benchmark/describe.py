"""Describes the saved test result: where it misses, and how much of the lead is inside single maps. Written after the test. Nothing is fitted."""
import json

import numpy as np

from bench import MODELS, by_fire, features, grid, load

M = json.loads(MODELS.read_text())
P, m0, m1, W = load("test")
rows, inside = [], []


def ap(q, y):
    o = np.argsort(-q, kind="stable")
    q, y = q[o], y[o]
    last = np.r_[q[1:] != q[:-1], True]  # equal chances count together
    tp, n = np.cumsum(y)[last], (np.arange(len(y)) + 1)[last]
    return float((tp / n * np.diff(np.r_[0, tp])).sum() / tp[-1])


for p, a, b, w in zip(P, m0, m1, W):
    X, out = features(p, a, w), a == 0
    q, new = grid(M, "nightly", a, X, p)[out], b[out] > 0
    ha = p["cell_m"] ** 2 / 1e4
    rows.append((new.sum() * ha, (new & (q < 0.01)).sum() * ha, q.sum() * ha, new.sum() >= max(5, 0.03 * a.sum())))
    inside.append([ap(q, new) - ap(grid(M, n, a, X, p)[out], new) for n in ("distance", "distance+growth")] if new.any() else [np.nan] * 2)
new, missed, expected, grew = (np.array(x) for x in zip(*rows))
g = grew.astype(bool)
print(f"New ground inside the grids: {new.sum():,.0f} ha. Under 1%: {missed.sum() / new.sum():.1%}. Expected in all pairs: {expected.sum():,.0f} ha")
print(f"Pairs with at least 5 added cells and additions of at least 3%: {g.sum()} of {len(g)}. More than half of the new ground under 1%: {(missed[g] > 0.5 * new[g]).sum()}")
r = expected[g] / new[g]
print(f"Expected / real new area in those pairs: median {np.median(r):.2f}, middle half {np.percentile(r, 25):.2f} to {np.percentile(r, 75):.2f}")
print(f"Next maps with new ground on the border of the grid: {sum(bool(((b > 0) & (a == 0))[[0, -1]].any() or ((b > 0) & (a == 0))[:, [0, -1]].any()) for a, b in zip(m0, m1))}")
fires, inside = by_fire(P)[0], np.array(inside)
for k, n in enumerate(("distance", "distance+growth")):
    d = np.array([np.nanmean(inside[fires == f, k]) for f in dict.fromkeys(fires) if np.isfinite(inside[fires == f, k]).any()])
    bs = d[np.random.default_rng(0).integers(0, len(d), (5000, len(d)))].mean(1)
    print(f"Average precision inside single maps, nightly minus {n}: {d.mean():+.3f} [{np.percentile(bs, 2.5):+.3f}, {np.percentile(bs, 97.5):+.3f}], {len(d)} fires with growth")
