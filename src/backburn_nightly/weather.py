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
        j = json.load(r)
    bad = RuntimeError("The HRRR forecast does not cover this time, or an hour is missing.")
    try:
        h = j["hourly"]
        t = [dt.datetime.fromisoformat(x) for x in h["time"]]
        t = [(x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc) for x in t]
    except (KeyError, TypeError, ValueError):
        raise bad from None
    if j.get("utc_offset_seconds"):
        raise bad
    s = t.index(a) if a in t else -1
    if s < 0 or t[s:s + hours] != [a + dt.timedelta(hours=i) for i in range(hours)] or any(not isinstance(h.get(v), list) or len(h[v]) != len(t) for v in V):
        raise bad  # an hour is missing, repeated or out of order
    w = np.array([[np.nan if x is None else x for x in h[v]] for v in V], "float32")[:, s:s + hours]
    if not np.isfinite(w).all():
        raise bad
    return np.vstack([w, [(x.hour + 0.5 + lon / 15) % 24 for x in t[s:s + hours]]])
