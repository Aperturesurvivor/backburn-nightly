"""The public functions: they check the input and then call the locked method in core.py."""
from __future__ import annotations

import datetime as dt
import math

import numpy as np

from . import core

WARN = "Research tool. Do not use it for evacuation decisions. Follow your county's alerts."
CROSSED = "The area of this outline is not clear, probably because the outline crosses itself. Repair it first, for example with 'Fix geometries' in QGIS."


def check_outlines(polygons, rows=2048):
    """The area from the outline must agree with the area that is really enclosed, measured along 2,048 lines, or 32,768 when
    that is not enough. The fire maps of 2026 agree within 0.01%. This finds a crossing that changes the area, and lets tiny ones pass."""
    wrong = total = 0.0
    for rings in polygons:
        rings = [np.vstack([r, r[:1]]) - np.asarray(rings[0][0]) for r in (np.asarray(r, "float64")[:, :2] for r in rings)]
        outline = sum((-1 if i else 1) * abs(np.sum(r[:-1, 0] * r[1:, 1] - r[1:, 0] * r[:-1, 1]) / 2) for i, r in enumerate(rings))
        p, q = np.concatenate([r[:-1] for r in rings]), np.concatenate([r[1:] for r in rings])
        y0, h = p[:, 1].min(), np.ptp(p[:, 1]) / rows
        if not h > 0:
            continue  # no area
        lo, hi = (np.ceil((f(p[:, 1], q[:, 1]) - y0) / h - 0.5).astype(int).clip(0, rows) for f in (np.minimum, np.maximum))
        n = hi - lo
        e = np.repeat(np.arange(len(p)), n)
        row = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + lo[e]
        x = p[e, 0] + (y0 + (row + 0.5) * h - p[e, 1]) / (q[e, 1] - p[e, 1]) * (q[e, 0] - p[e, 0])
        x = x[np.lexsort((x, row))]
        inside = (x[1::2] - x[::2]).sum() * h
        wrong += abs(outline - inside)
        total += inside
    if rows < 32768 and 0.001 * total < wrong < 0.01 * total:
        return check_outlines(polygons, 32768)
    if not total > 0 or wrong > 0.001 * total:
        raise ValueError(CROSSED)


def only_numbers(x):
    if isinstance(x, (list, tuple)):
        return all(map(only_numbers, x))
    if isinstance(x, dict):
        return all(only_numbers(v) for k, v in x.items() if k in ("features", "geometry", "geometries", "coordinates") and v is not None)
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def forecast(geojson, growth_acres=None, mapped=None, weather=None, model=None):
    """The chance that each cell around a mapped fire is inside a later mapped perimeter, about 24 hours after this map.

    geojson       the perimeter: a GeoJSON object in longitude and latitude
    growth_acres  recent growth in acres per day, or None when it is not known
    mapped        when the perimeter was mapped: a datetime with a time zone, in the last 24 hours. None means now
    weather       None gets the HRRR forecast from Open-Meteo. Or give your own array, also for an old fire: 7 rows of 24 hours from the
                  hour of the map, with wind speed, wind direction (from), gust (m/s), temperature (C), humidity (%), rain (mm), local solar hour
    Returns (grid, burned, chance). The last two are 128 by 128 arrays.
    """
    polygons = core.polygons_of(geojson)
    if not only_numbers(geojson):
        raise ValueError("Every coordinate must be a number.")
    if growth_acres is not None and not (math.isfinite(growth_acres) and growth_acres >= 0):
        raise ValueError("The growth must be zero or more acres.")
    if polygons:
        g = core.Grid(polygons)
        mask, _ = g.rasterise(polygons)
        if mask.any():
            check_outlines(polygons)
            if weather is None:
                from .weather import hrrr
                now = dt.datetime.now(dt.timezone.utc)
                mapped = mapped or now
                if mapped.tzinfo is None:
                    raise ValueError("The map time needs a time zone.")
                if not dt.timedelta(0) <= now - mapped < dt.timedelta(hours=24):
                    raise ValueError("The map time must be in the last 24 hours. Backburn was not tested on older maps.")
                weather = hrrr(g.lat, g.lon, mapped)
            weather = np.asarray(weather, "float32")
            if weather.shape != (7, core.HOURS) or not np.isfinite(weather).all():
                raise ValueError("The weather needs 7 rows of 24 hourly values, with none missing.")
            if not ((weather[6] >= 0) & (weather[6] <= 24)).all():
                raise ValueError("The last weather row is the local solar hour, from 0 to 24.")
    g, mask, p = core.forecast(geojson, growth_acres, mapped, weather, model)
    if not np.isfinite(p).all():
        raise ValueError("The perimeter or the weather has a value that cannot be used.")
    return g, mask, p


def to_geojson(g, mask, p, least=0.01, **about):
    """The cells with a chance of `least` or more. Everything in `about`, such as mapped=..., goes into the properties of the file."""
    out = core.to_geojson(g, mask, p, least)
    about = {k: v.isoformat(timespec="minutes") if isinstance(v, dt.datetime) else v for k, v in about.items()}
    out["properties"] = {**about, "source": f"Backburn Nightly. {WARN}", "least_chance": least, "cells_saved": len(out["features"]),
                         "data": "Weather, unless the user gave it: NOAA HRRR through Open-Meteo.com (https://open-meteo.com/en/licence, CC BY 4.0), changed into fire weather numbers. Perimeter: from the user."}
    return out
