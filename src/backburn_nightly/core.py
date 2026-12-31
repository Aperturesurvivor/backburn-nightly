"""Backburn Nightly: the chance that each cell around tonight's fire perimeter is inside the next mapped perimeter.

The method is a logistic model with 23 terms: distance from the edge, fire size, recent growth, and the hourly wind,
humidity, temperature and rain forecast for the 24 hours after the map. The browser page (demo/web/forecast.js) holds the same method.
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
HOURS = 24
NAMES = ["ld", "ld2", "d", "ls", "ls*ld", "la", "la*ld", "known", "known*ld", "ls2", "al", "al*ld", "al*rmin", "ws", "ws*ld", "gu", "rmin", "rmin*ld", "rmean", "tm", "pr", "al2", "gu*rmin"]
TERMS = {"distance": [0, 1, 2], "distance+growth": [0, 1, 5, 6, 7], "distance+fire": list(range(10)), "nightly": list(range(23))}


def cell_features(mask, cell_m, hectares, growth, weather):
    """One row for each cell outside tonight's perimeter: distance (m), side of the fire (m), edge advance at the last growth rate (m a day),
    wind along the line from the fire (m/s), then six numbers for the whole fire. `growth` is hectares a day or None.
    `weather` has 7 rows by hour: wind speed, wind direction, gust (m/s), temperature (C), humidity (%), rain (mm), local solar hour."""
    dist, (iy, ix) = distance_transform_edt(mask == 0, return_indices=True)
    yy, xx = np.mgrid[:mask.shape[0], :mask.shape[1]]
    out = mask == 0
    dy, dx = (iy - yy)[out], (xx - ix)[out]  # from the nearest edge cell to this cell: north, east
    d, n = dist[out] * cell_m, int(out.sum())
    side = math.sqrt(hectares * 1e4)
    adv = growth * 1e4 / (4 * side) if growth is not None else np.nan
    sp, di, gu, tc, rh, pr, hr = weather
    u, v = -sp * np.sin(np.radians(di)), -sp * np.cos(np.radians(di))
    day = (hr > 10) & (hr < 20)
    day = day if day.any() else np.ones_like(day)
    um, vm = np.nanmean(u[day]), np.nanmean(v[day])
    along = (dx * um + dy * vm) / np.maximum(np.hypot(dy, dx), 1e-6)
    vals = [np.nanmax(sp), np.nanmax(gu), np.nanmin(rh), np.nanmean(rh), np.nanmax(tc), np.nansum(pr)]
    return np.stack([d, np.full(n, side), np.full(n, adv), along] + [np.full(n, x) for x in vals], 1).astype("float32")


def terms(X, use):
    d, adv = X[:, 0], X[:, 2]
    ld, ls = np.log(d + 60) - 6.5, np.log(X[:, 1]) - 8.5
    known = np.isfinite(adv)
    la = np.where(known, np.log(np.where(known, adv, 0) + 20) - 4.5, 0)
    al, ws, gu, rmin, rmean, tm, pr = ((X[:, j] - m) / s for j, m, s in ((3, 0, 5), (4, 6, 3), (5, 12, 5), (6, 20, 12), (7, 38, 18), (8, 28, 8), (9, 1, 3)))
    B = [ld, ld ** 2, d / 5000, ls, ls * ld, la, la * ld, known, known * ld, ls ** 2,
         al, al * ld, al * rmin, ws, ws * ld, gu, rmin, rmin * ld, rmean, tm, np.minimum(pr, 4), al ** 2, gu * rmin]
    return np.stack([B[i] for i in use], 1).astype("float32")


def calm(q):
    """In cross-validation the models with weather said 41% where 28% burned, and 54% where 27% burned.
    Above 20% the forecast therefore rises at a quarter of the speed. The order of the cells does not change."""
    return np.where(q > 0.2, 0.2 + 0.25 * (q - 0.2), q)


def predict(name, model, X):
    q = 1 / (1 + np.exp(-(terms(X, TERMS[name]) @ np.array(model["coef"]) + model["intercept"])))
    return calm(q) if name == "nightly" else q


def models():
    return json.loads((Path(__file__).parent / "models.json").read_text())


def full_grid(name, model, mask, X):
    p = np.ones(mask.shape, "float32")
    p[mask == 0] = predict(name, model, X)
    return p


# From a GeoJSON perimeter to a grid

def polygons_of(g):
    """The polygons of a GeoJSON object. Each one is a list of rings (outline first, then holes) of longitude and latitude."""
    if not isinstance(g, dict):
        raise ValueError("This is not GeoJSON.")
    t = g.get("type")
    try:
        if t == "FeatureCollection":
            return [p for f in g["features"] for p in polygons_of(f)]
        if t == "Feature":
            return polygons_of(g["geometry"]) if g["geometry"] else []
        if t == "GeometryCollection":
            return [p for x in g["geometries"] for p in polygons_of(x)]
        parts = [g["coordinates"]] if t == "Polygon" else g["coordinates"] if t == "MultiPolygon" else []
        out = [[np.array([p[:2] for p in r], float) for r in part] for part in parts if part]
    except (KeyError, TypeError, IndexError) as e:
        raise ValueError("This GeoJSON is damaged.") from e
    if any(r.ndim != 2 or r.shape[1] != 2 or len(r) < 4 or not np.isfinite(r).all() for p in out for r in p):
        raise ValueError("Every ring needs at least 4 points, each with a longitude and a latitude.")
    return out


class Grid:
    """A square around the perimeter, 2.5 times the span of the fire and at least 16 km wide, in 128 x 128 cells."""

    def __init__(self, polygons):
        a = np.concatenate([r for p in polygons for r in p])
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

    def rasterise(self, polygons):
        """Cells whose centre is inside a polygon and outside its holes, and the area in hectares. Polygons may overlap."""
        out, cells, area = np.zeros((SIZE, SIZE), bool), 0, 0.0
        for rings in polygons:
            flip = np.zeros((SIZE, SIZE + 1), int)
            for n, r in enumerate(rings):
                a = self.to_cells(r)
                b = np.roll(a, -1, 0)
                area += (1 if n == 0 else -1) * abs((a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]).sum()) / 2
                lo = np.clip(np.ceil(np.minimum(a[:, 1], b[:, 1]) - 0.5), 0, SIZE).astype(int)  # rows whose centre y has lo <= y < hi
                hi = np.clip(np.ceil(np.maximum(a[:, 1], b[:, 1]) - 0.5), 0, SIZE).astype(int)
                k = np.repeat(np.arange(len(a)), hi - lo)
                row = np.arange(len(k)) - np.repeat(np.cumsum(hi - lo) - (hi - lo), hi - lo) + lo[k]
                x = a[k, 0] + (row + 0.5 - a[k, 1]) / (b[k, 1] - a[k, 1]) * (b[k, 0] - a[k, 0])
                np.add.at(flip, (row, np.clip(np.floor(x + 0.5), 0, SIZE).astype(int)), 1)
            inside = np.cumsum(flip, 1)[:, :SIZE] % 2 == 1
            cells += inside.sum()
            out |= inside
        shared = out.sum() / cells if cells else 1.0  # below 1 when polygons overlap
        return out.astype("uint8"), area * shared * self.cell ** 2 / 1e4


def forecast(geojson, growth_acres=None, mapped=None, weather=None, model=None):
    """The chance that each cell is inside the next mapped perimeter, about 24 hours after this map.
    Returns the grid, tonight's mask and the chances (1 inside the perimeter).

    growth_acres: how much the fire grew over the last day, if you know it.
    mapped: when the perimeter was mapped, as a datetime with a time zone. The default is now.
    weather: a (7, 24) array as in `cell_features`. Without it, the HRRR forecast comes from Open-Meteo."""
    if growth_acres is not None and not 0 <= growth_acres < math.inf:
        raise ValueError("The growth must be zero or more acres.")
    polygons = polygons_of(geojson)
    if not polygons:
        raise ValueError("There is no polygon in this file.")
    g = Grid(polygons)
    mask, ha = g.rasterise(polygons)
    if not mask.any():
        raise ValueError("The perimeter is too small for the grid. Backburn needs at least one 125 m cell.")
    if weather is None:
        from .weather import hrrr
        weather = hrrr(g.lat, g.lon, mapped)
    X = cell_features(mask, g.cell, ha, None if growth_acres is None else growth_acres / ACRES, weather)
    return g, mask, full_grid("nightly", model or models()["nightly"], mask, X)


def to_geojson(g, mask, p, least=0.01):
    f = []
    for r, c in zip(*np.nonzero((mask == 0) & (p >= least))):
        ring = [[round(v, 5) for v in g.lonlat(x, y)] for x, y in ((c, r + 1), (c + 1, r + 1), (c + 1, r), (c, r), (c, r + 1))]
        f.append(dict(type="Feature", properties=dict(chance=round(float(p[r, c]), 3)), geometry=dict(type="Polygon", coordinates=[ring])))
    return dict(type="FeatureCollection", features=f)
