"""The public functions: they check the input and then call the locked method in core.py."""
from __future__ import annotations

from . import core

CROSSED = "The outline of this perimeter crosses itself, so its area is not clear. Repair it first, for example with 'Fix geometries' in QGIS."


def check_area(mask, hectares, cell_m):
    """An outline that crosses itself has a wrong or zero area. The cells inside it show that."""
    cells = int(mask.sum())
    ratio = hectares / (cells * cell_m ** 2 / 1e4) if cells else 1.0
    if not hectares > 0 or (cells >= 30 and not 0.7 < ratio < 1.43):
        raise ValueError(CROSSED)


def forecast(geojson, growth_acres=None, mapped=None, weather=None, model=None):
    polygons = core.polygons_of(geojson)
    if polygons:
        g = core.Grid(polygons)
        mask, ha = g.rasterise(polygons)
        if mask.any():
            check_area(mask, ha, g.cell)
    return core.forecast(geojson, growth_acres, mapped, weather, model)


forecast.__doc__ = core.forecast.__doc__
