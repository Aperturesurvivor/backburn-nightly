from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import ACRES, forecast, to_geojson

WARN = "Research tool. Do not use it for evacuation decisions. Follow your county's alerts."


def main(argv=None):
    a = argparse.ArgumentParser(prog="backburn-nightly", description="Where could a wildfire be on the next map, about a day from now? " + WARN)
    a.add_argument("perimeter", help="tonight's fire perimeter: a GeoJSON file in longitude and latitude")
    a.add_argument("--growth", type=float, metavar="ACRES", help="how many acres the fire grew over the last day, if you know it")
    a.add_argument("--hours", type=int, default=24, help="hours to the next map, 18 to 30 (default 24)")
    a.add_argument("--out", default="backburn-forecast.geojson", help="output file (default %(default)s)")
    a = a.parse_args(argv)
    if not 18 <= a.hours <= 30:
        sys.exit("--hours must be from 18 to 30. Backburn was not tested outside that range.")
    if a.growth is not None and a.growth < 0:
        sys.exit("--growth cannot be negative.")
    try:
        g, mask, p = forecast(json.loads(Path(a.perimeter).read_text()), a.growth, a.hours)
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit(f"No forecast: {e}")
    Path(a.out).write_text(json.dumps(to_geojson(g, mask, p)))
    ha, out = g.cell ** 2 / 1e4 * ACRES, mask == 0
    print(f"Burned tonight           {mask.sum() * ha:12,.0f} acres")
    print(f"Expected new area        {p[out].sum() * ha:12,.0f} acres")
    for t in (0.01, 0.05, 0.1, 0.2):
        print(f"Chance of {t:4.0%} or more   {(p[out] >= t).sum() * ha:12,.0f} acres")
    print(f"Saved {a.out}\n{WARN}")


if __name__ == "__main__":
    main()
