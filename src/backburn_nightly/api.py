"""The public functions: they check the input and then call the locked method in core.py."""
from __future__ import annotations

import numpy as np

from . import core

CROSSED = "The outline of this perimeter crosses itself, so its area is not clear. Repair it first, for example with 'Fix geometries' in QGIS."


def check_area(mask, hectares, cell_m):
    """An outline that crosses itself has a wrong or zero area. The cells inside it show that."""
    cells = int(mask.sum())
    ratio = hectares / (cells * cell_m ** 2 / 1e4) if cells else 1.0
    if not hectares > 0 or (cells >= 30 and not 0.7 < ratio < 1.43) or (cells >= 300 and not 0.9 < ratio < 1.11):
        raise ValueError(CROSSED)


def only_numbers(x):
    if isinstance(x, (list, tuple)):
        return all(map(only_numbers, x))
    if isinstance(x, dict):
        return all(only_numbers(v) for k, v in x.items() if k in ("features", "geometry", "geometries", "coordinates") and v is not None)
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def forecast(geojson, growth_acres=None, mapped=None, weather=None, model=None):
    polygons = core.polygons_of(geojson)
    if not only_numbers(geojson):
        raise ValueError("Every coordinate must be a number.")
    if polygons:
        g = core.Grid(polygons)
        mask, ha = g.rasterise(polygons)
        if mask.any():
            check_area(mask, ha, g.cell)
            if weather is None:
                from .weather import hrrr
                weather = hrrr(g.lat, g.lon, mapped)
            weather = np.asarray(weather, "float32")
            if weather.shape != (7, core.HOURS) or not np.isfinite(weather).all():
                raise ValueError("The weather needs 7 rows of 24 hourly values, with none missing.")
    g, mask, p = core.forecast(geojson, growth_acres, mapped, weather, model)
    if not np.isfinite(p).all():
        raise ValueError("The perimeter or the weather has a value that cannot be used.")
    return g, mask, p


forecast.__doc__ = core.forecast.__doc__
