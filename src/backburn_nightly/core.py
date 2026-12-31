"""Backburn Nightly: the chance that each cell around tonight's fire perimeter is inside the next mapped perimeter.

The method is a logistic model with 23 terms: distance from the edge, fire size, recent growth, and the hourly wind,
humidity, temperature and rain forecast. The browser page (demo/web/forecast.js) holds the same method.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt

SIZE = 128
R = 6371008.8
ACRES = 2.4710538  # per hectare
TERMS = {"distance": 3, "distance+fire": 11, "nightly": 24, "nightly+dryness": 31}
LIVE = [*range(22), 29, 30]  # the terms of "nightly": all except the 7 that need gridMET dryness


def cell_features(mask, cell_m, hectares, hours, growth, weather, dryness=(np.nan,) * 6):
    """One row for each cell outside tonight's perimeter. `growth` is hectares a day or None. `weather` has 7 rows by hour:
    wind speed, wind direction, gust (m/s), temperature (C), humidity (%), rain (mm), local solar hour."""
    dist, (iy, ix) = distance_transform_edt(mask == 0, return_indices=True)
    yy, xx = np.mgrid[:mask.shape[0], :mask.shape[1]]
    out = mask == 0
    dy, dx = (iy - yy)[out], (xx - ix)[out]  # from the nearest edge cell to this cell: north, east
    d = dist[out] * cell_m
    n = len(d)
    side = np.sqrt(hectares * 1e4)
    adv = growth * hours / 24 * 1e4 / (4 * side) if growth is not None else np.nan  # edge advance that repeats the last growth rate
    fire = [d / side, np.full(n, side), np.full(n, hours), np.full(n, adv), d / max(adv, 30) if growth is not None else np.full(n, np.nan)]
    sp, di, gu, tc, rh, pr, hr = weather
    u, v = -sp * np.sin(np.radians(di)), -sp * np.cos(np.radians(di))
    day = (hr > 10) & (hr < 20)
    day = day if day.any() else np.ones_like(day)
    um, vm = np.nanmean(u[day]), np.nanmean(v[day])
    along = (dx * um + dy * vm) / np.maximum(np.hypot(dy, dx), 1e-6)
    vals = [np.nanmax(sp), np.nanmax(gu), np.nanmin(rh), np.nanmean(rh), np.nanmax(tc), np.nansum(pr), np.hypot(um, vm), *dryness]
    return np.stack([d] + fire + [along] + [np.full(n, x) for x in vals], 1).astype("float32")


def terms(X, k):
    d, adv = X[:, 0], X[:, 4]
    ld, ls = np.log(d + 60) - 6.5, np.log(X[:, 2]) - 8.5
    known = np.isfinite(adv)
    la = np.where(known, np.log(np.where(known, adv, 0) + 20) - 4.5, 0)
    hr = (X[:, 3] - 24) / 6
    B = [ld, ld ** 2, d / 5000, ls, ls * ld, la, la * ld, known, known * ld, hr, ls ** 2]
    if k > 11:
        f = lambda j, m, s: np.nan_to_num((X[:, j] - m) / s)
        al, ws, gu, rmin, rmean, tm, pr = (f(j, m, s) for j, m, s in ((6, 0, 5), (7, 6, 3), (8, 12, 5), (9, 20, 12), (10, 38, 18), (11, 28, 8), (12, 1, 3)))
        f100, f1000, erc, vpd, p7, p30 = (f(j, m, s) for j, m, s in ((14, 10, 4), (15, 11, 4), (16, 65, 20), (17, 1.5, .7), (18, 5, 10), (19, 25, 30)))
        B += [al, al * ld, al * rmin, ws, ws * ld, gu, rmin, rmin * ld, rmean, tm, np.minimum(pr, 4), f100, f1000, erc, erc * ld, vpd, np.minimum(p7, 4), np.minimum(p30, 4), al ** 2, gu * rmin]
    B = np.stack(B, 1).astype("float32")
    return B[:, LIVE] if k == 24 else B[:, :k]


def calm(q):
    """In cross-validation the models with weather said 41% where 28% burned, and 54% where 27% burned.
    Above 20% the forecast therefore rises at a quarter of the speed. The order of the cells does not change."""
    return np.where(q > 0.2, 0.2 + 0.25 * (q - 0.2), q)


def predict(model, X):
    q = 1 / (1 + np.exp(-(terms(X, model["terms"]) @ np.array(model["coef"]) + model["intercept"])))
    return calm(q) if model["terms"] >= 24 else q


def models():
    return json.loads((Path(__file__).parent / "models.json").read_text())


def full_grid(model, mask, X):
    p = np.ones(mask.shape, "float32")
    p[mask == 0] = predict(model, X)
    return p


# From a GeoJSON perimeter to a grid

def rings_of(g):
    """All rings of a GeoJSON object, as arrays of longitude and latitude."""
    if not g:
        return []
    t = g.get("type")
    if t == "FeatureCollection":
        return [r for f in g["features"] for r in rings_of(f)]
    if t == "Feature":
        return rings_of(g["geometry"])
    if t == "GeometryCollection":
        return [r for x in g["geometries"] for r in rings_of(x)]
    parts = [g["coordinates"]] if t == "Polygon" else g["coordinates"] if t == "MultiPolygon" else []
    return [np.array([p[:2] for p in r], float) for part in parts for r in part]


class Grid:
    """A square around the perimeter, 2.5 times the span of the fire and at least 16 km wide, in 128 x 128 cells."""

    def __init__(self, rings):
        a = np.concatenate(rings)
        if np.abs(a[:, 0]).max() > 180 or np.abs(a[:, 1]).max() > 90:
            raise ValueError("The perimeter must use longitude and latitude (WGS 84).")
        lo, hi = a.min(0), a.max(0)
        self.lon, self.lat = (lo + hi) / 2
        self.ky = R * math.pi / 180
        self.kx = self.ky * math.cos(math.radians(self.lat))
        self.width = max(16000.0, 2.5 * max((hi[0] - lo[0]) * self.kx, (hi[1] - lo[1]) * self.ky, 500))
        self.cell = self.width / SIZE

    def to_cells(self, r):
        return np.stack([((r[:, 0] - self.lon) * self.kx + self.width / 2) / self.cell, (self.width / 2 - (r[:, 1] - self.lat) * self.ky) / self.cell], 1)

    def lonlat(self, col, row):
        return self.lon + (col * self.cell - self.width / 2) / self.kx, self.lat + (self.width / 2 - row * self.cell) / self.ky

    def rasterise(self, rings):
        """Cells whose centre is inside (even-odd rule, so holes stay open), and the area in hectares."""
        inside = np.zeros((SIZE, SIZE), bool)
        area = 0.0
        c = np.arange(SIZE) + 0.5
        P = [self.to_cells(r) for r in rings]
        for n, r in enumerate(P):
            a, b = r, np.roll(r, -1, 0)
            depth = sum(_contains(q, r[0]) for m, q in enumerate(P) if m != n)
            area += (-1) ** depth * abs((a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]).sum()) / 2
            for (x0, y0), (x1, y1) in zip(a, b):
                if y0 == y1:
                    continue
                rows = np.flatnonzero((c >= min(y0, y1)) & (c < max(y0, y1)))
                x = x0 + (c[rows] - y0) / (y1 - y0) * (x1 - x0)
                inside[rows] ^= c[None] > x[:, None]
        return inside.astype("uint8"), area * self.cell ** 2 / 1e4


def _contains(ring, p):
    a, b = ring, np.roll(ring, -1, 0)
    k = (a[:, 1] > p[1]) != (b[:, 1] > p[1])
    a, b = a[k], b[k]
    return int((p[0] < (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0]).sum() % 2)


def forecast(geojson, growth_acres=None, hours=24, weather=None, start=None, model=None):
    """Forecast for one perimeter. Returns the grid, tonight's mask and the chance for each cell (1 inside the perimeter).

    growth_acres: how much the fire grew over the last day, if you know it.
    weather: a (7, hours) array as in `cell_features`. Without it, the HRRR forecast comes from Open-Meteo."""
    rings = rings_of(geojson)
    if not rings:
        raise ValueError("There is no polygon in this file.")
    g = Grid(rings)
    if weather is None:
        from .weather import hrrr
        weather = hrrr(g.lat, g.lon, hours, start)
    mask, ha = g.rasterise(rings)
    if not mask.any():
        raise ValueError("The perimeter is too small for the grid. Backburn needs at least one 125 m cell.")
    X = cell_features(mask, g.cell, ha, hours, None if growth_acres is None else growth_acres / ACRES, weather)
    return g, mask, full_grid(model or models()["nightly"], mask, X)


def to_geojson(g, mask, p, least=0.01):
    f = []
    for r, c in zip(*np.nonzero((mask == 0) & (p >= least))):
        ring = [[round(v, 5) for v in g.lonlat(x, y)] for x, y in ((c, r + 1), (c + 1, r + 1), (c + 1, r), (c, r), (c, r + 1))]
        f.append(dict(type="Feature", properties=dict(chance=round(float(p[r, c]), 3)), geometry=dict(type="Polygon", coordinates=[ring])))
    return dict(type="FeatureCollection", features=f)
