from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .api import WARN, forecast, to_geojson
from .core import ACRES


def main(argv=None):
    a = argparse.ArgumentParser(prog="backburn-nightly", description="The chance that ground around a mapped wildfire is inside a later map, about a day on. " + WARN)
    a.add_argument("perimeter", help="the mapped fire perimeter: a GeoJSON file in longitude and latitude")
    a.add_argument("--growth", type=float, metavar="ACRES", help="recent growth in acres per day, if you know it")
    a.add_argument("--mapped", metavar="TIME", help="when the perimeter was mapped, with its time zone, such as 2026-08-01T21:30-07:00, in the last 24 hours (default: now)")
    a.add_argument("--out", default="backburn-forecast.geojson", help="output file (default %(default)s)")
    a = a.parse_args(argv)
    try:
        now = dt.datetime.now(dt.timezone.utc)
        mapped = dt.datetime.fromisoformat(a.mapped) if a.mapped else now
        if mapped.tzinfo is None:
            raise ValueError("--mapped needs a time zone, such as 2026-08-01T21:30-07:00 or 2026-08-02T04:30Z.")
        mapped = mapped.astimezone(dt.timezone.utc)
        if not dt.timedelta(0) <= now - mapped < dt.timedelta(hours=24):
            raise ValueError("--mapped must be in the last 24 hours. Backburn was not tested on older maps.")
        g, mask, p = forecast(json.loads(Path(a.perimeter).read_text()), a.growth, mapped)
    except (ValueError, RuntimeError, OSError) as e:
        sys.exit(f"No forecast: {e}")
    out = to_geojson(g, mask, p, **{"perimeter_file": Path(a.perimeter).name, "growth_acres_per_day": a.growth,
                                    "from": mapped.isoformat(timespec="minutes"), "to": (mapped + dt.timedelta(hours=24)).isoformat(timespec="minutes")})
    Path(a.out).write_text(json.dumps(out))
    ha, out = g.cell ** 2 / 1e4 * ACRES, mask == 0
    print(f"Starting map             {mask.sum() * ha:12,.0f} acres")
    print(f"Expected added area      {p[out].sum() * ha:12,.0f} acres")
    print("Areas are counted in grid cells.")
    for t in (0.01, 0.05, 0.1, 0.2):
        print(f"Chance of {t:4.0%} or more   {(p[out] >= t).sum() * ha:12,.0f} acres")
    print(f"Saved {a.out}\n{WARN}")


if __name__ == "__main__":
    main()
