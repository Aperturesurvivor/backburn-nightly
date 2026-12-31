"""The hourly HRRR forecast from Open-Meteo (free for non-commercial use, no key)."""
from __future__ import annotations

import datetime as dt
import json
import urllib.parse
import urllib.request

import numpy as np

V = ["wind_speed_10m", "wind_direction_10m", "wind_gusts_10m", "temperature_2m", "relative_humidity_2m", "precipitation"]


def hrrr(lat, lon, start=None, hours=24):
    if not (24 < lat < 50 and -125 < lon < -66):
        raise ValueError("Backburn works only in the 48 connected US states.")
    a = (start or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    q = dict(latitude=round(lat, 3), longitude=round(lon, 3), hourly=",".join(V), models="ncep_hrrr_conus", wind_speed_unit="ms", timezone="UTC",
             start_date=a.date(), end_date=(a + dt.timedelta(hours=hours + 1)).date())
    with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q), timeout=60) as r:
        h = json.load(r)["hourly"]
    t = [dt.datetime.fromisoformat(x).replace(tzinfo=dt.timezone.utc) for x in h["time"]]
    s = next(i for i, x in enumerate(t) if x >= a)
    w = np.array([[np.nan if x is None else x for x in h[v]] for v in V], "float32")[:, s:s + hours]
    if np.isfinite(w[:5]).mean() < 0.9:
        raise RuntimeError("The HRRR forecast does not cover this time.")
    return np.vstack([w, [(x.hour + 0.5 + lon / 15) % 24 for x in t[s:s + hours]]])
