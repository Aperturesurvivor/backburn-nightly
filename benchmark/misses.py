"""How much of the new ground lies outside the shaded area (under 1%)? Describes the saved test result. Nothing is fitted here."""
import json

import numpy as np

from bench import MODELS, features, grid, load

M = json.loads(MODELS.read_text())
P, m0, m1, W = load("test")
rows = []
for p, a, b, w in zip(P, m0, m1, W):
    q, new = grid(M, "nightly", a, features(p, a, w), p), (b > 0) & (a == 0)
    ha = p["cell_m"] ** 2 / 1e4
    rows.append((new.sum() * ha, (new & (q < 0.01)).sum() * ha, q[a == 0].sum() * ha, new.sum() >= max(5, 0.03 * a.sum())))
new, missed, expected, grew = (np.array(x) for x in zip(*rows))
g = grew.astype(bool)
print(f"New ground in all pairs: {new.sum():,.0f} ha. Under 1%: {missed.sum() / new.sum():.0%}")
print(f"Expected in all pairs: {expected.sum():,.0f} ha")
print(f"Pairs that grew by 3% or more: {g.sum()} of {len(g)}. More than half of the new ground under 1%: {(missed[g] > 0.5 * new[g]).sum()}")
r = expected[g] / new[g]
print(f"Expected / real new area in those pairs: median {np.median(r):.2f}, middle half {np.percentile(r, 25):.2f} to {np.percentile(r, 75):.2f}")
